"""检查发运单元、计价和预约单的历史口径。装箱结果作为报价输入。"""

from __future__ import annotations

from decimal import Decimal

import pytest

from alds.domain import capacity, comparison, costs, engine, packing, pricing


@pytest.mark.parametrize(
    ("manual", "selected", "current", "amounts"),
    [
        (None, "S2", "370.00", ["90.00", "280.00"]),
        ("S1", "S1", "400.00", ["100.00", "300.00"]),
    ],
)
def test_two_zones_are_priced_and_dispatched_as_one_order(
    manual: str | None, selected: str, current: str, amounts: list[str]
) -> None:
    cfg = packing.VolumeRuleConfig()
    issues: list[engine.Issue] = []
    product = {
        "sap_code": "A",
        "length_mm": "100",
        "width_mm": "100",
        "height_mm": "100",
        "dim_unit": "mm",
        "volume_l_per_unit": "1.0000",
    }
    products = capacity.build_product_volume_index([product], issues)
    order = {"order_id": "O1", "dest_city": "北京市", "project_id": "P1", "sap_code": "A"}
    units, excluded = capacity.build_ship_units_v2(
        [
            dict(order, line_no="1", zone_raw="2~8℃", qty="25"),
            dict(order, line_no="2", zone_raw="15~25℃", qty="3"),
        ],
        products,
        cfg,
        {"北京": "北京"},
        issues,
    )
    assert not excluded
    assert {u["unit_id"]: u["total_volume_l"] for u in units} == {
        "O1#Z_2_8": Decimal("25.0000"),
        "O1#Z_15_25": Decimal("3.0000"),
    }
    with pytest.raises(engine.CrossZoneMergeForbidden):
        engine.try_merge(*units)

    plans = {
        "O1#Z_2_8": {"boxes": [("B1", 1), ("B2", 1)], "n_boxes": 2, "load_rate": "0.96"},
        "O1#Z_15_25": {"boxes": [("B1", 1)], "n_boxes": 1, "load_rate": "0.50"},
    }
    quotes = [
        {
            "supplier_id": supplier,
            "price_zone_group_id": "G1",
            "volume_band_id": band,
            "origin_city": "苏州",
            "dest_city": "北京",
            "unit_price": price,
        }
        for supplier, small, large in [("S1", "100", "200"), ("S2", "90", "190")]
        for band, price in [("small", small), ("large", large)]
    ]
    rates = pricing.build_rate_index(quotes, [], issues)
    mapping = {
        (sid, "G1", box): band
        for sid in ("S1", "S2")
        for box, band in [("B1", "small"), ("B2", "large")]
    }
    result = comparison.compare_suppliers(
        units, plans, ["S1", "S2"], mapping, rates, cfg, issues, manual, order_id="O1"
    )
    assert not issues
    assert result["recommended_supplier"] == "S2"
    assert result["selected_supplier"] == selected
    result["quotes"] = [
        dict(supplier_id=p["supplier_id"], amount=p["total_amount"], in_pool=True, reason="")
        for p in result["proposals"]
    ]
    summary = costs.summarize_costs({"comparisons": [result]})
    assert (summary.benchmark_mean, summary.current) == ("385.00", current)
    assert summary.pool_alternative == ("370.00" if selected == "S1" else "400.00")
    dispatch = comparison.build_dispatch(result, cfg)
    assert {row["supplier_id"] for row in dispatch} == {selected}
    assert [(row["zone_id"], row["box_id"], row["n_boxes"]) for row in dispatch] == [
        ("Z_15_25", "B1", 1),
        ("Z_2_8", "B1,B2", 2),
    ]
    assert [row["amount"] for row in dispatch] == amounts


def test_excluded_first_zone_does_not_renumber_a_later_unit() -> None:
    order = dict(order_id="O1", dest_city="北京", project_id="P1", sap_code="A", qty="1")
    products = {
        "A": dict(
            v=Decimal("1"), drug_name="样品", unit="盒", volume_source="fixture", override_reason=""
        )
    }
    units, excluded = capacity.build_ship_units_v2(
        [
            dict(order, line_no="1", zone_raw="2~8℃"),
            dict(order, line_no="2", zone_raw="15~25℃"),
            dict(order, line_no="3", zone_raw="15~25℃", project_id="P2"),
            dict(order, line_no="4", zone_raw="2~8℃", order_id="O2"),
        ],
        products,
        packing.VolumeRuleConfig(),
        {"北京": "北京"},
        [],
    )
    assert [(row["order_id"], row["reason"]) for row in excluded] == [
        ("O1", "CAPACITY_KEY_AMBIGUOUS")
    ]
    assert [unit["unit_id"] for unit in units] == ["O1#Z_2_8", "O2"]
