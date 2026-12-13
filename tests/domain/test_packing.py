from decimal import Decimal

from alds.domain.models import (
    AnomalyLevel,
    BoxType,
    CapacitySource,
    OrderLine,
    PackingScheme,
    Product,
    Segment,
)
from alds.domain.packing import build_candidates, choose_plan, generate_plans, usable_volume
from alds.domain.rules import RuleConfig

ALPHA = Decimal("0.80")


def _box(box_id: str, capacity_hint: Decimal = Decimal("100")) -> BoxType:
    return BoxType(
        supplier_id="S1",
        box_id=box_id,
        box_name=box_id,
        nominal_volume_l=capacity_hint,
        inner_l_mm=None,
        inner_w_mm=None,
        inner_h_mm=None,
    )


def _segment(qty: int, lines: tuple[OrderLine, ...] | None = None) -> Segment:
    lines = lines or (
        OrderLine(
            order_id="O1",
            line_no=1,
            sap_code="SAP1",
            drug_name="药",
            qty=qty,
            zone_raw="2-8℃",
            dest_city="北京",
            project_id="P1",
        ),
    )
    return Segment(
        unit_id="O1",
        order_id="O1",
        zone_id="Z_2_8",
        zone_label="2-8℃",
        lines=lines,
        qty_total=sum(line.qty for line in lines),
        total_volume_l=Decimal("5"),
        max_unit_volume_l=Decimal("1"),
        project_id="P1",
    )


def test_usable_volume_from_inner_dims() -> None:
    box = BoxType(
        supplier_id="S1",
        box_id="B1",
        box_name="B1",
        nominal_volume_l=Decimal("100"),
        inner_l_mm=Decimal("500"),
        inner_w_mm=Decimal("400"),
        inner_h_mm=Decimal("500"),
        dim_unit="mm",
    )
    usable, verified = usable_volume(box, ALPHA)
    assert verified
    assert usable == Decimal("80.00")


def test_usable_volume_falls_back_to_nominal() -> None:
    usable, verified = usable_volume(_box("B1", Decimal("100")), ALPHA)
    assert not verified
    assert usable == Decimal("80.00")


def test_matrix_capacity_is_an_upper_bound() -> None:
    segment = _segment(10)
    products = {"SAP1": Product("SAP1", "药1", Decimal("10"), "盒")}
    matrix = {("S1", "B1", "SAP1"): 6}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix=matrix,
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.n_boxes == 2
    assert outcome.plan.boxes == (("B1", 2),)


def test_geometry_fallback_uses_floor_and_minimum() -> None:
    segment = _segment(9)
    products = {"SAP1": Product("SAP1", "药1", Decimal("10"), "盒")}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={},
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("B1", 2),)


def test_ranking_prefers_fewest_boxes_then_load() -> None:
    segment = _segment(20)
    products = {"SAP1": Product("SAP1", "药1", Decimal("1"), "盒")}
    matrix = {("S1", "A", "SAP1"): 10, ("S1", "B", "SAP1"): 20}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("A"), _box("B")],
        allowed_box_ids=frozenset({"A", "B"}),
        products=products,
        matrix=matrix,
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("B", 1),)


def test_combo_preferred_when_same_box_count() -> None:
    segment = _segment(11)
    products = {"SAP1": Product("SAP1", "药1", Decimal("1"), "盒")}
    matrix = {("S1", "A", "SAP1"): 10, ("S1", "B", "SAP1"): 4}
    plans = generate_plans(
        segment,
        build_candidates(
            segment=segment,
            supplier_id="S1",
            boxes=[_box("A"), _box("B")],
            allowed_box_ids=frozenset({"A", "B"}),
            products=products,
            matrix=matrix,
            alpha=ALPHA,
        )[0],
        RuleConfig(),
    )
    compositions = {plan.boxes for plan in plans}
    assert (("A", 1), ("B", 1)) in compositions

    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("A"), _box("B")],
        allowed_box_ids=frozenset({"A", "B"}),
        products=products,
        matrix=matrix,
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("A", 1), ("B", 1))


def test_no_plan_when_exceeding_max_boxes() -> None:
    segment = _segment(60)
    products = {"SAP1": Product("SAP1", "药1", Decimal("1"), "盒")}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("A")],
        allowed_box_ids=frozenset({"A"}),
        products=products,
        matrix={("S1", "A", "SAP1"): 10},
        alpha=ALPHA,
        config=RuleConfig(max_boxes_per_order=5),
    )
    assert outcome.plan is None
    assert any(
        a.code == "VOLUME_INFEASIBLE" and a.level is AnomalyLevel.FATAL
        for a in outcome.anomalies
    )


