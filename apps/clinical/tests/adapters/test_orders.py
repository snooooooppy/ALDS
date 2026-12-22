from __future__ import annotations

import pytest

from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import Table
from alds.domain import schema
from alds.shared.errors import AppError


def _table(header: list[str], row: dict[str, str]) -> Table:
    return Table(headers=tuple(header), rows=(tuple(row.get(column, "") for column in header),))


def _base_row(header: list[str], **values: str) -> dict[str, str]:
    row = dict.fromkeys(header, "")
    row.update(values)
    return row


def test_parse_separate_backup_fields() -> None:
    header = list(schema.ORDER_COLUMNS)
    row = _base_row(
        header,
        **{
            "方案编号": "P1",
            "中心编号（如：01， 02）": "01",
            "收货中心SAP编号": "001",
            "药物SAP编码": "SAP1",
            "药物名称": "示例药品",
            "运输温区": "2~8℃",
            "最小包装单位": "盒",
            "数量（不拆盒发货，单只产品请注意数量）": "5",
            "医院所在城市": "北京",
            "Backup收货人": "张三",
            "Backup联系方式": "13800000000",
        },
    )

    rows = parse_order_table(_table(header, row))

    assert rows[0]["backup_receiver"] == "张三"
    assert rows[0]["backup_contact"] == "13800000000"
    assert rows[0]["qty"] == "5"
    assert rows[0]["plan_id"] == "P1"


def test_parse_order_rejects_fractional_quantity() -> None:
    header = list(schema.ORDER_COLUMNS)
    row = _base_row(
        header,
        **{
            "方案编号": "P1",
            "中心编号（如：01， 02）": "01",
            "收货中心SAP编号": "001",
            "药物SAP编码": "SAP1",
            "药物名称": "示例药品",
            "运输温区": "2~8℃",
            "最小包装单位": "盒",
            "数量（不拆盒发货，单只产品请注意数量）": "1.5",
            "医院所在城市": "北京",
        },
    )

    with pytest.raises(AppError) as exc:
        parse_order_table(_table(header, row))

    assert exc.value.code == "ORDER_QTY_INVALID"
