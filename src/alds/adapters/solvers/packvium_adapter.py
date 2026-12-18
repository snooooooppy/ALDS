"""Packvium owns container selection, allocation, orientation and all placements."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from importlib.metadata import version
from math import prod
from time import monotonic

from packvium import (
    Container,
    Dimensions,
    ExtensionRegistry,
    InvalidRequestError,
    Item,
    Length,
    PackedContainer,
    Packer,
    PackingConfig,
    PackingResult,
    PackingStatus,
    Placement,
    Rotation,
    UnpackedItem,
    Weight,
)
from packvium.centre_of_mass import centre_of_mass_offset_ppm
from packvium.constraints import ConstraintContext, ConstraintResult, direct_support_view
from packvium.extensions import OBJECTIVE_SCORERS, DefaultSolutionScorer

from alds.adapters.solvers import packvium_loading
from alds.adapters.solvers.packvium_stability import StabilityScorer, TwoPassOrder, upright_trials
from alds.config.constants import PACKING_ITEM_LIMIT
from alds.domain.packing3d.geometry import Row, Size, box_requires_weight

ENGINE = f"Packvium {version('packvium')}"
_COMPACT_THRESHOLD = 1000
_ACCEPTS_UNWEIGHED = frozenset({"accepts_unweighed"})
_TICKS = Length.TICKS_PER_MM // 100  # ALDS coordinates are hundredths of a millimetre.
_TO_PACKVIUM = str.maketrans("XYZ", "LWH")
_TO_ALDS = str.maketrans("LWH", "XYZ")
_OBJECTIVES = {
    "boxes": "default",
    "cost": "lowest_cost",
    "balanced": "alds_balanced",
    "preview": "open_dimension_height",
}


class _Balanced(DefaultSolutionScorer):
    """For a fixed shipment, price × box count / utilization scales with total volume."""

    @classmethod
    def score_containers(
        cls, containers: Sequence[PackedContainer], unpacked: Sequence[UnpackedItem]
    ) -> tuple[int, ...]:
        missing, count, cost, unused, height = super().score_containers(containers, unpacked)
        volume = sum(c.container.inner_dimensions.volume for c in containers)
        return missing, cost * count * volume, count, cost, unused, height


# Register a distinct objective so Packvium also uses it during multi-container search.
OBJECTIVE_SCORERS["alds_balanced"] = lambda config: _Balanced()


@dataclass(frozen=True)
class _CenterLimit:
    """Let Packvium reject a final placement that leaves a carton off centre."""

    count: int
    limit_ppm: int

    def evaluate(self, context: ConstraintContext) -> ConstraintResult:
        if len(context.placements) + 1 == self.count:
            # Zero clearance: the physical and envelope origins coincide.
            last = Placement(  # type: ignore[call-arg]
                context.item,
                context.point,
                context.rotation,
                context.dimensions,
                context.point,
                context.envelope_dimensions,
            )
            offset = centre_of_mass_offset_ppm(
                context.container.inner_dimensions, (*context.placements, last)
            )
            if offset > self.limit_ppm:
                return ConstraintResult.reject("center_offset")
        return ConstraintResult.allow()


def _dimensions(size: Size) -> Dimensions:
    x, y, z = size
    return Dimensions.of(x * _TICKS, y * _TICKS, z * _TICKS, unit="ticks")


class _AlignedSupport:
    """Allow independent turns between columns, keeping each stack aligned."""

    def evaluate(self, context: ConstraintContext) -> ConstraintResult:
        # Full support by a single upright copy already implies equal
        # footprints. A side turn may instead leave a smaller base on top.
        if context.point.z and not context.item.item.keep_upright:
            view = direct_support_view(context.placements, context.item, context.envelope_box)
            if any(s.box.dimensions.base_area != s.area for s in view.supporters):
                return ConstraintResult.reject("misaligned_stack")
        return ConstraintResult.allow()


def _packer(
    config: PackingConfig, center: _CenterLimit | None = None, *, two_pass: bool = False
) -> Packer:
    constraints = (_AlignedSupport(),) if center is None else (_AlignedSupport(), center)
    extensions = ExtensionRegistry(  # type: ignore[call-arg]
        placement_constraints=constraints,
        item_order_strategies=(TwoPassOrder(),) if two_pass else (),
    )
    scorer = StabilityScorer(config) if config.require_placement_coordinates else None
    return Packer(config, extensions=extensions, solution_scorer=scorer)


def _mixed_alternatives(
    products: list[Item], containers: list[Container], options: Row, deadline: float
) -> list[PackingResult]:
    """Spend only the remaining search budget on extra Packvium starts."""
    trials = upright_trials(products)
    results: list[PackingResult] = []
    for i, trial in enumerate(trials):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        config = PackingConfig.balanced(
            time_limit_ms=max(1, int(remaining * 1000 / (len(trials) - i))),
            multi_start_orders=2,
            **dict(options, solvers=("maximal_spaces",)),
        )
        result = _packer(config, two_pass=True).pack(trial, containers)
        results.extend((result, *result.alternatives))
    return results


def _item(
    index: int,
    spec: Row,
    *,
    orientation: Rotation | None = None,
    load_limited_saps: frozenset[str] = frozenset(),
) -> Item:
    above = spec.get("max_above_g")
    layers = spec.get("max_layers")
    sap = spec["sap_code"]
    weight = spec.get("weight_g")
    rotations = (
        (orientation,)
        if orientation is not None
        else tuple(Rotation(r.translate(_TO_PACKVIUM)) for r in spec["rotations"])
    )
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
        priority=max(0, PACKING_ITEM_LIMIT - (layers or PACKING_ITEM_LIMIT)),
    )


def _container(box: Row, alpha: Decimal, unit_volume: int | None) -> Container:
    payload = box["rule"].get("max_payload_g")
    # The native grid solver supports max_items. For equal-volume goods this
    # expresses the reserve exactly, even when a full grid has thousands of cells.
    cap = int(prod(box["size"]) * alpha // unit_volume) if unit_volume else None
    max_items = box.get("max_items")
    if max_items and cap:
        max_items = min(max_items, cap)
    return Container.create(
        id=box["box_type"],
        inner_dimensions=_dimensions(box["size"]),
        quantity=box["quantity"],
        tags=frozenset() if box_requires_weight(box["rule"]) else _ACCEPTS_UNWEIGHED,
        max_payload=Weight.of(payload, "g") if payload is not None else None,
        tag_limits={sap: n for sap, n in box["limits"].items() if n is not None},
        max_items=max_items or cap or None,
        void_fill_reserve_ratio=0 if cap else float(1 - alpha),
        cost_minor=box.get("cost_minor", 0),
    )


def _complete(result: PackingResult) -> bool:
    return result.status in (PackingStatus.FEASIBLE, PackingStatus.OPTIMAL) and not result.unpacked


def _cheapest_single(result: PackingResult, stock: list[Container]) -> bool:
    """One carton minimizing both cost and volume cannot lose to a multi-carton plan."""
    if not _complete(result) or len(result.containers) != 1:
        return False
    chosen = result.containers[0].container
    return all(
        chosen.cost_minor <= b.cost_minor
        and chosen.inner_dimensions.volume <= b.inner_dimensions.volume
        for b in stock
    )


def _check_center(
    result: PackingResult, products: list[Item], boxes: list[Row], options: Row, deadline: float
) -> PackingResult:
    """Request a native centred layout for the same contents and chosen box."""
    carton = result.containers[0]
    box = next(b for b in boxes if b["box_type"] == carton.container.id)
    limit = box["rule"].get("max_offset_mm")
    if limit is None:
        return result
    # Packvium uses a relative threshold. ALDS rechecks both axes in millimetres.
    ppm = limit * 100 * 2_000_000 // max(box["size"][:2])
    dimensions = carton.container.inner_dimensions
    if centre_of_mass_offset_ppm(dimensions, carton.expand_placements()) <= ppm:
        return result
    remaining = deadline - monotonic()
    if remaining <= 0:
        return result
    count = sum(p.quantity for p in products)
    config = PackingConfig.fast(
        time_limit_ms=max(1, int(remaining * 1000)),
        **dict(options, max_containers=1, solvers=("extreme_points",), max_candidates_per_item=2),
    )
    centered = _packer(config, _CenterLimit(count, ppm)).pack(products, [carton.container])
    return centered if _complete(centered) else result


def pack_containers(
    boxes: list[Row],
    items: list[Row],
    seconds: float,
    *,
    alpha: Decimal,
    max_containers: int,
    strategy: str,
    fixed: bool = False,
) -> tuple[str, list[tuple[str, list[Row]]]]:
    """Submit the entire order segment and all eligible stock together."""
    if seconds <= 0:
        return "UNKNOWN", []
    volumes = {prod(spec["size"]) for spec in items}
    count = sum(i["qty"] for i in items)
    mixed = len({i["sap_code"] for i in items}) > 1
    compact = count > _COMPACT_THRESHOLD and not mixed
    multi_start = mixed and count > 7
    methods: tuple[str, ...] = ("maximal_spaces", "extreme_points")
    # A volume-first pass can miss a smaller carton when two products cannot
    # share a stack. Let Packvium try multiple load orders on the same catalog.
    if multi_start:
        methods = ("extreme_points", "maximal_spaces")
    if count <= 7:
        methods += ("exact_small",)

    deadline = monotonic() + seconds
    aliases: dict[str, str] = {}
    try:
        limited = frozenset(i["sap_code"] for i in items if i.get("max_above_g") is not None)
        products = [_item(k, spec, load_limited_saps=limited) for k, spec in enumerate(items)]
        volume = next(iter(volumes)) if len(volumes) == 1 else None
        containers = [_container(box, alpha, volume) for box in boxes]
        compare_cost = strategy in ("cost", "balanced") and len(containers) > 1
        options: Row = dict(
            minimum_support_ratio=1.0,
            max_containers=max_containers,
            container_plan_beam_width=1 if multi_start else (4 if mixed else 16),
            container_plan_node_limit=512,
            objective=_OBJECTIVES[strategy],
            solvers=methods if mixed else ("grid",),
            require_placement_coordinates=not compact,
            validate_result=not compact,
        )

        def prefer(first: PackingResult, other: PackingResult) -> PackingResult:
            if not _complete(other):
                return first
            if not _complete(first):
                return other
            # A lower-scoring plan can leave part of a manual bill unused.
            if fixed and len(first.containers) != len(other.containers):
                return other if len(other.containers) == max_containers else first
            return other if other.score < first.score else first

        def search(stock_boxes: list[Container], budget: float) -> PackingResult:
            ms = max(1, int(budget * 1000))
            if multi_start:
                config = PackingConfig.balanced(time_limit_ms=ms, multi_start_orders=3, **options)
            else:
                config = PackingConfig.fast(time_limit_ms=ms, **options)
            first = _packer(config).pack(products, stock_boxes)
            if multi_start:
                # The greedy starts prioritize item count. Compare competing
                # carton combinations once, without repeating the wider search
                # for every loading order and orientation trial.
                remaining = deadline - monotonic()
                if compare_cost and remaining > 0 and not _cheapest_single(first, stock_boxes):
                    config = PackingConfig.fast(
                        time_limit_ms=max(1, int(remaining * 1000)),
                        **dict(options, container_plan_beam_width=2),
                    )
                    first = prefer(first, _packer(config).pack(products, stock_boxes))
                for other in _mixed_alternatives(products, stock_boxes, options, deadline):
                    first = prefer(first, other)
                return first
            if mixed or (compact and _complete(first)):
                return first
            if not any(
                len(p.dimensions.unique_rotations(p.allowed_rotations)) > 1 for p in products
            ):
                return first
            # A complete grid short-circuits Packvium's portfolio, even if
            # individual turns could save an entire carton or a layer. Request
            # a separate, narrower search and retain the grid on timeout.
            remaining = deadline - monotonic()
            if remaining <= 0:
                return first
            turns = methods if count <= 7 else ("maximal_spaces",)
            config = PackingConfig.fast(
                time_limit_ms=max(1, int(remaining * 1000)),
                **dict(options, solvers=turns, container_plan_beam_width=1),
            )
            other = _packer(config).pack(products, stock_boxes)
            return prefer(first, other)

        result = search(containers, seconds)
        remaining = deadline - monotonic()
        if result.status == PackingStatus.BEST_FOUND and remaining > 0 and mixed:
            # A broader native search can complete a partial solution by
            # trying more loading orders on the very same item and box sets.
            config = PackingConfig.balanced(time_limit_ms=max(1, int(remaining * 1000)), **options)
            result = _packer(config).pack(products, containers)
        if (
            fixed
            and len(boxes) == 1
            and _complete(result)
            and len(result.containers) < max_containers
        ):
            # A manual bill can require more identical cartons than the minimum.
            # Packvium has no minimum-count option. Offer two stock limits whose
            # total is exactly the order quantity, so no copy can stay empty.
            # No product or order line is assigned to either stock group here.
            remaining = deadline - monotonic()
            if remaining <= 0:
                return "UNKNOWN", []
            original = boxes[0]
            cap, extra = divmod(count, max_containers)
            stock = [dict(original, max_items=cap, quantity=max_containers - extra)]
            if extra:
                alias = original["box_type"] + "#extra"
                aliases[alias] = original["box_type"]
                stock.append(dict(original, box_type=alias, max_items=cap + 1, quantity=extra))
            containers = [_container(box, alpha, volume) for box in stock]
            result = search(containers, remaining)
        if not aliases and _complete(result) and len(result.containers) == 1:
            result = _check_center(result, products, boxes, options, deadline)
    except InvalidRequestError:
        return "INVALID_INPUT", []
    return _decode(result, count, aliases)


def _decode(
    result: PackingResult, count: int, aliases: dict[str, str]
) -> tuple[str, list[tuple[str, list[Row]]]]:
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
                )
            )
        bid = carton.container.id
        packed.append((aliases.get(bid, bid), rows))
    if len(seen) != count:
        return "VALIDATION_FAILED", []
    return "FEASIBLE", packed


def _preview_box(size: Size, max_payload_g: int | None) -> Row:
    return dict(
        box_type="preview", size=size, limits={}, quantity=1, rule={"max_payload_g": max_payload_g}
    )


def pack(
    size: Size,
    items: list[Row],
    seconds: float,
    *,
    max_payload_g: int | None = None,
) -> tuple[str, list[Row]]:
    """Repack a single verified carton for display, preserving the billed contents."""
    status, packed = pack_containers(
        [_preview_box(size, max_payload_g)],
        items,
        seconds,
        alpha=Decimal(1),
        max_containers=1,
        strategy="preview",
    )
    return status, packed[0][1] if len(packed) == 1 else []


def pack_variants(
    size: Size,
    items: list[Row],
    seconds: float,
    *,
    max_payload_g: int | None = None,
) -> list[list[Row]]:
    """Return complete native preview candidates in Packvium's low-height order."""
    if not items or seconds <= 0:
        return []
    count = sum(item["qty"] for item in items)
    if count > _COMPACT_THRESHOLD:
        # Keep the fast grid path and avoid materializing many large copies.
        status, rows = pack(size, items, seconds, max_payload_g=max_payload_g)
        return [rows] if status == "FEASIBLE" and rows else []

    uniform = len(items) == 1
    starts = 1 if uniform else 6
    methods: tuple[str, ...] = ("maximal_spaces", "extreme_points")
    # Packvium shares the deadline across solvers and loading orders. Reduce
    # the number of trials for large cartons unless the user requested a deep run.
    if count > 200 and seconds < 5:
        starts = 1
        if uniform:
            methods = ("maximal_spaces",)
    elif not uniform and count > 100 and seconds < 5:
        methods = ("extreme_points",)
        starts = 3
    elif count <= 7:
        methods += ("exact_small",)
    if uniform:
        # A successful grid can end Packvium's search, so try other layouts first.
        methods += ("grid",)
    variants: list[tuple[tuple[int | float, ...], list[Row]]] = []
    deadline = monotonic() + seconds
    try:
        products = [_item(k, spec) for k, spec in enumerate(items)]
        carton = _container(_preview_box(size, max_payload_g), Decimal(1), None)
        trials = [products]
        if uniform and len(products[0].allowed_rotations) > 1:
            # Retain the free-turn trial first. The single-orientation trials
            # can yield additional low, even grids for the same carton.
            product = products[0]
            choices = product.dimensions.unique_rotations(product.allowed_rotations)
            if len(choices) > 1:
                trials.extend([_item(0, items[0], orientation=r)] for r, _ in choices)
        for i, trial in enumerate(trials):
            remaining = seconds if not i else deadline - monotonic()
            if remaining <= 0:
                break
            config = PackingConfig.balanced(
                time_limit_ms=max(1, int(remaining * 1000 / (len(trials) - i))),
                max_containers=1,
                minimum_support_ratio=1.0,
                objective=_OBJECTIVES["preview"],
                solvers=methods,
                multi_start_orders=starts,
                top_k=16,
            )
            result = _packer(config).pack(trial, [carton])
            candidates = [result, *result.alternatives]
            if not uniform and count > 7:
                options = dict(
                    max_containers=1, minimum_support_ratio=1.0, objective=config.objective
                )
                candidates.extend(_mixed_alternatives(products, [carton], options, deadline))
            for candidate in candidates:
                if len(candidate.containers) != 1:
                    continue
                status, packed = _decode(candidate, count, {})
                if status == "FEASIBLE":
                    variants.append((candidate.score, packed[0][1]))
    except InvalidRequestError:
        return []
    return [rows for _, rows in sorted(variants, key=lambda pair: pair[0])]
