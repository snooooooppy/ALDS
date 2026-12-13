"""按列契约生成空白模板（CSV/XLSX 导入前下载）。"""

from __future__ import annotations

import io
from collections.abc import Sequence

from openpyxl import Workbook


def build_template(
    label: str, columns: Sequence[str], labels: dict[str, str], rows: Sequence[dict[str, str]] = ()
) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    if worksheet is None:
        worksheet = workbook.create_sheet()
    worksheet.title = label[:31]
    worksheet.append([labels.get(column, column) for column in columns])
    worksheet.freeze_panes = "A2"

    from openpyxl.utils import get_column_letter

    if "temperature" in columns:
        from openpyxl.worksheet.datavalidation import DataValidation

        from alds.domain.master import TEMPERATURES

        col = get_column_letter(columns.index("temperature") + 1)
        rule = DataValidation(
            type="list", formula1='"' + ",".join(TEMPERATURES) + '"', showErrorMessage=True
        )
        rule.error = "每行只选择一个温区"
        worksheet.add_data_validation(rule)
        rule.add(f"{col}2:{col}50001")
    for idx in range(1, len(columns) + 1):
        worksheet.column_dimensions[get_column_letter(idx)].width = 22
    for name in ("volume_range", "sap_code", "box_id", "supplier_id", "temperature"):
        if name in columns:
            worksheet.column_dimensions[
                get_column_letter(columns.index(name) + 1)
            ].number_format = "@"
    for index, row in enumerate(rows, 2):
        for j, k in enumerate(columns, 1):
            worksheet.cell(index, j, row[k]).data_type = "s"
    notes = workbook.create_sheet("字段说明")
    notes.append(["内部字段", "中文列名", "说明"])
    for column in columns:
        notes.append(
            [
                column,
                labels.get(column, column),
                "闭区间，如 0-15" if column == "volume_range" else "必填",
            ]
        )

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()
