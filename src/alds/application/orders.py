"""当次订单会话（仅进程内存，应用退出即清空）。"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import TableReadError, read_table
from alds.config.constants import MAX_UPLOAD_BYTES
from alds.shared.errors import AppError


class OrderSession:
    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self._on_change = on_change
        self._rows: list[dict[str, str]] = []
        self._lock = threading.RLock()

    def import_file(self, filename: str, data: bytes) -> list[dict[str, str]]:
        if not data:
            raise AppError("ORDERS_EMPTY", "订单文件为空", 422)
        if len(data) > MAX_UPLOAD_BYTES:
            raise AppError("FILE_TOO_LARGE", f"{filename} 超过 20MB", 413)
        try:
            table = read_table(data, filename)
        except TableReadError as exc:
            raise AppError("ORDERS_READ_FAILED", f"{filename}：{exc}", 422) from exc
        rows = parse_order_table(table)
        with self._lock:
            self._rows = rows
            if self._on_change:
                self._on_change()
        return [dict(row) for row in rows]

    def replace(self, rows: Iterable[dict[str, str]]) -> list[dict[str, str]]:
        materialized = [dict(row) for row in rows]
        if not materialized:
            raise AppError("ORDERS_EMPTY", "订单不能为空", 422)
        with self._lock:
            self._rows = materialized
            if self._on_change:
                self._on_change()
        return [dict(row) for row in materialized]

    def rows(self) -> list[dict[str, str]]:
        with self._lock:
            return [dict(row) for row in self._rows]
