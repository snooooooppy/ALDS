"""保留迁移后的业务契约，避免依赖已经移除的原型源码。"""

from __future__ import annotations

from decimal import Decimal

from alds.domain import adjustments, capacity, costs, engine, packing, pricing, schema


def test_quote_columns_preserve_source_and_round_the_price() -> None:
    rows = adjustments.normalize_quote_rows(
        [
            {
                "供应商编码": "S1",
                "报价温区组编码": "G1",
                "体积档编码": "small",
                "始发城市": "苏州",
                "目的城市": "北京",
                "单价（元/箱）": "100.005",
                "ignored": "旧字段",
                "_file": "rates.csv",
                "_row": 5,
            }
        ]
    )
    assert "ignored" not in rows[0]
    issues: list[engine.Issue] = []
    rates = pricing.build_rate_index(rows, [], issues)
    assert not issues
    record = rates["S1", "G1", "small", "苏州", "北京"]
    assert record["price"] == Decimal("100.01")
    assert record["rate_id"] == "quote:rates.csv#5"


def test_quote_aliases_preserve_source_and_drop_retired_columns() -> None:
    common = {"_file": "rates.csv", "_row": 8, "unit_price": "100.005"}
    old = {"备注": "旧字段", "currency": "CNY", "时效（小时）": "24"}
    rows = adjustments.normalize_quote_rows(
        [
            {**common, **old, "供应商编码": "A", "supplier_id": "B"},
            {**common, **old, "supplier_id": "B", "供应商编码": "A"},
        ]
    )
    assert rows == [{**common, "supplier_id": "B"}, {**common, "supplier_id": "A"}]


def test_volume_report_flags_conflicts_without_changing_limits() -> None:
    unit = {"project_id": "P1", "unit_id": "O1", "v_max": Decimal("1.2")}
    limits = {"B1": 6, "B2": 5}
    boxes = {
        ("S1", box): {"volume_check_ok": True, "usable_volume_l": Decimal("6.4")} for box in limits
    }
    rows = capacity.capacity_volume_crosscheck(
        unit, limits, "S1", boxes, packing.VolumeRuleConfig()
    )
    assert [(r["manual_max_qty"], r["derived_max_qty"], r["cross_check_status"]) for r in rows] == [
        (6, 5, "conflict"),
        (5, 5, "consistent"),
    ]
    assert limits == {"B1": 6, "B2": 5}


def test_alpha_is_included_in_the_snapshot_without_mutating_box_data() -> None:
    source = [{"box_id": "B1", "inner_l_mm": "200", "inner_w_mm": "200", "inner_h_mm": "200"}]

    def snapshot(alpha: str) -> dict:
        rows = adjustments.inject_alpha(source, alpha)
        return packing.freeze_snapshot_v2(
            packing.VolumeRuleConfig(), {"box_geo": rows}, {}, [], {}, {}
        )

    first = snapshot("0.80")
    assert first["snapshot_sha256"] == snapshot("0.80")["snapshot_sha256"]
    assert first["snapshot_sha256"] != snapshot("0.70")["snapshot_sha256"]
    assert first["engine_version"] == "Packvium"
    assert first["volume_sim_mode"] == "enforce_3d"
    assert "volume_threshold_factor" not in source[0]


def test_order_schema_text_and_merge_column_indexes() -> None:
    assert schema.derive_text_columns(schema.ORDER_COLUMNS) == [3, 5, 7, 12, 19, 20, 21, 22, 34]
    assert schema.derive_merge_cols(35, 5) == [*range(1, 6), *range(13, 41)]


def test_filtered_suppliers_do_not_change_the_comparison_range() -> None:
    low = {"supplier_id": "S1", "complete": True, "total_amount": "90.00"}
    high = {"supplier_id": "S2", "complete": True, "total_amount": "100.00"}
    selected = {"order_id": "O1", "selected_supplier": "S2", "proposals": [high]}
    selected["quotes"] = [
        dict(supplier_id=p["supplier_id"], amount=p["total_amount"], in_pool=p is high, reason="")
        for p in [low, high]
    ]
    summary = costs.summarize_costs({"comparisons": [selected]})
    assert (summary.benchmark_mean, summary.current, summary.benchmark_saving) == (
        "95.00",
        "100.00",
        "-5.00",
    )
    assert summary.pool_difference is None
