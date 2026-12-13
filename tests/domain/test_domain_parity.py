"""关键纯函数的逐输入新旧对照。"""

from __future__ import annotations

import csv
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROTOTYPE = ROOT / "prototype"
if str(PROTOTYPE) not in sys.path:
    sys.path.insert(0, str(PROTOTYPE))

import boxrec as proto_engine  # noqa: E402
import v5_schema as proto_schema  # noqa: E402
import volume_sim as proto_packing  # noqa: E402

from alds.domain import engine, packing, schema  # noqa: E402


def _read_csv(name: str) -> list[dict[str, str]]:
    path = PROTOTYPE / "data" / name
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _outcome(func: Any, *args: Any) -> tuple[Any, ...]:
    try:
        return ("ok", func(*args))
    except Exception as exc:  # noqa: BLE001 - 对照的是两侧异常文本
        return ("error", type(exc).__name__, str(exc))


@pytest.mark.parametrize("qty", range(1, 31))
def test_choose_boxes_matches(qty: int) -> None:
    capacities = {"B_S": 6, "B_M": 12, "B_L": 20}

    old = proto_engine.choose_boxes(qty, capacities, proto_engine.RuleConfig())
    new = engine.choose_boxes(qty, capacities, engine.RuleConfig())

    assert old == new


@pytest.mark.parametrize("qty", [1, 5, 12, 25, 40])
def test_select_boxes_matches(qty: int) -> None:
    capacities = {"B1": 5, "B2": 11, "B3": 30}

    old = proto_engine.select_boxes(qty, capacities, proto_engine.RuleConfig())
    new = engine.select_boxes(qty, capacities, engine.RuleConfig())

    assert old == new


@pytest.mark.parametrize(
    "raw",
    [
        "2~8℃",
        "2-8",
        " 15～25℃ ",
        "-25~-15℃",
        "0~30",
        "-100~-20",
        "（含温度记录）2~8",
        "整车温控",
        "abc",
    ],
)
def test_zone_key_matches(raw: str) -> None:
    assert _outcome(proto_engine.zone_key_from_raw, raw) == _outcome(engine.zone_key_from_raw, raw)


@pytest.mark.parametrize("raw", ["北京", "北京市", "苏州市", "苏州", "江苏省", "", "未知城市"])
def test_norm_city_matches(raw: str) -> None:
    region = {"北京": "北京", "苏州市": "苏州", "苏州": "苏州"}

    old_city, old_issue = proto_engine.norm_city(raw, region)
    new_city, new_issue = engine.norm_city(raw, region)

    assert old_city == new_city
    assert (old_issue is None) == (new_issue is None)
    if old_issue is not None and new_issue is not None:
        assert asdict(old_issue) == asdict(new_issue)


def test_order_key_matches() -> None:
    rows = [
        {
            "方案编号": "P001",
            "中心编号（如：01， 02）": "01",
            "收货中心SAP编号": "0010000709",
        },
        {
            "方案编号": "P002",
            "中心编号（如：01， 02）": "",
            "收货中心SAP编号": "0010000710",
        },
    ]

    for row in rows:
        assert proto_schema.order_key(row) == schema.order_key(row)


@pytest.mark.parametrize("case", proto_schema.BACKUP_CASES, ids=lambda case: case["id"])
def test_split_backup_matches(case: dict[str, Any]) -> None:
    for raw in case["raws"]:
        assert asdict(proto_schema.split_backup(raw)) == asdict(schema.split_backup(raw))


@pytest.mark.parametrize("value", ["0.80", "1", "0.01", "0", "1.1", "-0.1", "abc", "", None, 0.5])
def test_validate_alpha_matches(value: object) -> None:
    assert _outcome(proto_schema.validate_alpha, value) == _outcome(schema.validate_alpha, value)


def test_product_volume_index_matches() -> None:
    rows = _read_csv("产品体积主数据.csv")
    old_issues: list[Any] = []
    new_issues: list[Any] = []

    old = proto_packing.build_product_volume_index(rows, old_issues)
    new = packing.build_product_volume_index(rows, new_issues)

    assert old == new
    assert [asdict(issue) for issue in old_issues] == [asdict(issue) for issue in new_issues]


def test_box_geo_index_matches() -> None:
    rows = _read_csv("箱型几何规格.csv")
    old_issues: list[Any] = []
    new_issues: list[Any] = []

    old = proto_packing.build_box_geo_index(rows, old_issues)
    new = packing.build_box_geo_index(rows, new_issues)

    assert old == new
    assert [asdict(issue) for issue in old_issues] == [asdict(issue) for issue in new_issues]
