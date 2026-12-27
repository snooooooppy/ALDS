from __future__ import annotations

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import Table
from alds.domain import schema


def _order_table(qty: str, *, backup_receiver: str = "", backup_contact: str = "") -> Table:
    header = tuple(schema.ORDER_COLUMNS)
    row = {
        "方案编号": "P1",
        "中心编号（如：01， 02）": "01",
        "收货中心SAP编号": "001",
        "药物SAP编码": "SAP1",
        "药物名称": "示例药品",
        "运输温区": "2~8℃",
        "最小包装单位": "盒",
        "数量（不拆盒发货，单只产品请注意数量）": qty,
        "医院所在城市": "北京",
        "Backup收货人": backup_receiver,
        "Backup联系方式": backup_contact,
    }
    return Table(headers=header, rows=(tuple(row.get(column, "") for column in header),))


def test_parse_separate_backup_fields() -> None:
    table = _order_table("5", backup_receiver="张三", backup_contact="13800000000")
    rows = parse_order_table(table)

    assert rows[0]["backup_receiver"] == "张三"
    assert rows[0]["backup_contact"] == "13800000000"
    assert rows[0]["qty"] == "5"
    assert rows[0]["plan_id"] == "P1"


def test_parse_order_preserves_fractional_quantity() -> None:
    assert parse_order_table(_order_table("1.5"))[0]["qty"] == "1.5"
