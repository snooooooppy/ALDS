"""选箱：有效容积、容量解析、方案生成与排序。纯函数。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from alds.domain.models import (
    Anomaly,
    AnomalyLevel,
    BoxType,
    CapacitySource,
    Product,
    Segment,
)
from alds.domain.rules import RuleConfig

Q2 = Decimal("0.01")
_DIM_DIV = {"mm": Decimal("1000000"), "cm": Decimal("1000")}


@dataclass(frozen=True)
class Candidate:
    box: BoxType
    capacity_units: int
    source: CapacitySource
    usable_l: Decimal
    verified: bool


@dataclass(frozen=True)
class Plan:
    boxes: tuple[tuple[str, int], ...]
    n_boxes: int
    total_capacity: int
    load_rate: Decimal
    usable_total_l: Decimal
    verified: bool

    @property
    def box_ids(self) -> tuple[str, ...]:
        return tuple(box_id for box_id, _ in self.boxes)


@dataclass(frozen=True)
class PackingOutcome:
    plan: Plan | None
    anomalies: tuple[Anomaly, ...] = ()


def usable_volume(box: BoxType, alpha: Decimal) -> tuple[Decimal, bool]:
    """返回 (有效容积, 是否按箱内尺寸验证过)。"""
    dims = (box.inner_l_mm, box.inner_w_mm, box.inner_h_mm)
    if all(d is not None and d > 0 for d in dims):
        div = _DIM_DIV.get(box.dim_unit, Decimal("1000000"))
        raw = (dims[0] * dims[1] * dims[2]) / div * alpha  # type: ignore[operator]
        return raw.quantize(Q2, rounding=ROUND_HALF_UP), True
    return (box.nominal_volume_l * alpha).quantize(Q2, rounding=ROUND_HALF_UP), False


def resolve_capacity(
    *,
    segment: Segment,
    supplier_id: str,
    box: BoxType,
    products: Mapping[str, Product],
    matrix: Mapping[tuple[str, str, str], int],
    usable_l: Decimal,
) -> tuple[int, CapacitySource] | None:
    """矩阵优先；任一 SAP 缺矩阵则整单元走几何推导；取最严值。"""
    keys = [(supplier_id, box.box_id, line.sap_code) for line in segment.lines]
    matrix_values = [matrix.get(key) for key in keys]
    if all(value is not None and value > 0 for value in matrix_values):
        return min(matrix_values), CapacitySource.MATRIX  # type: ignore[arg-type]

    derived: list[int] = []
    for line in segment.lines:
        product = products.get(line.sap_code)
        if product is None or product.volume_l_per_unit <= 0:
            return None
        value = int((usable_l / product.volume_l_per_unit).to_integral_value(ROUND_FLOOR))
        if value <= 0:
            return None
        derived.append(value)
    if not derived:
        return None
    return min(derived), CapacitySource.GEOMETRY


def build_candidates(
    *,
    segment: Segment,
    supplier_id: str,
    boxes: Sequence[BoxType],
    allowed_box_ids: frozenset[str],
    products: Mapping[str, Product],
    matrix: Mapping[tuple[str, str, str], int],
    alpha: Decimal,
) -> tuple[list[Candidate], list[Anomaly]]:
    candidates: list[Candidate] = []
    anomalies: list[Anomaly] = []

    for box in sorted(boxes, key=lambda b: b.box_id):
        if box.supplier_id != supplier_id or box.box_id not in allowed_box_ids:
            continue
        usable, verified = usable_volume(box, alpha)
        if not verified:
            anomalies.append(
                Anomaly(
                    level=AnomalyLevel.WARN,
                    code="BOX_INNER_DIMS_MISSING",
                    message="缺箱内尺寸，已退化为标称容积×系数并标注",
                    order_id=segment.order_id,
                    supplier_id=supplier_id,
                    unit_id=segment.unit_id,
                )
            )
        if segment.max_unit_volume_l > usable:
            anomalies.append(
                Anomaly(
                    level=AnomalyLevel.WARN,
                    code="VOLUME_INFEASIBLE",
                    message="单件体积超过箱型有效容积",
                    order_id=segment.order_id,
                    supplier_id=supplier_id,
                    unit_id=segment.unit_id,
                    field="箱型规格 / 体积",
                    current_value=f"{box.box_id} 有效容积 {usable}L",
                    suggestion="核对箱内尺寸与 α",
                )
            )
            continue
        capacity = resolve_capacity(
            segment=segment,
            supplier_id=supplier_id,
            box=box,
            products=products,
            matrix=matrix,
            usable_l=usable,
        )
        if capacity is None:
            continue
        max_qty, source = capacity
        candidates.append(
            Candidate(
                box=box,
                capacity_units=max_qty,
                source=source,
                usable_l=usable,
                verified=verified,
            )
        )
    return candidates, anomalies


def _ceil_div(qty: int, capacity: int) -> int:
    return int((Decimal(qty) / Decimal(capacity)).to_integral_value(ROUND_CEILING))


def _plan_from(
    composition: Sequence[tuple[str, int]],
    by_id: Mapping[str, Candidate],
    *,
    segment: Segment,
    config: RuleConfig,
) -> Plan | None:
    boxes = tuple((box_id, n) for box_id, n in composition if n > 0)
    if not boxes:
        return None
    n_boxes = sum(n for _, n in boxes)
    if n_boxes > config.max_boxes_per_order:
        return None
    total_capacity = sum(by_id[box_id].capacity_units * n for box_id, n in boxes)
    if total_capacity <= 0:
        return None
    usable_total = sum(by_id[box_id].usable_l * n for box_id, n in boxes).quantize(Q2)
    verified = all(by_id[box_id].verified for box_id, _ in boxes)
    if verified and segment.total_volume_l > usable_total:
        return None
    load = (Decimal(segment.qty_total) / Decimal(total_capacity)).quantize(
        Q2, rounding=ROUND_HALF_UP
    )
    return Plan(
        boxes=boxes,
        n_boxes=n_boxes,
        total_capacity=total_capacity,
        load_rate=load,
        usable_total_l=usable_total,
        verified=verified,
    )


def generate_plans(
    segment: Segment, candidates: Sequence[Candidate], config: RuleConfig
) -> list[Plan]:
    by_id = {candidate.box.box_id: candidate for candidate in candidates}
    ordered = sorted(candidates, key=lambda c: (-c.capacity_units, c.box.box_id))
    qty = segment.qty_total
    plans: list[Plan] = []
    seen: set[tuple[tuple[str, int], ...]] = set()

    def add(composition: list[tuple[str, int]]) -> None:
        key = tuple(sorted((box_id, n) for box_id, n in composition if n > 0))
        if key in seen:
            return
        plan = _plan_from(composition, by_id, segment=segment, config=config)
        if plan is None:
            return
        seen.add(key)
        plans.append(plan)

    for candidate in ordered:
        add([(candidate.box.box_id, _ceil_div(qty, candidate.capacity_units))])

    if config.allow_combo:
        for big in ordered:
            k = qty // big.capacity_units
            if k < 1 or k >= config.max_boxes_per_order:
                continue
            rest = qty - k * big.capacity_units
            if rest <= 0:
                continue
            for small in ordered:
                if small.capacity_units >= big.capacity_units:
                    continue
                add(
                    [
                        (big.box.box_id, k),
                        (small.box.box_id, _ceil_div(rest, small.capacity_units)),
                    ]
                )
    return plans


def plan_sort_key(plan: Plan, threshold: Decimal) -> tuple:
    meets = 0 if plan.load_rate >= threshold else 1
    return (plan.n_boxes, meets, -plan.load_rate, plan.box_ids)


def choose_plan(
    *,
    segment: Segment,
    supplier_id: str,
    boxes: Sequence[BoxType],
    allowed_box_ids: frozenset[str],
    products: Mapping[str, Product],
    matrix: Mapping[tuple[str, str, str], int],
    alpha: Decimal,
    config: RuleConfig,
) -> PackingOutcome:
    candidates, anomalies = build_candidates(
        segment=segment,
        supplier_id=supplier_id,
        boxes=boxes,
        allowed_box_ids=allowed_box_ids,
        products=products,
        matrix=matrix,
        alpha=alpha,
    )
    plans = generate_plans(segment, candidates, config)
    if not plans:
        anomalies.append(
            Anomaly(
                level=AnomalyLevel.FATAL,
                code="VOLUME_INFEASIBLE",
                message="没有体积可行的箱型方案",
                order_id=segment.order_id,
                supplier_id=supplier_id,
                unit_id=segment.unit_id,
                field="箱型规格 / 体积",
                current_value=f"单件最大体积 {segment.max_unit_volume_l}L",
                suggestion="核对箱内尺寸、α 与箱型白名单",
            )
        )
        return PackingOutcome(plan=None, anomalies=tuple(anomalies))
    best = min(plans, key=lambda plan: plan_sort_key(plan, config.load_threshold_t))
    return PackingOutcome(plan=best, anomalies=tuple(anomalies))


__all__ = [
    "Candidate",
    "PackingOutcome",
    "Plan",
    "build_candidates",
    "choose_plan",
    "generate_plans",
    "plan_sort_key",
    "resolve_capacity",
    "usable_volume",
]
