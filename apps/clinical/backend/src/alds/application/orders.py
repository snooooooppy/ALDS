"""当次订单会话（正式批次保存订单修订，示例仅在内存）。"""

from __future__ import annotations

import csv
import re
import threading
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from alds.adapters.persistence.collaboration import Journal
from alds.adapters.spreadsheets.order_sheets import read_order_sheet
from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.application.master_data import has_dimensions
from alds.config.constants import MAX_UPLOAD_BYTES
from alds.domain.master import city
from alds.shared.contracts import OrderRow, OrderSummary
from alds.shared.errors import AppError


def validate_orders(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """只在受理测算时转换草稿。保留原始文本以便失败后纠正。"""
    from alds.application.simulation_engine import order_id

    if not rows:
        raise AppError("ORDERS_EMPTY", "订单不能为空", 422)
    normalized = []
    errors: list[dict[str, Any]] = []
    destinations: dict[str, str] = {}
    for index, row in enumerate(rows, start=1):
        qty = str(row.get("qty", "")).strip()
        # CSV 与 Excel 可能把整数导出为 3.0。拒绝空白、负数和部分数值。
        try:
            if not re.fullmatch(r"[0-9]+(?:\.0+)?", qty):
                raise ValueError
            value = Decimal(qty)
            if not 0 < value <= 9007199254740991:
                raise ValueError
            qty = str(int(value))
        except (ValueError, InvalidOperation):
            qty = ""
        try:
            result = OrderRow.model_validate({**row, "qty": qty})
        except ValidationError as exc:
            errors.extend(
                {
                    "row": index,
                    "field": str(error["loc"][0]),
                    "value": row.get(str(error["loc"][0]), ""),
                }
                for error in exc.errors()
            )
            continue
        oid = order_id(row, validate=True)
        dest = city(result.hospital_city)
        if destinations.setdefault(oid, dest) != dest:
            raise AppError("DESTINATION_CONFLICT", f"订单 {oid} 包含不同收货城市，请拆票", 422)
        normalized.append({key: str(value) for key, value in result.model_dump().items()})
    if errors:
        raise AppError(
            "ORDER_INVALID", "订单有必填项缺失、格式错误或数量不是正整数，请先修正", 422, errors
        )
    return normalized


class OrderSession:
    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self.filename = ""
        self.number = ""
        self.sheet = ""
        self.source_rows: list[int] = []
        self.origin = "苏州"
        self.suppliers: list[str] = []
        self.revision = 0
        self.warnings: list[str] = []
        self._on_change = on_change
        self._rows: list[dict[str, str]] = []
        self._ticket_count: int | None = 0
        self._lock = threading.RLock()
        self._sizes: dict[str, dict[str, str]] = {}

        self.batch = ""
        self._owner = 0
        self._journal: Journal | None = None

    def restore(self, journal: Journal, owner: int, batch: str) -> None:
        restored = journal.read(owner, batch)
        self.batch = batch
        self._journal = journal
        self._owner = owner
        self._rows = restored["rows"]
        self._ticket_count = None
        self._sizes = restored["sizes"]
        self.revision = restored["revision"]
        self.filename = restored["filename"]
        self.number = restored["number"]
        self.sheet = restored["sheet"]
        self.source_rows = [line["line"] for line in restored["lines"]]
        self.origin = restored["origin"]
        self.suppliers = restored["suppliers"]
        self.warnings = restored["warnings"]

    def import_file(
        self,
        filename: str,
        data: bytes,
        *,
        warnings: list[str] | None = None,
        sheet: str | None = None,
        origin: str = "苏州",
        suppliers: list[str] | None = None,
    ) -> list[dict[str, str]]:
        if not data:
            raise AppError("ORDERS_EMPTY", "订单文件为空", 422)
        if len(data) > MAX_UPLOAD_BYTES:
            raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
        warnings = warnings if warnings is not None else []
        extension = Path(filename).suffix.lower()
        try:
            if extension == ".csv":
                table = read_table(data, filename, order_csv=True)
                sheet = ""
            elif extension in {".xlsx", ".xls"}:
                table, sheet = read_order_sheet(
                    data, xls=extension == ".xls", sheet=sheet, warnings=warnings
                )
            else:
                raise TableReadError("仅支持 XLSX、XLS 或 CSV 文件")
        except csv.Error as exc:
            raise AppError("ORDERS_READ_FAILED", "CSV 格式错误或单元格过长，请核实", 422) from exc
        except TableReadError as exc:
            raise AppError("ORDERS_READ_FAILED", f"{filename}：{exc}", 422) from exc
        source_rows = list(table.source_rows)
        rows = parse_order_table(table, warnings=warnings, source_rows=source_rows)
        with self._lock:
            saved = self.replace(rows)
            self.filename = filename
            self.sheet = sheet
            self.source_rows = source_rows
            self.origin = origin
            self.suppliers = list(suppliers or [])
            self.warnings = list(warnings)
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
        self,
        rows: Iterable[dict[str, str]],
        revision: int | None = None,
        *,
        origin: str | None = None,
        suppliers: list[str] | None = None,
    ) -> list[dict[str, str]]:
        materialized = [dict(row) for row in rows]
        if not materialized:
            raise AppError("ORDERS_EMPTY", "订单不能为空", 422)
        with self._lock:
            if revision is not None and revision != self.revision:
                raise AppError("ORDERS_CHANGED", "订单已被替换，请刷新后重新核对", 409)
            sizes = self.temporary_sizes()
            if revision is None:
                sizes.clear()
            elif self._sizes:
                # In-place edits retain only unchanged SAP/packaging-unit pairs.
                units: dict[str, set[str]] = {}
                for r in materialized:
                    units.setdefault(r["drug_sap"].strip(), set()).add(r["unit"].strip())
                sizes = {k: v for k, v in self._sizes.items() if units.get(k) == {v["unit"]}}
            current_origin = self.origin if origin is None else origin
            current_suppliers = self.suppliers if suppliers is None else list(suppliers)
            if self._journal:
                if revision is None:
                    raise AppError("ORDERS_CHANGED", "缺少订单修订，请刷新", 409)
                if (
                    materialized == self._rows
                    and sizes == self._sizes
                    and self.origin == current_origin
                    and self.suppliers == current_suppliers
                ):
                    return self.rows()
                self._journal.save(
                    self._owner,
                    self.batch,
                    revision,
                    materialized,
                    sizes,
                    origin=origin,
                    suppliers=suppliers,
                )
            self.revision += 1
            self.origin = current_origin
            self.suppliers = current_suppliers
            if revision is None or len(materialized) != len(self.source_rows):
                self.warnings = []
                self.source_rows = list(range(1, len(materialized) + 1))
            self._sizes = sizes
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
            if self._journal and self._sizes:
                state = self._journal.read(self._owner, self.batch)
                self._sizes = state["sizes"]
                self.revision = state["revision"]
                return
            for product in products:
                sap = product["sap_code"]
                if sap in self._sizes and has_dimensions(product):
                    del self._sizes[sap]

    def change_dimensions(
        self,
        revision: int,
        sap: str,
        resolve: Callable[[list[dict[str, str]], dict[str, str] | None], dict[str, str] | None],
        *,
        published: bool = False,
    ) -> None:
        with self._lock:
            if revision != self.revision:
                raise AppError("ORDERS_CHANGED", "订单或临时尺寸已变化，请刷新后重新核对", 409)
            previous = self._sizes.get(sap)
            updated = resolve(self.rows(), previous)
            if updated == previous:
                return
            sizes = self.temporary_sizes()
            if updated is None:
                sizes.pop(sap, None)
            else:
                sizes[sap] = updated
            if self._journal and not published:
                self._journal.save(self._owner, self.batch, revision, self.rows(), sizes)
            self._sizes = sizes
            self.revision += 1
            if self._on_change:
                self._on_change()
