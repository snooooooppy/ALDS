import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import read_table
from alds.adapters.spreadsheets.templates import build_template
from alds.shared.errors import AppError
from alds_spreadsheet.reader import ReadLimits, TableReadError
from alds_spreadsheet.reader import read_table as parse
from alds_spreadsheet.writer import build_workbook
from commercial.carton_example import example_preview, example_workbook


def test_distinct_templates_and_limits() -> None:
    clinical = build_template(
        "物料尺寸", ["sap_code"], {"sap_code": "物料编码"}, [{"sap_code": "00001"}]
    )
    with pytest.raises(TableReadError, match="外箱示例列"):
        example_preview(clinical)
    commercial = example_workbook()
    with pytest.raises(AppError) as error:
        parse_order_table(read_table(commercial, "cartons.xlsx"))
    assert error.value.code == "ORDER_HEADERS_MISMATCH"
    with pytest.raises(TableReadError, match="行数"):
        parse(commercial, "test.xlsx", ReadLimits(5, 1, 1024 * 1024))
    with pytest.raises(TableReadError, match="体积"):
        parse(commercial, "test.xlsx", ReadLimits(5, 3, 1))
    assert len(example_preview(commercial)) == 3
    assert read_table(clinical, "template.xlsx").rows == (("00001",),)
    assert load_workbook(io.BytesIO(commercial)).sheetnames == ["完整外箱示例"]


def test_workbook_formats_and_comments_are_per_call() -> None:
    data = build_workbook(
        [("示例", [["编码", "金额"], ["=A2", Decimal("12.30")]], (1,))],
        widths={"示例": (20, 30)},
        edit_notes={"示例": {(2, 2): "示例调整"}},
    )
    sheet = load_workbook(io.BytesIO(data)).worksheets[0]
    assert sheet["A2"].value == "'=A2"
    assert sheet["A2"].number_format == "@"
    assert sheet["B2"].number_format == "0.00"
    assert sheet["B2"].comment.text == "示例调整"
    assert load_workbook(io.BytesIO(example_workbook())).worksheets[0]["B2"].comment is None
