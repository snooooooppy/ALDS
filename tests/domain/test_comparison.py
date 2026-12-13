from decimal import Decimal

from alds.domain.comparison import (
    SupplierCatalog,
    compare_order,
    dispatch_rows,
    summarize_costs,
)
from alds.domain.models import (
    AnomalyLevel,
    BoxType,
    Order,
    OrderLine,
    Product,
    Rate,
    Zone,
)
from alds.domain.normalize import ZoneRegistry
from alds.domain.pricing import build_rate_index
from alds.domain.rules import RuleConfig
from alds.domain.segmentation import build_order_segments

ALPHA = Decimal("0.80")
REGION = {"北京": "北京", "上海": "上海", "苏州": "苏州"}
ZONES = ZoneRegistry.build(
    [
        (Zone("Z_2_8", "G1", "2-8℃"), []),
        (Zone("Z_15_25", "G1", "15-25℃"), []),
    ]
)
PRODUCTS = {"SAP1": Product("SAP1", "药", Decimal("1"), "盒")}
BOXES = [
    BoxType("S1", "A", "A", Decimal("100"), None, None, None),
    BoxType("S1", "B", "B", Decimal("100"), None, None, None),
    BoxType("S2", "C", "C", Decimal("100"), None, None, None),
]
MATRIX = {
    ("S1", "A", "SAP1"): 10,
    ("S1", "B", "SAP1"): 4,
    ("S2", "C", "SAP1"): 5,
}
VOLUME_MAP = {
    ("S1", "G1", "A"): "V1",
    ("S1", "G1", "B"): "V1",
    ("S2", "G1", "C"): "V1",
}
RATES = [
    Rate("S1", "G1", "V1", "苏州", "北京", Decimal("10.00")),
    Rate("S2", "G1", "V1", "苏州", "北京", Decimal("8.00")),
]
ALLOWED = {"Z_2_8": frozenset({"A", "B", "C"}), "Z_15_25": frozenset({"A", "B", "C"})}


def _catalog(rates=RATES) -> SupplierCatalog:
    return SupplierCatalog(
        boxes_by_supplier={"S1": BOXES[:2], "S2": BOXES[2:]},
        allowed_by_zone=ALLOWED,
        products=PRODUCTS,
        capacity_matrix=MATRIX,
        volume_map=VOLUME_MAP,
        rate_index=build_rate_index(rates),
    )


def _order(*zones: str, qty: int = 10) -> Order:
    lines = tuple(
        OrderLine(
            order_id="O1",
            line_no=index,
            sap_code="SAP1",
            drug_name="药",
            qty=qty,
            zone_raw=zone,
            dest_city="北京",
            project_id="P1",
        )
        for index, zone in enumerate(zones, start=1)
    )
    return Order(order_id="O1", lines=lines)


def _segments(order: Order):
    return build_order_segments(
        order,
        zone_registry=ZONES,
        region_dict=REGION,
        products=PRODUCTS,
        origin_city="苏州",
    )


def test_segmentation_single_zone() -> None:
    result = _segments(_order("2-8℃"))
    assert not result.blocked
    assert len(result.segments) == 1
    segment = result.segments[0]
    assert segment.unit_id == "O1"
    assert segment.qty_total == 10
    assert segment.dest_city == "北京"


def test_segmentation_multi_zone_splits_units() -> None:
    result = _segments(_order("2-8℃", "15-25℃", qty=5))
    assert not result.blocked
    assert [s.unit_id for s in result.segments] == ["O1#Z_15_25", "O1#Z_2_8"]
    assert all(s.qty_total == 5 for s in result.segments)


def test_segmentation_rejects_multi_zone_line() -> None:
    result = _segments(_order("2-8℃|15-25℃"))
    assert result.blocked
    assert any(
        a.code == "MULTI_ZONE_IN_LINE" and a.level is AnomalyLevel.FATAL
        for a in result.anomalies
    )


def test_comparison_recommends_lowest_complete_supplier() -> None:
    segments = _segments(_order("2-8℃")).segments
    outcome = compare_order(
        order_id="O1",
        segments=segments,
        supplier_ids=["S1", "S2"],
        catalog=_catalog(),
        alpha=ALPHA,
        config=RuleConfig(),
    )
    comparison = outcome.comparison
    assert comparison.recommended_supplier_id == "S1"
    assert comparison.selected_supplier_id == "S1"
    assert comparison.selected_complete

    by_supplier = {p.supplier_id: p for p in comparison.proposals}
    assert by_supplier["S1"].total_cents == 1000
    assert by_supplier["S2"].total_cents == 1600
    assert by_supplier["S1"].is_selected and by_supplier["S1"].is_recommended


