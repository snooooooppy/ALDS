"""读取 CSV / XLSX 为二维字符串表。"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook


class UnsupportedFormat(ValueError):
    pass


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Y" if value else "N"
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_rows(filename: str, content: bytes) -> list[list[str]]:
    suffix = Path(filename).suffix.lower()
    if suffix == ".csv":
        text = content.decode("utf-8-sig")
        raw = list(csv.reader(io.StringIO(text)))
    elif suffix == ".xlsx":
        workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
        try:
            sheet = workbook.worksheets[0]
            raw = [[_cell_text(cell) for cell in row] for row in sheet.iter_rows(values_only=True)]
        finally:
            workbook.close()
    else:
        raise UnsupportedFormat("仅支持 .csv / .xlsx")

    rows = [[_cell_text(cell) for cell in row] for row in raw]
    return [row for row in rows if any(cell for cell in row)]


def read_table(filename: str, content: bytes) -> tuple[list[str], list[list[str]]]:
    rows = read_rows(filename, content)
    if not rows:
        raise ValueError("文件没有数据行")
    header = [cell.strip() for cell in rows[0]]
    return header, rows[1:]


__all__ = ["UnsupportedFormat", "read_rows", "read_table"]
