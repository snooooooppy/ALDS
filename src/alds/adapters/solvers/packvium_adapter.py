"""One Packvium request per shipment segment or fixed-carton preview."""

from collections import Counter
from decimal import Decimal
from importlib.metadata import version
from math import prod

from packvium import (
    Container,
    Dimensions,
    EffortBudget,
    InvalidRequestError,
    Item,
    Length,
    Packer,
    PackingConfig,
    PackingResult,
    PackingStatus,
    Rotation,
    SolverProfile,
    Weight,
)

from alds.adapters.solvers import packvium_loading
from alds.domain.packing3d.geometry import Row, Size, box_requires_weight, within_offset

ENGINE = f"Packvium {version('packvium')}"
_COMPACT_THRESHOLD = 1000
_ACCEPTS_UNWEIGHED = frozenset({"accepts_unweighed"})
_TICKS = Length.TICKS_PER_MM // 100  # ALDS coordinates are hundredths of a millimetre.
_TO_PACKVIUM = str.maketrans("XYZ", "LWH")
_TO_ALDS = str.maketrans("LWH", "XYZ")
Packed = list[tuple[str, list[Row]]]


def _dimensions(size: Size) -> Dimensions:
    x, y, z = size
    return Dimensions.of(x * _TICKS, y * _TICKS, z * _TICKS, unit="ticks")


def _item(index: int, spec: Row, load_limited_saps: frozenset[str]) -> Item:
    above = spec.get("max_above_g")
    layers = spec.get("max_layers")
    sap = spec["sap_code"]
    weight = spec.get("weight_g")
    rotations = tuple(Rotation(r.translate(_TO_PACKVIUM)) for r in spec["rotations"])
    return Item.create(
        id=str(index),  # Separate order lines even when their SAP codes match.
        dimensions=_dimensions(spec["size"]),
        quantity=spec["qty"],
        tags=frozenset({sap}),
        # Unknown weights may only share a carton with unconstrained products.
        incompatible_tags=frozenset() if weight else load_limited_saps,
        eligible_container_tags=frozenset() if weight else _ACCEPTS_UNWEIGHED,
        allowed_rotations=rotations,
        keep_upright=all(r.is_upright for r in rotations),
        ground_contact_rule="single",
        stacking_group=sap,
        accepts_stacking_groups=frozenset({sap}),
        weight=Weight.of(weight or 0, "g"),
        max_top_load=Weight.of(above, "g") if above is not None else None,
        # A column contains only aligned copies of this product, even in mixed cartons.
        max_stacked_items=layers - 1 if layers and layers > 1 else None,
        must_be_on_floor=layers == 1,
    )