def test_missing_rate_makes_proposal_incomplete() -> None:
    segments = _segments(_order("2-8℃")).segments
    catalog = _catalog(rates=[Rate("S2", "G1", "V1", "苏州", "北京", Decimal("8.00"))])
    outcome = compare_order(
        order_id="O1",
        segments=segments,
        supplier_ids=["S1", "S2"],
        catalog=catalog,
        alpha=ALPHA,
        config=RuleConfig(),
    )
    by_supplier = {p.supplier_id: p for p in outcome.comparison.proposals}
    assert not by_supplier["S1"].complete
    assert by_supplier["S1"].total_cents is None
    assert by_supplier["S2"].complete
    assert outcome.comparison.recommended_supplier_id == "S2"


def test_dispatch_rows_follow_selected_supplier() -> None:
    segments = _segments(_order("2-8℃")).segments
    comparison = compare_order(
        order_id="O1",
        segments=segments,
        supplier_ids=["S1", "S2"],
        catalog=_catalog(),
        alpha=ALPHA,
        config=RuleConfig(),
    ).comparison
    rows = dispatch_rows(comparison)
    assert len(rows) == 1
    row = rows[0]
    assert row.supplier_id == "S1"
    assert row.box_id == "A"
    assert row.n_boxes == 1
    assert row.amount_cents == 1000
    assert row.band_id == "V1"


def test_cost_summary_best_current_worst() -> None:
    segments = _segments(_order("2-8℃")).segments
    comparison = compare_order(
        order_id="O1",
        segments=segments,
        supplier_ids=["S1", "S2"],
        catalog=_catalog(),
        alpha=ALPHA,
        config=RuleConfig(),
    ).comparison
    summary = summarize_costs({"O1": comparison}, ["O1"])
    assert summary.best_cents == 1000
    assert summary.current_cents == 1000
    assert summary.worst_cents == 1600
    assert summary.gap_cents == 0
    assert summary.covered == 1
    assert summary.total == 1
    assert summary.comparable


def test_cost_summary_counts_blocked_and_no_plan() -> None:
    segments = _segments(_order("2-8℃")).segments
    comparison = compare_order(
        order_id="O1",
        segments=segments,
        supplier_ids=["S1", "S2"],
        catalog=_catalog(rates=[]),
        alpha=ALPHA,
        config=RuleConfig(),
    ).comparison
    summary = summarize_costs({"O1": comparison}, ["O1", "O2"])
    assert summary.no_plan == 1
    assert summary.blocked == 1
    assert summary.covered == 0
    assert summary.total == 2
    assert not summary.comparable


def test_dual_objectives_pending() -> None:
    segment = _segments(_order("2-8℃", qty=3)).segments[0]
    products = {"SAP1": Product("SAP1", "药", Decimal("1"), "盒")}
    boxes = [
        BoxType("S1", "BIG", "大箱", Decimal("100"), None, None, None),
        BoxType("S1", "SMALL", "小箱", Decimal("100"), None, None, None),
    ]
    catalog = SupplierCatalog(
        boxes_by_supplier={"S1": boxes},
        allowed_by_zone={"Z_2_8": frozenset({"BIG", "SMALL"})},
        products=products,
        capacity_matrix={("S1", "BIG", "SAP1"): 3, ("S1", "SMALL", "SAP1"): 1},
        volume_map={("S1", "G1", "BIG"): "V2", ("S1", "G1", "SMALL"): "V1"},
        rate_index=build_rate_index(
            [
                Rate("S1", "G1", "V1", "苏州", "北京", Decimal("15.00")),
                Rate("S1", "G1", "V2", "苏州", "北京", Decimal("100.00")),
            ]
        ),
    )
    outcome = compare_order(
        order_id="O1",
        segments=[segment],
        supplier_ids=["S1"],
        catalog=catalog,
        alpha=ALPHA,
        config=RuleConfig(),
    )
    comparison = outcome.comparison
    assert comparison.selection_pending
    assert comparison.selected_proposal_id is None
    by_objective = {proposal.objective: proposal for proposal in comparison.proposals}
    assert by_objective["fewest"].box_count == 1
    assert by_objective["fewest"].total_cents == 10000
    assert by_objective["cheapest"].box_count == 3
    assert by_objective["cheapest"].total_cents == 4500
    assert comparison.fewest_proposal_id != comparison.cheapest_proposal_id

    summary = summarize_costs({"O1": comparison}, ["O1"])
    assert summary.pending_selection == 1
    assert summary.covered == 0
    assert summary.best_cents == 4500
    assert summary.worst_cents == 10000
    assert summary.gap_cents is None
    assert summary.comparable is False
