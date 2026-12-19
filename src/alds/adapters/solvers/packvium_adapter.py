"""One Packvium request per shipment segment or fixed-carton preview."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from decimal import Decimal
from importlib.metadata import version
from math import prod
from time import monotonic

from packvium import (
    Container,
    Dimensions,
    EffortBudget,
    ExtensionRegistry,
    InvalidRequestError,
    Item,
    ItemInstance,
    Length,
    Packer,
    PackingConfig,
    PackingResult,
    PackingStatus,
    Rotation,
    SolverProfile,
    Weight,
)
from packvium.constraints import ConstraintContext, ConstraintResult

from alds.adapters.solvers import packvium_loading
from alds.domain.packing3d.geometry import Row, Size, box_requires_weight, oriented, within_offset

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


def _stack_groups(items: list[Row]) -> list[tuple[str, frozenset[str]]]:
    """Allow support when at least one permitted footprint can match.

    Packvium assigns groups before choosing rotations. ALDS checks the actual
    orientation and exact alignment of every support after packing.
    """
    groups: dict[tuple[tuple[int, ...], ...], str] = {}
    by_base: dict[tuple[int, ...], set[str]] = defaultdict(set)
    bases = []
    for item in items:
        options = tuple(sorted({oriented(item["size"], r)[:2] for r in item["rotations"]}))
        bases.append(options)
        if options not in groups:
            groups[options] = str(len(groups))
            for base in options:
                by_base[base].add(groups[options])
    allowed = {
        options: frozenset(g for base in options for g in by_base[base]) for options in groups
    }
    return [(groups[b], allowed[b]) for b in bases]


def _item(
    index: int, spec: Row, load_limited_saps: frozenset[str], group: str, accepts: frozenset[str]
) -> Item:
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
        stacking_group=group,
        accepts_stacking_groups=accepts,
        weight=Weight.of(weight or 0, "g"),
        max_top_load=Weight.of(above, "g") if above is not None else None,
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


class _FloorColumns:
    """Reserve floor space for later products during a single constrained start."""

    def __init__(self, limits: dict[str, int]) -> None:
        self.limits = limits

    def evaluate(self, context: ConstraintContext) -> ConstraintResult:
        if context.point.z:
            return ConstraintResult.allow()
        key = context.item.item.id
        used = sum(p.position.z == 0 and p.instance.item.id == key for p in context.placements)
        if used >= self.limits[key]:
            return ConstraintResult.reject("column_budget")
        return ConstraintResult.allow()


def _dense_single(
    box: Row, items: list[Row], container: Container, seconds: float
) -> PackingResult | None:
    """Try filling aligned columns before letting a product consume the entire floor.

    This is a sufficient construction only. A miss cannot exclude the carton.
    The ordinary search retains every allowed rotation and all original rules.
    """
    width, depth, height = box["size"]
    if box["rule"].get("max_offset_mm") is not None or any(
        "XYZ" not in item["rotations"] for item in items
    ):
        return None
    # Identical packages can share columns freely, even across order lines.
    if len({tuple(i["size"]) for i in items}) == 1:
        return None
    footprints = []
    for item in items:
        x, y, z = item["size"]
        layers = min(height // z, item.get("max_layers") or item["qty"], item["qty"])
        if not layers or x > width or y > depth:
            return None
        footprints.append((x * y, item["qty"], layers))

    # Find the shallowest layer target that fits by area. Using the maximum
    # height of a large carton would needlessly restrict floor placements.
    def columns(target: int) -> list[int]:
        return [1 + (qty - 1) // min(target, cap) for _, qty, cap in footprints]

    def fits_floor(target: int) -> bool:
        return (
            sum(f[0] * n for f, n in zip(footprints, columns(target), strict=True)) <= width * depth
        )

    low, high = 2, max(f[2] for f in footprints)
    if fits_floor(1) or not fits_floor(high):
        return None
    while low < high:
        mid = (low + high) // 2
        if fits_floor(mid):
            high = mid
        else:
            low = mid + 1
    limits = {str(k): n for k, n in enumerate(columns(low))}

    aligned = [dict(i, rotations=("XYZ",)) for i in items]
    groups = _stack_groups(aligned)
    limited = frozenset(i["sap_code"] for i in items if i.get("max_above_g") is not None)
    products = [_item(k, item, limited, *groups[k]) for k, item in enumerate(aligned)]
    config = PackingConfig.balanced(
        objective="lowest_cost",
        solvers=("maximal_spaces",),
        max_containers=1,
        minimum_support_ratio=1.0,
        multi_start_orders=1,
        max_candidates_per_item=1,
        container_plan_beam_width=1,
        time_limit_ms=max(1, int(seconds * 1000)),
    )
    extensions = ExtensionRegistry(placement_constraints=(_FloorColumns(limits),))  # type: ignore[call-arg]
    result = Packer(config, extensions=extensions).pack(products, [container])
    return result if _complete(result) else None


class _ColumnOrder:
    """Give each product a share of the floor before adding further layers."""

    def __init__(self, height: int, heights: list[int], stage: int = 0) -> None:
        self.name = f"columns_{height}_{stage}"
        self.stage = stage
        self.height = height
        self.heights = heights

    def order(self, items: Sequence[ItemInstance], seed: int) -> list[ItemInstance]:
        def key(instance: ItemInstance) -> tuple[int, int, str, int]:
            item = instance.item
            height = self.heights[int(item.id)]
            layers = max(1, self.height // height)
            if item.must_be_on_floor:
                layers = 1
            elif item.max_stacked_items is not None:
                layers = min(layers, item.max_stacked_items + 1)
            columns = (item.quantity + layers - 1) // layers
            priority = (-height, -item.dimensions.base_area, -item.quantity)[self.stage]
            return (instance.sequence - 1) // columns, priority, item.id, instance.sequence

        return sorted(items, key=key)


def _column_orders(size: Size, items: list[Row], stage: int = 0) -> tuple[_ColumnOrder, ...]:
    # Heights only guide ordering. Packvium still chooses every position and
    # rotation. Vary the target where another layer of a product would fit.
    if len(items) < 2 or (not stage and all(r[2] == "Z" for i in items for r in i["rotations"])):
        return ()
    heights = [min(oriented(i["size"], r)[2] for r in i["rotations"]) for i in items]
    if not all(heights):
        return ()
    area = sum(prod(i["size"]) // h * i["qty"] for i, h in zip(items, heights, strict=True))
    if not stage and area <= size[0] * size[1]:
        return ()
    targets = {
        h * n
        for h, i in zip(heights, items, strict=True)
        for n in range(2, min(i["qty"], size[2] // h, 8 if not stage else 16) + 1)
    }
    # Keep the number of starts bounded even for a large mixed shipment.
    return tuple(
        _ColumnOrder(t, heights, stage)
        for t in sorted(targets, key=lambda t: (abs(2 * t - size[2]), t))[: (8, 16, 24)[stage]]
    )


def _native(
    boxes: list[Row],
    items: list[Row],
    seconds: float,
    alpha: Decimal,
    max_containers: int,
    *,
    preview: bool = False,
    column_orders: tuple[_ColumnOrder, ...] = (),
    stage: int = 0,
) -> PackingResult:
    limited = frozenset(i["sap_code"] for i in items if i.get("max_above_g") is not None)
    groups = _stack_groups(items)
    products = [_item(k, spec, limited, *groups[k]) for k, spec in enumerate(items)]
    count = sum(i.quantity for i in products)
    uniform = len({(i["sap_code"], tuple(i["size"])) for i in items}) == 1
    compact = uniform and count > _COMPACT_THRESHOLD
    turns = uniform and any(
        len(p.dimensions.unique_rotations(p.allowed_rotations)) > 1 for p in products
    )
    grid = uniform and count > 64
    unit_volume = prod(items[0]["size"]) if grid else None
    containers = [_container(box, alpha, unit_volume) for box in boxes]
    if not stage and not preview and max_containers == 1 and len(boxes) == 1 and len(items) > 1:
        start = monotonic()
        packed = _dense_single(boxes[0], items, containers[0], min(seconds / 2, 0.15))
        if packed is not None:
            return packed
        seconds -= monotonic() - start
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
    if stage:
        options["seed"] = 42 + stage
    if stage and not preview and not compact:
        # Keep every permitted orientation. Vary both the spatial solver and
        # the placement beam independently of the ordinary pricing search.
        if stage == 1 and max_containers == 1:
            column_orders = _column_orders(boxes[0]["size"], items, 1)
        if not column_orders:
            config = PackingConfig(  # type: ignore[call-arg]
                profile=SolverProfile.BALANCED,
                solvers=(
                    ("layer", "extreme_points"),
                    ("maximal_spaces", "layer"),
                    ("extreme_points", "maximal_spaces", "layer"),
                )[stage - 1],
                multi_start_orders=1 if uniform else (3, 6, 10)[stage - 1],
                container_plan_beam_width=(4, 8, 24)[stage - 1],
                max_candidates_per_item=(4, 12, 24)[stage - 1],
                **options,
            )
            return Packer(config).pack(products, containers)
    if preview and stage and not column_orders and not compact:
        # Explore other free spaces and wider placement beams for small or
        # homogeneous cartons where interleaving cannot change the order.
        config = PackingConfig(  # type: ignore[call-arg]
            profile=SolverProfile.BALANCED,
            solvers=("maximal_spaces", "extreme_points")
            if stage == 1
            else ("extreme_points", "layer"),
            multi_start_orders=1 if uniform else 6,
            container_plan_beam_width=4 if stage == 1 else 12,
            max_candidates_per_item=8 if stage == 1 else 16,
            **options,
        )
        return Packer(config).pack(products, containers)
    if column_orders:
        # A single carton needs no carton-plan branching. Spend the preview
        # budget on different layer orders, with all permitted turns available.
        config = PackingConfig(  # type: ignore[call-arg]
            profile=SolverProfile.QUALITY,
            solvers=("extreme_points", "layer"),
            multi_start_orders=6 + len(column_orders),
            container_plan_beam_width=1,
            max_candidates_per_item=1,
            container_plan_node_limit=1,
            **options,
        )
        extensions = ExtensionRegistry(item_order_strategies=column_orders)  # type: ignore[call-arg]
        return Packer(config, extensions=extensions).pack(products, containers)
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
    if result.unpacked:
        # Keep the native evidence by product, not a copy per physical unit.
        rejected = Counter(
            (u.instance.item.id, u.reason, u.proof.level if u.proof else "unknown")
            for u in result.unpacked
        )
        facts["refusals"] = [
            dict(item=item, reason=reason, level=level, count=n)
            for (item, reason, level), n in rejected.items()
        ]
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
    stage: int = 0,
) -> tuple[str, Packed, Row]:
    """Return Packvium's lowest-cost plan, or verify the exact manual inventory."""
    if seconds <= 0:
        return "UNKNOWN", [], {"termination": "time_limit"}
    try:
        result = _native(boxes, items, seconds, alpha, max_containers, stage=stage)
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
    stage: int = 0,
) -> list[list[Row]]:
    """Try distinct product orders within one fixed-carton time budget."""
    if not items or seconds <= 0:
        return []
    carton = dict(
        box_type="preview", size=size, limits={}, quantity=1, rule={"max_payload_g": max_payload_g}
    )
    deadline = monotonic() + seconds
    indices = tuple(range(len(items)))
    orders = dict.fromkeys(
        (
            indices,
            tuple(sorted(indices, key=lambda i: -prod(items[i]["size"][:2]))),
            tuple(sorted(indices, key=lambda i: -items[i]["size"][2])),
        )
    )
    column_orders = _column_orders(size, items, stage)
    if column_orders:
        # One native search shares the full deadline across its built-in and
        # interleaved orders. Reordering the input list alone is lost on sorting.
        orders = dict.fromkeys((indices,))
    count = sum(i["qty"] for i in items)
    variants = []
    for i, order in enumerate(orders):
        remaining = seconds if i == 0 else deadline - monotonic()
        if remaining <= 0:
            break
        try:
            result = _native(
                [carton],
                [items[j] for j in order],
                remaining / (len(orders) - i),
                Decimal(1),
                1,
                preview=True,
                column_orders=column_orders,
                stage=stage,
            )
        except InvalidRequestError:
            continue
        for candidate in (result, *result.alternatives):
            if len(candidate.containers) != 1:
                continue
            status, packed = _decode(candidate, count)
            if status == "FEASIBLE":
                rows = packed[0][1]
                for row in rows:
                    row["type"] = order[row["type"]]
                variants.append(rows)
    return variants
