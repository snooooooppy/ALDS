"""按列契约生成空白模板（CSV/XLSX 导入前下载）。"""

from __future__ import annotations

import io
from collections.abc import Sequence
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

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
        rule = DataValidation(type="list", formula1=formula, showErrorMessage=True)
        if "unit_price" in columns:
            rule.promptTitle = "适用温区"
            rule.prompt = "请选择已启用的运输温区。新温区请先在温区字典维护。"
            rule.showInputMessage = True
        rule.error = "每行只选择一个温区"
        worksheet.add_data_validation(rule)
        rule.add(f"{col}2:{col}50001")
    widths = {"name": 62, "sap_code": 26, "dest_city": 28}
    for idx, field in enumerate(columns, 1):
        worksheet.column_dimensions[get_column_letter(idx)].width = widths.get(field, 22)
    for name in ("sap_code", "box_id", "supplier_id", "temperature"):
        if name in columns:
            worksheet.column_dimensions[
                get_column_letter(columns.index(name) + 1)
            ].number_format = "@"
    pending = PatternFill("solid", fgColor="FFF0CA")
    for index, row in enumerate(rows, 2):
        for j, k in enumerate(columns, 1):
            cell = worksheet.cell(index, j)
            value = row[k]
            if k.endswith(("_mm", "_hours")) or k == "unit_price":
                if not value or Decimal(value) == 0:
                    cell.fill = pending
                # Keep high precision input as text if Excel would lose digits.
                if value and len(Decimal(value).as_tuple().digits) <= 15:
                    cell.value = Decimal(value)
                    if k == "unit_price":
                        cell.number_format = "0.00#"
                    continue
            if value:
                cell.value = value
                cell.data_type = "s"
    worksheet.auto_filter.ref = worksheet.dimensions
    notes = workbook.create_sheet("字段说明")
    notes.append(["内部字段", "中文列名", "说明"])
    notes.column_dimensions["A"].width = 26
    notes.column_dimensions["B"].width = 26
    notes.column_dimensions["C"].width = 72
    descriptions = {
        "unit_price": "必填，每箱单价（元），大于零，最多三位小数。",
        "duration_hours": "必填，线路时效（小时），大于零。",
        "box_id": "必填。按供应商、箱型和运输温区精确关联。",
    }
    for column in columns:
        if column.endswith("_mm"):
            unit = "箱型有效内尺寸" if column.startswith("inner_") else "单个最小包装尺寸"
            descriptions[column] = unit + "（毫米）。留空或为零时待补，不参与自动装箱。"
        notes.append(
            [
                column,
                labels.get(column, column),
                descriptions.get(column, "必填"),
            ]
        )

    notes.freeze_panes = "A2"
    notes.auto_filter.ref = notes.dimensions
    if "temperature" in columns:
        notes.column_dimensions["C"].width = 82
        for sheet in (worksheet, notes):
            sheet.row_dimensions[1].height = 26
            if sheet.sheet_properties.pageSetUpPr is not None:
                sheet.sheet_properties.pageSetUpPr.fitToPage = True
            sheet.page_setup.fitToWidth = 1
            sheet.page_setup.fitToHeight = 0
            sheet.print_title_rows = "1:1"
            for header in sheet[1]:
                header.fill = PatternFill("solid", fgColor="184A72")
                header.font = Font(color="FFFFFF", bold=True)
                header.alignment = Alignment(vertical="center", horizontal="center")
        for cells in notes.iter_rows(min_row=2):
            notes.row_dimensions[cells[0].row].height = 34
            for cell in cells:
                cell.alignment = Alignment(vertical="center", wrap_text=True)
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()