def _container(box: Row, alpha: Decimal, unit_volume: int | None) -> Container:
    payload = box["rule"].get("max_payload_g")
    # Packvium's compact grid accepts max_items instead of a void-fill ratio.
    # This conversion is exact when every unit in the shipment has the same volume.
    cap = int(prod(box["size"]) * alpha // unit_volume) if unit_volume else None
    return Container.create(
        id=box["box_type"],
        inner_dimensions=_dimensions(box["size"]),
        quantity=box["quantity"],
        tags=frozenset() if box_requires_weight(box["rule"]) else _ACCEPTS_UNWEIGHED,
        max_payload=Weight.of(payload, "g") if payload is not None else None,
        tag_limits={sap: n for sap, n in box["limits"].items() if n is not None},
        max_items=cap or None,
        void_fill_reserve_ratio=0 if cap else float(1 - alpha),
        cost_minor=box.get("cost_minor", 0),
    )


def _native(
    boxes: list[Row],
    items: list[Row],
    seconds: float,
    alpha: Decimal,
    max_containers: int,
    *,
    preview: bool = False,
) -> PackingResult:
    limited = frozenset(i["sap_code"] for i in items if i.get("max_above_g") is not None)
    products = [_item(k, spec, limited) for k, spec in enumerate(items)]
    count = sum(i.quantity for i in products)
    uniform = len({(i["sap_code"], tuple(i["size"])) for i in items}) == 1
    compact = uniform and count > _COMPACT_THRESHOLD
    turns = uniform and any(
        len(p.dimensions.unique_rotations(p.allowed_rotations)) > 1 for p in products
    )
    grid = uniform and count > 64
    unit_volume = prod(items[0]["size"]) if grid else None
    containers = [_container(box, alpha, unit_volume) for box in boxes]
    options: Row = dict(
        objective="lowest_cost",
        minimum_support_ratio=1.0,
        max_containers=max_containers,
        time_limit_ms=max(1, int(seconds * 1000)),
        effort_budget=EffortBudget(max_restarts=32),  # type: ignore[call-arg]
        top_k=32,
        require_placement_coordinates=not compact,
        validate_result=not compact,
    )
    if grid:
        # In 1.13 the quality profile runs grid greedily and can stop before
        # the cost comparison. Use native beam search on the grid itself.
        config = PackingConfig.balanced(
            solvers=("grid", "extreme_points") if turns else ("grid",),
            container_plan_beam_width=16,
            container_plan_node_limit=100_000,
            multi_start_orders=1,
            **options,
        )
    else:
        # Choose the portfolio only by the goods, never the carton catalog.
        # With side turns, quality runs quick starts before its wider beam.
        # Upright orders can afford native beam search at each start.
        upright = all(i.keep_upright for i in products)
        solvers = ("maximal_spaces", "extreme_points") if upright else ("extreme_points",)
        config = PackingConfig(  # type: ignore[call-arg]
            profile=SolverProfile.BALANCED if upright else SolverProfile.QUALITY,
            solvers=(*solvers, "layer") if preview else solvers,
            multi_start_orders=1 if uniform else 3,
            # With one repeated footprint, spend the search budget on carton
            # combinations. Mixed orientations need that budget for placement.
            container_plan_beam_width=16 if not upright or (uniform and not turns) else 3,
            container_plan_node_limit=100_000,
            max_candidates_per_item=4 if upright else 16,
            **options,
        )
    return Packer(config).pack(products, containers)


def _complete(result: PackingResult) -> bool:
    return result.status in (PackingStatus.FEASIBLE, PackingStatus.OPTIMAL) and not result.unpacked


def _facts(result: PackingResult, *, fixed: bool) -> Row:
    facts: Row = {}
    if result.termination is not None:
        facts["termination"] = result.termination.code
    if not fixed and result.optimality is not None:
        facts["optimality"] = result.optimality.to_dict()
    return facts


def pack_containers(
    boxes: list[Row],
    items: list[Row],
    seconds: float,
    *,
    alpha: Decimal,
    max_containers: int,
    fixed: bool = False,
) -> tuple[str, Packed, Row]:
    """Return Packvium's lowest-cost plan, or verify the exact manual inventory."""
    if seconds <= 0:
        return "UNKNOWN", [], {"termination": "time_limit"}
    try:
        result = _native(boxes, items, seconds, alpha, max_containers)
    except InvalidRequestError:
        return "INVALID_INPUT", [], {}
    count = sum(i["qty"] for i in items)
    if result.status in (PackingStatus.INFEASIBLE, PackingStatus.INVALID_RESULT):
        status, packed = _decode(result, count)
        return status, packed, _facts(result, fixed=fixed)

    # quantity and max_containers are upper bounds. Only a complete native
    # candidate using every requested carton validates an exact manual bill.
    stock = {box["box_type"]: box["quantity"] for box in boxes}
    catalog = {box["box_type"]: box for box in boxes}
    masses = [i.get("weight_g") or 0 for i in items]
    problem = None
    for candidate in (result, *result.alternatives):
        if not _complete(candidate):
            continue
        if fixed and Counter(c.container.id for c in candidate.containers) != stock:
            continue
        if any(c.placement_count == 0 for c in candidate.containers):
            continue
        status, packed = _decode(candidate, count)
        if status != "FEASIBLE":
            problem = "Packvium 布局未通过校验"
            continue
        for key, rows in packed:
            limit = catalog[key]["rule"].get("max_offset_mm")
            if limit is not None and (
                any(not masses[r["type"]] for r in rows)
                or not within_offset(catalog[key]["size"], rows, masses, limit)
            ):
                problem = "重心偏移超限"
                break
        else:
            return status, packed, _facts(candidate, fixed=fixed)

    facts = _facts(result, fixed=fixed or problem is not None)
    if problem:
        return "VALIDATION_FAILED", [], dict(facts, message=problem)
    if fixed:
        facts["message"] = "Packvium 未找到符合指定箱型和箱数的完整布局"
    return "UNKNOWN", [], facts


def _decode(result: PackingResult, count: int) -> tuple[str, Packed]:
    if result.status == PackingStatus.INVALID_RESULT:
        return "VALIDATION_FAILED", []
    if result.status == PackingStatus.INFEASIBLE:
        return "INFEASIBLE", []
    if not _complete(result):
        return "UNKNOWN", []

    packed = []
    seen = set()
    for carton in result.containers:
        rows = []
        placements = carton.expand_placements()
        if not packvium_loading.verifies_top_loading(placements, carton.container):
            return "VALIDATION_FAILED", []
        # A single full support still permits a smaller footprint on a
        # larger pack turned on its side. ALDS requires identical footprints.
        if any(not p.instance.item.keep_upright for p in placements):
            tops = {
                (
                    p.position.x,
                    p.position.y,
                    p.position.z + p.dimensions.height.ticks,
                    p.dimensions.base_area,
                )
                for p in placements
            }
            if any(
                p.position.z
                and (p.position.x, p.position.y, p.position.z, p.dimensions.base_area) not in tops
                for p in placements
            ):
                return "VALIDATION_FAILED", []
        for placement in placements:
            point = placement.position
            coords = (point.x, point.y, point.z)
            instance = placement.instance
            if any(v % _TICKS for v in coords) or instance.id in seen:
                return "VALIDATION_FAILED", []
            seen.add(instance.id)
            rows.append(
                dict(
                    type=int(instance.item.id),
                    sequence=instance.sequence,
                    pos=tuple(v // _TICKS for v in coords),
                    rotation=placement.rotation.value.translate(_TO_ALDS),
                    size=tuple(
                        d.ticks // _TICKS
                        for d in (
                            placement.dimensions.length,
                            placement.dimensions.width,
                            placement.dimensions.height,
                        )
                    ),
                )
            )
        packed.append((carton.container.id, rows))
    if len(seen) != count:
        return "VALIDATION_FAILED", []
    return "FEASIBLE", packed


def pack_variants(
    size: Size,
    items: list[Row],
    seconds: float,
    *,
    max_payload_g: int | None = None,
) -> list[list[Row]]:
    """Return complete alternatives in Packvium's own order for a fixed carton."""
    if not items or seconds <= 0:
        return []
    carton = dict(
        box_type="preview", size=size, limits={}, quantity=1, rule={"max_payload_g": max_payload_g}
    )
    try:
        result = _native([carton], items, seconds, Decimal(1), 1, preview=True)
    except InvalidRequestError:
        return []
    count = sum(i["qty"] for i in items)
    variants = []
    for candidate in (result, *result.alternatives):
        if len(candidate.containers) != 1:
            continue
        status, packed = _decode(candidate, count)
        if status == "FEASIBLE":
            variants.append(packed[0][1])
    return variants
