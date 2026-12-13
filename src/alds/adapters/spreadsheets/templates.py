"""按列契约生成空白模板（CSV/XLSX 导入前下载）。"""

from __future__ import annotations

import io
from collections.abc import Sequence

from openpyxl import Workbook

from alds.domain.master import TEMPERATURES


def build_template(
    label: str,
    columns: Sequence[str],
    labels: dict[str, str],
    rows: Sequence[dict[str, str]] = (),
    *,
    temperatures: Sequence[str] = TEMPERATURES,
) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    if worksheet is None:
        worksheet = workbook.create_sheet()
    worksheet.title = label[:31]
    worksheet.append([labels.get(column, column) for column in columns])
    worksheet.freeze_panes = "A2"

    from openpyxl.utils import get_column_letter

    zone_column = "temperature" if "temperature" in columns else "运输温区"
    if zone_column in columns:
        from openpyxl.worksheet.datavalidation import DataValidation

        col = get_column_letter(columns.index(zone_column) + 1)
        formula = '"' + ",".join(temperatures) + '"'
        if len(formula) > 255:
            from openpyxl.workbook.defined_name import DefinedName

            options = workbook.create_sheet("温区选项")
            for i, t in enumerate(temperatures, 1):
                options.cell(i, 1, t).data_type = "s"
            options.sheet_state = "hidden"
            workbook.defined_names.add(
                DefinedName(
                    "TemperatureOptions", attr_text=f"'温区选项'!$A$1:$A${len(temperatures)}"
                )
            )
            formula = "TemperatureOptions"
        rule = DataValidation(
            type="list", formula1=formula, showErrorMessage="unit_price" not in columns
        )
        if "unit_price" in columns:
            rule.promptTitle = "适用温区"
            rule.prompt = "可从列表选择或手填一个温区，如 -25至-15℃。新温区随报价导入。"
            rule.showInputMessage = True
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
