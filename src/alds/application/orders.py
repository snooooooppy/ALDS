"""当次订单会话（仅进程内存，应用退出即清空）。"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable

from pydantic import ValidationError

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.application.master_data import has_dimensions
from alds.config.constants import MAX_UPLOAD_BYTES
from alds.shared.contracts import OrderRow, OrderSummary
from alds.shared.errors import AppError


class OrderSession:
    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self.filename = ""
        self.revision = 0
        self.warnings: list[str] = []
        self._on_change = on_change
        self._rows: list[dict[str, str]] = []
        self._ticket_count: int | None = 0
        self._lock = threading.RLock()
        self._sizes: dict[str, dict[str, str]] = {}

    def import_file(
        self, filename: str, data: bytes, *, warnings: list[str] | None = None
    ) -> list[dict[str, str]]:
        if not data:
            raise AppError("ORDERS_EMPTY", "订单文件为空", 422)
        if len(data) > MAX_UPLOAD_BYTES:
            raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
        try:
            table = read_table(data, filename)
        except TableReadError as exc:
            raise AppError("ORDERS_READ_FAILED", f"{filename}：{exc}", 422) from exc
        rows = parse_order_table(table, warnings=warnings)
        for index, row in enumerate(rows, start=2):
            try:
                OrderRow.model_validate(row)
            except ValidationError as exc:
                details = [
                    {"row": index, "field": str(error["loc"][0]), "value": error["input"]}
                    for error in exc.errors()
                ]
                raise AppError(
                    "ORDER_INVALID",
                    f"订单第 {index} 行字段无效：{details[0]['field']}",
                    422,
                    details,
                ) from exc
        with self._lock:
            saved = self.replace(rows)
            self.filename = filename
            self.warnings = list(warnings or [])
            return saved

    def summary(self) -> OrderSummary:
        from alds.application.simulation_engine import order_id

        with self._lock:
            if self._ticket_count is None:
                self._ticket_count = len({order_id(row) for row in self._rows})
            return OrderSummary(
                filename=self.filename,
                row_count=len(self._rows),
                ticket_count=self._ticket_count,
                revision=self.revision,
            )

    def snapshot(
        self,
    ) -> tuple[list[dict[str, str]], str, int, list[str], dict[str, dict[str, str]]]:
        with self._lock:
            return (
                self.rows(),
                self.filename,
                self.revision,
                list(self.warnings),
                self.temporary_sizes(),
            )

    def replace(
        self, rows: Iterable[dict[str, str]], revision: int | None = None
    ) -> list[dict[str, str]]:
        materialized = [dict(row) for row in rows]
        if not materialized:
            raise AppError("ORDERS_EMPTY", "订单不能为空", 422)
        with self._lock:
            if revision is not None and revision != self.revision:
                raise AppError("ORDERS_CHANGED", "订单已被替换，请刷新后重新核对", 409)
            self.revision += 1
            self.warnings = []
            if revision is None:
                self._sizes.clear()
            elif self._sizes:
                # In-place edits retain only unchanged SAP/packaging-unit pairs.
                units: dict[str, set[str]] = {}
                for r in materialized:
                    units.setdefault(r["drug_sap"].strip(), set()).add(r["unit"].strip())
                self._sizes = {k: v for k, v in self._sizes.items() if units.get(k) == {v["unit"]}}
            self._rows = materialized
            self._ticket_count = None
            if self._on_change:
                self._on_change()
        return [dict(row) for row in materialized]

    def rows(self) -> list[dict[str, str]]:
        with self._lock:
            return [dict(row) for row in self._rows]

    def temporary_sizes(self) -> dict[str, dict[str, str]]:
        with self._lock:
            return {k: dict(v) for k, v in self._sizes.items()}

    def retire_completed_sizes(self, products: Iterable[dict[str, str]]) -> None:
        """A later gap in master data must never reactivate an old batch value."""
        with self._lock:
            for product in products:
                sap = product["sap_code"]
                if sap in self._sizes and has_dimensions(product):
                    del self._sizes[sap]

    def change_dimensions(
        self,
        revision: int,
        sap: str,
        resolve: Callable[[list[dict[str, str]], dict[str, str] | None], dict[str, str] | None],
    ) -> None:
        with self._lock:
            if revision != self.revision:
                raise AppError("ORDERS_CHANGED", "订单或临时尺寸已变化，请刷新后重新核对", 409)
            previous = self._sizes.get(sap)
            updated = resolve(self.rows(), previous)
            if updated == previous:
                return
            if updated is None:
                self._sizes.pop(sap, None)
            else:
                self._sizes[sap] = updated
            self.revision += 1
            if self._on_change:
                self._on_change()
