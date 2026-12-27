"""非装箱规则的回归样本，预期值取自迁移前的 2ce7a18。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from alds.domain import engine, packing, schema


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2~8℃", "2~8"),
        ("2-8", "2~8"),
        (" 15～25℃ ", "15~25"),
        ("-25~-15℃", None),
        ("0~30", "0~30"),
        ("-100~-20", None),
        ("（含温度记录）2~8", "2~8"),
        ("整车温控", None),
        ("abc", None),
    ],
)
def test_zone_key_matches(raw: str, expected: str | None) -> None:
    assert engine.zone_key_from_raw(raw) == expected


@pytest.mark.parametrize(
    ("raw", "city", "code"),
    [
        ("北京", "北京", None),
        ("北京市", "北京", None),
        ("苏州市", "苏州", None),
        ("苏州", "苏州", None),
        ("江苏省", None, "PROVINCE_LEVEL_NOT_CITY"),
        ("", None, "CITY_EMPTY"),
        ("未知城市", None, "CITY_UNMAPPED"),
    ],
)
def test_norm_city_matches(raw: str, city: str | None, code: str | None) -> None:
    region = {"北京": "北京", "苏州市": "苏州", "苏州": "苏州"}
    result, issue = engine.norm_city(raw, region)
    assert result == city
    if code is None:
        assert issue is None
    else:
        assert (issue.code, issue.severity, issue.raw) == (code, "FATAL", raw)


@pytest.mark.parametrize(
    ("plan", "center", "sap", "expected"),
    [
        ("P001", "01", "0010000709", "P001|01|0010000709"),
        ("P002", "", "0010000710", "P002||0010000710"),
    ],
)
def test_order_key_matches(plan: str, center: str, sap: str, expected: str) -> None:
    row = {"方案编号": plan, "中心编号（如：01， 02）": center, "收货中心SAP编号": sap}
    assert schema.order_key(row) == expected


@pytest.mark.parametrize("case", schema.BACKUP_CASES, ids=lambda case: case["id"])
def test_split_backup_matches(case: dict[str, Any]) -> None:
    expected = schema.BackupSplit(
        case["name_expected"], case["contact_expected"], case["need_review"]
    )
    for raw in case["raws"]:
        assert schema.split_backup(raw) == expected


@pytest.mark.parametrize("value", ["0.80", "1", "0.01", 0.5])
def test_validate_alpha_matches(value: object) -> None:
    assert schema.validate_alpha(value) == str(value)


@pytest.mark.parametrize("value", ["0", "1.1", "-0.1", "abc", "", None])
def test_invalid_alpha_message_matches(value: object) -> None:
    if value in ("", None):
        message = "不能为空（取值 0<α≤1，默认 0.80）"
    elif value == "abc":
        message = "必须是数字：abc"
    else:
        message = f"超出范围（0<α≤1）：{value}"
    with pytest.raises(ValueError) as exc:
        schema.validate_alpha(value)
    assert str(exc.value) == "箱型容积折减系数 α " + message


@pytest.mark.parametrize(
    ("length", "width", "height", "calculated", "override"),
    [
        (100, 80, 60, "0.4800", None),
        (150, 100, 80, "1.2000", None),
        (90, 70, 50, "0.3150", None),
        (200, 150, 100, "3.0000", None),
        (120, 90, 70, "0.7560", None),
        (180, 120, 90, "1.9440", None),
        (250, 180, 120, "5.4000", None),
        (110, 85, 65, "0.6078", "0.6500"),
        (1, 1, 1, "0.0000", "0.1000"),
    ],
)
def test_product_volume_index_matches(
    length: int, width: int, height: int, calculated: str, override: str | None
) -> None:
    row = {
        "sap_code": "A",
        "dim_unit": "mm",
        "length_mm": str(length),
        "width_mm": str(width),
        "height_mm": str(height),
        "volume_l_per_unit": override or calculated,
        "volume_source": "manual" if override else "calc",
        "override_reason": "含内置蓄冷片" if override else "",
    }
    issues: list[engine.Issue] = []
    result = packing.build_product_volume_index([row], issues)["A"]
    assert result["dim_volume_l_calc"] == Decimal(calculated)
    assert result["v"] == Decimal(override or calculated)
    assert result["volume_source"] == row["volume_source"]
    assert result["override_reason"] == row["override_reason"]
    assert not issues


def test_box_geo_index_matches() -> None:
    # 同名箱型在不同供应商下分别保留系数及其确认状态。
    specs = {
        28: (304, "22.48"),
        56: (383, "44.95"),
        70: (412, "55.95"),
        97: (459, "77.36"),
        130: (507, "104.26"),
        290: (662, "232.09"),
    }
    rows = []
    expected = {}
    for supplier, volumes in [
        ("S1", [28, 56, 70, 97, 130, 290]),
        ("S2", [28, 56, 70, 130]),
        ("S3", [56, 97, 130, 290]),
    ]:
        for volume in volumes:
            size, usable = specs[volume]
            confirmed = (supplier, volume) != ("S2", 130)
            box = f"BX{volume}"
            rows.append(
                {
                    "supplier_id": supplier,
                    "box_id": box,
                    "nominal_volume_l": str(volume),
                    "inner_l_mm": str(size),
                    "inner_w_mm": str(size),
                    "inner_h_mm": str(size),
                    "volume_threshold_factor": "0.80" if confirmed else "",
                    "effective_volume_l": usable if confirmed else "",
                }
            )
            expected[supplier, box] = Decimal(usable) if confirmed else None
    issues: list[engine.Issue] = []
    index = packing.build_box_geo_index(rows, issues)
    assert {key: spec["usable_volume_l"] for key, spec in index.items()} == expected
    assert not index["S2", "BX130"]["volume_check_ok"]
    assert [(i.row, i.code, i.severity) for i in issues] == [(11, "ALPHA_UNCONFIRMED", "WARN")]
