from __future__ import annotations

import io
import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")
EDIT_FILL = PatternFill("solid", fgColor="FFFFE3A1")
_NUMERIC = re.compile(r"^-?\d+(?:\.\d+)?$")
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def safe_cell[T](value: T) -> T | str:
    """在导出时标出 XML 不支持的字符，并避免 Excel 将外部文本当作公式。"""
    if not isinstance(value, str):
        return value
    text = _INVALID_XML.sub("\ufffd", value)
    if text[:1] in _DANGEROUS and not _NUMERIC.match(text):
        return "'" + text
    return text


def build_workbook(
    sheets: list[tuple[str, list[list[Any]], tuple[int, ...]]],
    *,
    widths: Mapping[str, tuple[int, ...]],
    edit_notes: dict[str, dict[tuple[int, int], str]] | None = None,
) -> bytes:
    workbook = Workbook()
    default = workbook.active
    if default is not None:
        workbook.remove(default)
    for title, rows, text_columns in sheets:
        worksheet = workbook.create_sheet(title=title[:31])
        for row in rows:
            worksheet.append([safe_cell(value) for value in row])
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        for (row_no, col_no), history in (edit_notes or {}).get(title, {}).items():
            cell = worksheet.cell(row_no, col_no)
            cell.fill = EDIT_FILL
            cell.comment = Comment(_INVALID_XML.sub("\ufffd", history), "ALDS")
        for i, width in enumerate(widths[title], 1):
            worksheet.column_dimensions[get_column_letter(i)].width = width
        for cell in worksheet[1]:
            cell.font = Font(bold=True)
        for row in worksheet.iter_rows(min_row=2):
            for cell in row:
                if cell.column in text_columns:
                    cell.number_format = "@"
                elif isinstance(cell.value, Decimal):
                    cell.number_format = "0.00"
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()
