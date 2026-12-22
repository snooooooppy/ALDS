import io

import pytest
from openpyxl import load_workbook

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import read_table
from alds.adapters.spreadsheets.templates import build_template
from alds.shared.errors import AppError
from alds_spreadsheet.reader import ReadLimits, TableReadError
from alds_spreadsheet.reader import read_table as parse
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

    assert load_workbook(io.BytesIO(example_workbook())).worksheets[0]["B2"].comment is None
