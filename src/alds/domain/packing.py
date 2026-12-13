"""选箱：有效容积、规则网格、已验证混装、方案生成与排序。纯函数。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal
from itertools import combinations, permutations

from alds.domain.models import (
    Anomaly,
    AnomalyLevel,
    BoxAllocation,
    BoxType,
    CapacitySource,
    PackingScheme,
    Product,
    Segment,
)
from alds.domain.rules import RuleConfig

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")
_DIM_DIV = {"mm": Decimal("1000000"), "cm": Decimal("1000")}
_TO_MM = {"mm": Decimal("1"), "cm": Decimal("10")}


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
    allocations: tuple[BoxAllocation, ...] = ()

    @property
    def box_ids(self) -> tuple[str, ...]:
        return tuple(box_id for box_id, _ in self.boxes)


@dataclass(frozen=True)
class PackingOutcome:
    plan: Plan | None
    anomalies: tuple[Anomaly, ...] = ()


def usable_volume(box: BoxType, alpha: Decimal) -> tuple[Decimal, bool]:
    dims = (box.inner_l_mm, box.inner_w_mm, box.inner_h_mm)
    if all(d is not None and d > 0 for d in dims):
        div = _DIM_DIV.get(box.dim_unit, Decimal("1000000"))
        raw = (dims[0] * dims[1] * dims[2]) / div * alpha  # type: ignore[operator]
        return raw.quantize(Q2, rounding=ROUND_HALF_UP), True
    return (box.nominal_volume_l * alpha).quantize(Q2, rounding=ROUND_HALF_UP), False


def _product_dims_mm(product: Product) -> tuple[Decimal, Decimal, Decimal] | None:
    dims = (product.length_mm, product.width_mm, product.height_mm)
    if not all(dim is not None and dim > 0 for dim in dims):
        return None
    factor = _TO_MM.get(product.dim_unit, Decimal("1"))
    return (dims[0] * factor, dims[1] * factor, dims[2] * factor)  # type: ignore[operator]


def _box_dims_mm(box: BoxType) -> tuple[Decimal, Decimal, Decimal] | None:
    dims = (box.inner_l_mm, box.inner_w_mm, box.inner_h_mm)
    if not all(dim is not None and dim > 0 for dim in dims):
        return None
    factor = _TO_MM.get(box.dim_unit, Decimal("1"))
    return (dims[0] * factor, dims[1] * factor, dims[2] * factor)  # type: ignore[operator]


def grid_capacity(product: Product, box: BoxType) -> int | None:
    """同向规则网格：按外尺寸在箱内单向排列的最大件数，六种朝向取最大。"""
    p = _product_dims_mm(product)
    b = _box_dims_mm(box)
    if p is None or b is None:
        return None
    best = 0
    for order in permutations(p):
        counts = []
        for axis in range(3):
            if order[axis] <= 0:
                counts.append(0)
            else:
                counts.append(int((b[axis] / order[axis]).to_integral_value(ROUND_FLOOR)))
        if all(count > 0 for count in counts):
            best = max(best, counts[0] * counts[1] * counts[2])
    return best


def _scheme_capacity(
    schemes: Sequence[PackingScheme],
    supplier_id: str,
    zone_id: str,
    sap_code: str,
    box_id: str,
) -> int | None:
    values = [
        scheme.contents[0][1]
        for scheme in schemes
        if scheme.supplier_id == supplier_id
        and scheme.zone_id == zone_id
        and scheme.box_id == box_id
        and len(scheme.contents) == 1
        and scheme.contents[0][0] == sap_code
    ]
    return max(values) if values else None


def resolve_capacity(
    *,
    supplier_id: str,
    zone_id: str,
    box: BoxType,
    product: Product,
    matrix: Mapping[tuple[str, str, str], int],
    schemes: Sequence[PackingScheme],
    usable_l: Decimal,
) -> tuple[int, CapacitySource] | None:
    if product.volume_l_per_unit <= 0:
        return None
    bounds: list[tuple[int, CapacitySource]] = []
    volume_cap = int(
        (usable_l / product.volume_l_per_unit).to_integral_value(ROUND_FLOOR)
    )
    if volume_cap <= 0:
        return None
    bounds.append((volume_cap, CapacitySource.GEOMETRY))

    grid = grid_capacity(product, box)
    if grid is not None:
        if grid <= 0:
            return None
        bounds.append((grid, CapacitySource.GEOMETRY))

    matrix_cap = matrix.get((supplier_id, box.box_id, product.sap_code))
    if matrix_cap is not None and matrix_cap > 0:
        bounds.append((matrix_cap, CapacitySource.MATRIX))

    scheme_cap = _scheme_capacity(
        schemes, supplier_id, zone_id, product.sap_code, box.box_id
    )
    if scheme_cap is not None:
        if scheme_cap <= 0:
            return None
        bounds.append((scheme_cap, CapacitySource.GEOMETRY))

    capacity = min(value for value, _ in bounds)
    source = (
        CapacitySource.MATRIX
        if any(value == capacity and kind is CapacitySource.MATRIX for value, kind in bounds)
        else CapacitySource.GEOMETRY
    )
    return capacity, source


def build_candidates(
    *,
    segment: Segment,
    supplier_id: str,
    boxes: Sequence[BoxType],
    allowed_box_ids: frozenset[str],
    products: Mapping[str, Product],
    matrix: Mapping[tuple[str, str, str], int],
    alpha: Decimal,
    schemes: Sequence[PackingScheme] = (),
) -> tuple[list[Candidate], list[Anomaly]]:
    candidates: list[Candidate] = []
    anomalies: list[Anomaly] = []
    if len(segment.lines) != 1:
        return candidates, anomalies
    product = products.get(segment.lines[0].sap_code)
    if product is None:
        return candidates, anomalies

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
            supplier_id=supplier_id,
            zone_id=segment.zone_id,
            box=box,
            product=product,
            matrix=matrix,
            schemes=schemes,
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


def _single_allocations(
    segment: Segment, boxes: Sequence[tuple[str, int]], by_id: Mapping[str, Candidate]
) -> tuple[BoxAllocation, ...] | None:
    sap = segment.lines[0].sap_code
    remaining = segment.qty_total
    allocations: list[BoxAllocation] = []
    for box_id, count in boxes:
        capacity = by_id[box_id].capacity_units
        for _ in range(count):
            take = min(capacity, remaining)
            if take <= 0:
                break
            allocations.append(BoxAllocation(box_id=box_id, contents=((sap, take),)))
            remaining -= take
    return tuple(allocations) if remaining == 0 else None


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
    allocations = _single_allocations(segment, boxes, by_id)
    if allocations is None:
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
        allocations=allocations,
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


def _scheme_fits(
    contents: Mapping[str, int],
    box: BoxType,
    products: Mapping[str, Product],
    usable_l: Decimal,
) -> bool:
    total = Decimal("0")
    for sap, qty in contents.items():
        product = products.get(sap)
        if product is None:
            return False
        if grid_capacity(product, box) == 0:
            return False
        total += product.volume_l_per_unit * qty
    return total <= usable_l


def _allocate_scheme(
    contents: Mapping[str, int],
    count: int,
    remaining: dict[str, int],
    box_id: str,
) -> tuple[list[BoxAllocation], dict[str, int]]:
    allocations: list[BoxAllocation] = []
    for _ in range(count):
        if not any(value > 0 for value in remaining.values()):
            break
        box_contents = []
        for sap, limit in contents.items():
            take = min(limit, remaining.get(sap, 0))
            if take > 0:
                box_contents.append((sap, take))
                remaining[sap] -= take
        if box_contents:
            allocations.append(BoxAllocation(box_id=box_id, contents=tuple(box_contents)))
    return allocations, remaining


def _mixed_plan(
    segment: Segment,
    composition: Mapping[str, int],
    allocations: Sequence[BoxAllocation],
    usable_total: Decimal,
) -> Plan:
    boxes = tuple(sorted(composition.items()))
    n_boxes = sum(composition.values())
    load = (
        (segment.total_volume_l / usable_total).quantize(Q4, rounding=ROUND_HALF_UP)
        if usable_total > 0
        else Decimal("0")
    )
    return Plan(
        boxes=boxes,
        n_boxes=n_boxes,
        total_capacity=sum(
            qty for allocation in allocations for _, qty in allocation.contents
        ),
        load_rate=load,
        usable_total_l=usable_total,
        verified=True,
        allocations=tuple(allocations),
    )


def enumerate_mixed_plans(
    *,
    segment: Segment,
    supplier_id: str,
    boxes: Sequence[BoxType],
    allowed_box_ids: frozenset[str],
    products: Mapping[str, Product],
    schemes: Sequence[PackingScheme],
    alpha: Decimal,
    config: RuleConfig,
) -> tuple[list[Plan], list[Anomaly]]:
    sap_qty: dict[str, int] = {}
    for line in segment.lines:
        sap_qty[line.sap_code] = sap_qty.get(line.sap_code, 0) + line.qty
    box_by_id = {
        box.box_id: box
        for box in boxes
        if box.supplier_id == supplier_id and box.box_id in allowed_box_ids
    }
    usable_by_box: dict[str, Decimal] = {}
    for box_id, box in box_by_id.items():
        usable_by_box[box_id] = usable_volume(box, alpha)[0]

    applicable = [
        scheme
        for scheme in schemes
        if scheme.supplier_id == supplier_id
        and scheme.zone_id == segment.zone_id
        and scheme.box_id in box_by_id
        and set(sap for sap, _ in scheme.contents) == set(sap_qty)
        and dict(scheme.contents) != {}
        and _scheme_fits(
            dict(scheme.contents),
            box_by_id[scheme.box_id],
            products,
            usable_by_box[scheme.box_id],
        )
    ]

    plans: list[Plan] = []
    limit = config.max_boxes_per_order

    for scheme in applicable:
        contents = dict(scheme.contents)
        count = max(_ceil_div(qty, contents[sap]) for sap, qty in sap_qty.items())
        if count < 1 or count > limit:
            continue
        allocations, remaining = _allocate_scheme(
            contents, count, dict(sap_qty), scheme.box_id
        )
        if any(value > 0 for value in remaining.values()):
            continue
        plans.append(
            _mixed_plan(
                segment,
                {scheme.box_id: len(allocations)},
                allocations,
                usable_by_box[scheme.box_id] * len(allocations),
            )
        )

    for first, second in combinations(applicable, 2):
        if first.box_id == second.box_id:
            continue
        first_contents = dict(first.contents)
        second_contents = dict(second.contents)
        for count_first in range(1, limit):
            for count_second in range(1, limit - count_first + 1):
                capacity = {
                    sap: count_first * first_contents[sap]
                    + count_second * second_contents[sap]
                    for sap in sap_qty
                }
                if any(capacity[sap] < qty for sap, qty in sap_qty.items()):
                    continue
                allocations, remaining = _allocate_scheme(
                    first_contents, count_first, dict(sap_qty), first.box_id
                )
                if any(value > 0 for value in remaining.values()):
                    allocations2, remaining = _allocate_scheme(
                        second_contents, count_second, remaining, second.box_id
                    )
                    allocations.extend(allocations2)
                if any(value > 0 for value in remaining.values()):
                    continue
                usable_total = (
                    usable_by_box[first.box_id] * count_first
                    + usable_by_box[second.box_id] * count_second
                )
                composition = {first.box_id: count_first, second.box_id: count_second}
                plans.append(_mixed_plan(segment, composition, allocations, usable_total))

    if not plans:
        return [], [
            Anomaly(
                level=AnomalyLevel.WARN,
                code="PACKING_UNVERIFIED",
                message="混装缺少已验证适配组合，或体积/尺寸不满足",
                order_id=segment.order_id,
                supplier_id=supplier_id,
                unit_id=segment.unit_id,
                field="装箱适配数据",
                current_value="、".join(sorted(sap_qty)),
                suggestion="补充供应商确认的装箱适配方案后重新模拟",
            )
        ]
    plans.sort(key=lambda plan: (plan.n_boxes, -plan.load_rate, plan.box_ids))
    return plans, []


def choose_mixed_plan(
    *,
    segment: Segment,
    supplier_id: str,
    boxes: Sequence[BoxType],
    allowed_box_ids: frozenset[str],
    products: Mapping[str, Product],
    schemes: Sequence[PackingScheme],
    alpha: Decimal,
    config: RuleConfig,
) -> PackingOutcome:
    plans, anomalies = enumerate_mixed_plans(
        segment=segment,
        supplier_id=supplier_id,
        boxes=boxes,
        allowed_box_ids=allowed_box_ids,
        products=products,
        schemes=schemes,
        alpha=alpha,
        config=config,
    )
    if not plans:
        return PackingOutcome(plan=None, anomalies=tuple(anomalies))
    return PackingOutcome(plan=plans[0], anomalies=())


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
    schemes: Sequence[PackingScheme] = (),
) -> PackingOutcome:
    if len(segment.lines) > 1:
        return choose_mixed_plan(
            segment=segment,
            supplier_id=supplier_id,
            boxes=boxes,
            allowed_box_ids=allowed_box_ids,
            products=products,
            schemes=schemes,
            alpha=alpha,
            config=config,
        )

    candidates, anomalies = build_candidates(
        segment=segment,
        supplier_id=supplier_id,
        boxes=boxes,
        allowed_box_ids=allowed_box_ids,
        products=products,
        matrix=matrix,
        alpha=alpha,
        schemes=schemes,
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
    "choose_mixed_plan",
    "enumerate_mixed_plans",
    "choose_plan",
    "generate_plans",
    "grid_capacity",
    "plan_sort_key",
    "resolve_capacity",
    "usable_volume",
]
