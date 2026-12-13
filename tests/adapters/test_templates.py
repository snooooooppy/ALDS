import io

import pytest
from openpyxl import load_workbook

from alds.adapters.spreadsheets.catalog import DATASET_KINDS
from alds.adapters.spreadsheets.schemas import (
    CAP4_FIELDS,
    ORDER_FIELDS,
    QUOTES_EXTRA,
    QUOTES_FIELDS,
    normalize_order_header,
    resolve_header,
)
from alds.adapters.spreadsheets.templates import template_workbook


def _header(blob: bytes, sheet_name: str | None = None) -> list[str]:
    workbook = load_workbook(io.BytesIO(blob))
    sheet = workbook[sheet_name or workbook.sheetnames[0]]
    return [cell.value for cell in sheet[1]]


@pytest.mark.parametrize("kind", [item.key for item in DATASET_KINDS])
def test_template_header_matches_schema(kind: str) -> None:
    blob = template_workbook(kind)
    header = _header(blob)
    meta = next(item for item in DATASET_KINDS if item.key == kind)
    assert header == [field.cn for field in meta.fields]

    if kind == "orders":
        mode, _mapping = normalize_order_header(header)
        assert mode == "35"
    elif kind == "quotes":
        resolve_header(header, QUOTES_FIELDS, allow_extra=QUOTES_EXTRA)
    else:
        resolve_header(header, meta.fields)


def test_orders_template_formats_text_columns_and_examples() -> None:
    workbook = load_workbook(io.BytesIO(template_workbook("orders")))
    sheet = workbook["订单上传模板"]
    header = [cell.value for cell in sheet[1]]
    column = header.index("收货中心SAP编号") + 1
    assert sheet.cell(row=2, column=column).number_format == "@"
    assert workbook["填写示例"].max_row == 4
    assert [cell.value for cell in workbook["填写示例"][1]] == [
        field.cn for field in ORDER_FIELDS
    ]


def test_cap_project_shape() -> None:
    header = _header(template_workbook("cap", shape="project"))
    assert header == [field.cn for field in CAP4_FIELDS]
