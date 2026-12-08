import csv
import io
from pathlib import Path

import pytest

from alds.adapters.spreadsheets.backup import split_backup
from alds.adapters.spreadsheets.parsers import DatasetValidationError, parse_dataset
from alds.adapters.spreadsheets.reader import read_rows
from alds.adapters.spreadsheets.schemas import (
    BACKUP_MERGED,
    ORDER_FIELDS,
    HeaderError,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _read(relative: str) -> bytes:
    return (FIXTURES / relative).read_bytes()


def _csv_bytes(header: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8-sig")


def test_read_csv_drops_empty_rows() -> None:
    rows = read_rows("x.csv", "a,b\n1,2\n,\n".encode("utf-8-sig"))
    assert rows == [["a", "b"], ["1", "2"]]


def test_parse_quotes_legacy_english_header() -> None:
    parsed = parse_dataset("quotes", "q.csv", _read("data/quotes_v2/分配报价_S1_生生物流.csv"))
    assert parsed.kind == "quotes"
    assert len(parsed.rows) == 72
    first = parsed.rows[0]
    assert first["supplier_id"] == "S1"
    assert first["price_zone_group_id"] == "G1"
    assert first["unit_price"] == "240.00"
    assert first["tax_included"] == "Y"


def test_parse_geo_legacy_english_header() -> None:
    parsed = parse_dataset("geo", "g.csv", _read("data/箱型几何规格.csv"))
    assert len(parsed.rows) == 14
    first = parsed.rows[0]
    assert first["box_id"] == "BX28"
    assert first["nominal_volume_l"] == "28"
    assert first["dim_unit"] == "mm"


def test_parse_products_legacy_english_header() -> None:
    parsed = parse_dataset("pv", "p.csv", _read("data/产品体积主数据.csv"))
    assert len(parsed.rows) == 8
    first = parsed.rows[0]
    assert first["sap_code"] == "CN05-IBI363010"
    assert first["volume_l_per_unit"] == "0.4800"


def test_parse_capacity_legacy_project_shape() -> None:
    parsed = parse_dataset("cap", "c.csv", _read("data/分配模拟容量矩阵.csv"))
    assert len(parsed.rows) == 24
    assert parsed.meta["shape"] == "project"
    assert parsed.rows[0]["project_id"] == "P001"
    assert parsed.rows[0]["max_qty"] == "11"


def _order_header() -> list[str]:
    return [field.cn for field in ORDER_FIELDS]


def _order_values() -> dict[str, str]:
    return {
        "plan_id": "P1",
        "center_id": "01",
        "center_sap": "SAPC",
        "sap_code": "SAP1",
        "drug_name": "药",
        "zone_raw": "2-8℃",
        "qty": "10",
        "hospital_city": "北京",
    }


def test_parse_orders_35_columns() -> None:
    values = _order_values()
    row = [values.get(field.key, "") for field in ORDER_FIELDS]
    parsed = parse_dataset("orders", "o.csv", _csv_bytes(_order_header(), [row]))
    assert parsed.meta["mode"] == "35"
    assert len(parsed.rows) == 1
    assert parsed.rows[0]["order_id"] == "P1|01|SAPC"
    assert parsed.rows[0]["qty"] == 10


def test_parse_orders_34_columns_splits_backup() -> None:
    header = [
        field.cn
        for field in ORDER_FIELDS
        if field.key not in {"backup_receiver", "backup_contact"}
    ] + [BACKUP_MERGED.cn]
    values = _order_values()
    row = []
    for name in header:
        if name == BACKUP_MERGED.cn:
            row.append("黄茹-15011078757")
        else:
            key = next(field.key for field in ORDER_FIELDS if field.cn == name)
            row.append(values.get(key, ""))

    parsed = parse_dataset("orders", "o.csv", _csv_bytes(header, [row]))
    assert parsed.meta["mode"] == "34"
    assert parsed.rows[0]["backup_receiver"] == "黄茹"
    assert parsed.rows[0]["backup_contact"] == "15011078757"
    assert parsed.rows[0]["backup_need_review"] is False


def test_parse_orders_reads_xlsx() -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(_order_header())
    values = _order_values()
    sheet.append([values.get(field.key, "") for field in ORDER_FIELDS])
    buffer = io.BytesIO()
    workbook.save(buffer)

    parsed = parse_dataset("orders", "o.xlsx", buffer.getvalue())
    assert len(parsed.rows) == 1
    assert parsed.rows[0]["order_id"] == "P1|01|SAPC"


def test_header_missing_column_rejected() -> None:
    header = [field.cn for field in ORDER_FIELDS if field.key != "qty"]
    with pytest.raises(HeaderError):
        parse_dataset("orders", "o.csv", _csv_bytes(header, [[""] * len(header)]))


def test_quotes_missing_column_rejected() -> None:
    header = [
        "供应商编码",
        "供应商名称",
        "是否含税",
        "报价温区组编码",
        "组内业务温区",
        "体积档编码",
        "体积档名称",
        "档位下限（L）",
        "档位上限（L）",
        "始发城市",
        "目的城市",
    ]
    with pytest.raises(HeaderError):
        parse_dataset("quotes", "q.csv", _csv_bytes(header, [[""] * len(header)]))


def test_duplicate_rate_rejected() -> None:
    header = [field.cn for field in __import__(
        "alds.adapters.spreadsheets.schemas", fromlist=["QUOTES_FIELDS"]
    ).QUOTES_FIELDS]
    row = ["S1", "供应商", "Y", "G1", "2-8℃", "V1", "0-15L", "0", "15", "苏州", "北京", "10.00"]
    with pytest.raises(DatasetValidationError) as exc:
        parse_dataset("quotes", "q.csv", _csv_bytes(header, [row, row]))
    assert "重复" in str(exc.value)


@pytest.mark.parametrize(
    ("raw", "name", "contact"),
    [
        (
            "【GCP 药房/联系电话： 0571-88122202， 0571-88123733】",
            "GCP药房",
            "0571-88122202， 0571-88123733",
        ),
        ("【黄茹-15011078757】", "黄茹", "15011078757"),
        (
            "【Secondary contact/第二联系人：弥文娟 Contact number/联系电话：17757424472】",
            "弥文娟",
            "17757424472",
        ),
        ("", "", ""),
        ("【】", "", ""),
        ("0571-88122202", "", "0571-88122202"),
        (
            "第二联系人：李雷 / 联系电话：13800000000，010-88886666；备用电话 13900000000",
            "李雷",
            "13800000000，010-88886666，13900000000",
        ),
        ("王芳 021-12345678 13911112222", "王芳", "021-12345678，13911112222"),
    ],
)
def test_split_backup_cases(raw: str, name: str, contact: str) -> None:
    split = split_backup(raw)
    assert split.name == name
    assert split.contact == contact
    assert split.need_review is False