def test_volume_prefilter_drops_box() -> None:
    segment = _segment(1)
    segment = Segment(
        unit_id=segment.unit_id,
        order_id=segment.order_id,
        zone_id=segment.zone_id,
        zone_label=segment.zone_label,
        lines=segment.lines,
        qty_total=segment.qty_total,
        total_volume_l=segment.total_volume_l,
        max_unit_volume_l=Decimal("999"),
        project_id=segment.project_id,
    )
    products = {"SAP1": Product("SAP1", "药1", Decimal("1"), "盒")}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("A")],
        allowed_box_ids=frozenset({"A"}),
        products=products,
        matrix={("S1", "A", "SAP1"): 10},
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is None


def test_capacity_source_is_reported() -> None:
    segment = _segment(9)
    products = {"SAP1": Product("SAP1", "药1", Decimal("10"), "盒")}
    candidates, _ = build_candidates(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={},
        alpha=ALPHA,
    )
    assert candidates[0].source is CapacitySource.GEOMETRY


def test_grid_capacity_limits_single_sku() -> None:
    segment = _segment(3)
    products = {"SAP1": Product("SAP1", "药1", Decimal("1"), "盒", "5支/盒",
                               Decimal("100"), Decimal("100"), Decimal("100"), "mm")}
    box = BoxType(
        "S1", "B1", "B1", Decimal("10"),
        Decimal("250"), Decimal("150"), Decimal("100"), "mm",
    )
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[box],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={},
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("B1", 2),)
    assert len(outcome.plan.allocations) == 2
    allocated = sum(
        qty for allocation in outcome.plan.allocations for _, qty in allocation.contents
    )
    assert allocated == 3


def test_mixed_requires_verified_scheme() -> None:
    segment = _segment(
        4,
        (
            OrderLine("O1", 1, "SAP1", "药1", 2, "2-8℃", "北京", "P1"),
            OrderLine("O1", 2, "SAP2", "药2", 2, "2-8℃", "北京", "P1"),
        ),
    )
    products = {
        "SAP1": Product("SAP1", "药1", Decimal("1"), "盒"),
        "SAP2": Product("SAP2", "药2", Decimal("1"), "盒"),
    }
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={("S1", "B1", "SAP1"): 10, ("S1", "B1", "SAP2"): 10},
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is None
    assert any(anomaly.code == "PACKING_UNVERIFIED" for anomaly in outcome.anomalies)


def test_mixed_plan_uses_verified_scheme() -> None:
    segment = _segment(
        4,
        (
            OrderLine("O1", 1, "SAP1", "药1", 2, "2-8℃", "北京", "P1"),
            OrderLine("O1", 2, "SAP2", "药2", 2, "2-8℃", "北京", "P1"),
        ),
    )
    products = {
        "SAP1": Product("SAP1", "药1", Decimal("1"), "盒"),
        "SAP2": Product("SAP2", "药2", Decimal("1"), "盒"),
    }
    scheme = PackingScheme(
        "S1", "Z_2_8", "B1", "SC1",
        (("SAP1", 1), ("SAP2", 1)), "供应商书面确认",
    )
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={},
        alpha=ALPHA,
        config=RuleConfig(),
        schemes=[scheme],
    )
    assert outcome.plan is not None
    assert outcome.plan.n_boxes == 2
    assert outcome.plan.boxes == (("B1", 2),)
    assert len(outcome.plan.allocations) == 2
    assert all(
        dict(allocation.contents) == {"SAP1": 1, "SAP2": 1}
        for allocation in outcome.plan.allocations
    )


def test_single_sku_scheme_capacity_is_strictest() -> None:
    segment = _segment(10)
    products = {"SAP1": Product("SAP1", "药1", Decimal("10"), "盒")}
    scheme = PackingScheme(
        "S1", "Z_2_8", "B1", "SC1", (("SAP1", 4),), "供应商书面确认"
    )
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("100"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={("S1", "B1", "SAP1"): 10},
        alpha=ALPHA,
        config=RuleConfig(),
        schemes=[scheme],
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("B1", 3),)
    allocated = sum(
        qty for allocation in outcome.plan.allocations for _, qty in allocation.contents
    )
    assert allocated == 10


def test_volume_capacity_requires_three_boxes() -> None:
    segment = _segment(3)
    products = {"SAP1": Product("SAP1", "药1", Decimal("6"), "盒")}
    outcome = choose_plan(
        segment=segment,
        supplier_id="S1",
        boxes=[_box("B1", Decimal("12.5"))],
        allowed_box_ids=frozenset({"B1"}),
        products=products,
        matrix={},
        alpha=ALPHA,
        config=RuleConfig(),
    )
    assert outcome.plan is not None
    assert outcome.plan.boxes == (("B1", 3),)
