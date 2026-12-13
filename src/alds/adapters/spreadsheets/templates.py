"""按列契约生成空白模板（CSV/XLSX 导入前下载）。"""

from __future__ import annotations

import io
from collections.abc import Sequence

from openpyxl import Workbook

from alds.adapters.spreadsheets.reader import read_table


def build_template(label: str, columns: Sequence[str], labels: dict[str, str]) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    if worksheet is None:
        worksheet = workbook.create_sheet()
    worksheet.title = label[:31]
    worksheet.append([labels.get(column, column) for column in columns])
    worksheet.freeze_panes = "A2"

    notes = workbook.create_sheet("字段说明")
    notes.append(["内部字段", "中文列名", "说明"])
    for column in columns:
        notes.append([column, labels.get(column, column), "必填"])

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def template_from_existing(data: bytes, filename: str) -> bytes:
    """预留：从已导入文件生成模板。"""
    table = read_table(data, filename)
    return build_template(filename, list(table.headers), {})
