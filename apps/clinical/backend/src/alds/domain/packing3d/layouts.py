"""Verified, preview-only alternatives for the contents of a fixed billable bin."""

from collections import Counter, defaultdict
from itertools import pairwise
from math import hypot, prod
from time import monotonic
from typing import Protocol

from alds.domain.packing3d.geometry import (
    Row,
    Size,
    load_ok,
    mass_center,
    oriented,
    placement_profile,
    validate,
    within_offset,
)
from alds.domain.packing3d.layers import DEFAULT_ROTATIONS, groups, regions
from alds.domain.packing3d.stability import lateral_metrics, search_depth, stability_rank

MAX_LAYOUTS = 10
LayoutSignature = tuple[tuple[str, Size, int, int, int], ...]


class PackingSearch(Protocol):
    def __call__(
        self,
        size: Size,
        items: list[Row],
        seconds: float,
        /,
        *,
        max_payload_g: int | None = None,
    ) -> list[list[Row]]: ...


def _grid(values: list[float]) -> Size:
    return tuple(round(v * 100) for v in values)


def _signature(rows: list[Row], specs: list[Row]) -> LayoutSignature:
    """Compare occupied space per SAP after validate() sorts by z, y, x.

    Ignore translations, symmetric rotations and swaps of identical instances.
    """
    left = min(r["pos"][0] for r in rows)
    front = min(r["pos"][1] for r in rows)
    return tuple(
        (
            specs[r["type"]]["sap_code"],
            r["size"],
            r["pos"][0] - left,
            r["pos"][1] - front,
            r["pos"][2],
        )
        for r in rows
    )


def _measure(
    box: Size,
    rows: list[Row],
    specs: list[Row],
    masses: list[int],
    weighted: bool,
) -> Row:
    planes: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        planes[row["pos"][2]].append(row)
    profile = placement_profile(rows, masses)
    center = mass_center(rows, masses)
    layers = []
    irregular = 0
    area = occupied = 0
    for z, plane in sorted(planes.items()):
        used = sum(r["size"][0] * r["size"][1] for r in plane)
        envelope = prod(
            max(r["pos"][d] + r["size"][d] for r in plane) - min(r["pos"][d] for r in plane)
            for d in (0, 1)
        )
        area += used
        occupied += envelope
        irregular += len({r["size"][2] for r in plane}) - 1
        layers.append(
            dict(
                z_mm=z / 100,
                count=len(plane),
                coverage=used / (box[0] * box[1]),
                regions=regions(plane, specs),
            )
        )
    return dict(
        **profile.metrics_mm(),
        **lateral_metrics(box, rows),
        layer_inset=sum(max(0, a["coverage"] - b["coverage"]) for a, b in pairwise(layers)),
        rotation_changes=sum(a["rotation"] != b["rotation"] for a, b in pairwise(rows)),
        floor_count=layers[0]["count"],
        floor_ratio=layers[0]["coverage"],
        offset_mm=hypot(center[0] - box[0] / 2, center[1] - box[1] / 2) / 100,
        layer_count=len(layers),
        max_stack_layers=max(Counter(r["pos"][:2] for r in rows).values()),
        layers=layers,
        compactness=area / occupied,
        uneven_heights=irregular,
        **({"center_of_gravity_mm": [v / 100 for v in center]} if weighted else {}),
    )


def preview_layouts(
    bin_data: Row,
    supplier: str,
    rules: Row,
    seconds: float = 2,
    search: PackingSearch | None = None,
) -> Row:
    deadline = monotonic() + seconds
    items = bin_data["placements"]
    box = _grid(bin_data["inner_size_mm"])
    rule: Row = next(
        (
            b
            for b in rules.get("boxes", [])
            if (b["supplier"], b["box"], b["temperature"])
            == (supplier, bin_data["box_type"], bin_data["temperature"])
        ),
        {},
    )
    limit = rule.get("max_offset_mm")
    specs: list[Row] = []
    original = []
    for i, item in enumerate(items):
        rot = item["rotation"]
        dims = _grid(item["oriented_size_mm"])
        spec = rules.get("products", {}).get(item["sap_code"], {})
        specs.append(
            dict(
                size=tuple(dims[rot.index(axis)] for axis in "XYZ"),
                qty=1,
                sap_code=item["sap_code"],
                **{"rotations": DEFAULT_ROTATIONS, **spec},
            )
        )
        original.append(dict(type=i, pos=_grid(item["position_mm"]), rotation=rot, size=dims))
    weighted = all(s.get("weight_g") for s in specs)
    masses = [s["weight_g"] if weighted else prod(s["size"]) for s in specs]
    billed = _measure(box, original, specs, masses, weighted)
    detail: Row = dict(
        metrics={**bin_data["metrics"], **billed},
        layouts={},
        recommended_mode="original",
        layout_source=bin_data.get("engine", "original"),
    )
    payload = rule.get("max_payload_g")
    if not weighted and (
        payload is not None
        or limit is not None
        or any(s.get("max_above_g") is not None for s in specs)
    ):
        return detail
    if payload is not None and sum(masses) > payload:
        return detail

    # Keep Packvium's seeded starts independent of the original loading order.
    grouped = sorted(groups(specs), key=lambda group: specs[group[0]]["sap_code"])
    types = [dict(specs[g[0]], qty=len(g)) for g in grouped]
    volume = sum(prod(i["size"]) * i["qty"] for i in types)
    utilization = volume / prod(box)
    turns = [{oriented(i["size"], r) for r in i["rotations"]} for i in types]
    lower = max(volume / prod(box[:2]), max(min(d[2] for d in choices) for choices in turns)) / 100
    complex_load = len(types) > 1 or any(len(choices) > 1 for choices in turns)

    def describe(metrics: Row) -> None:
        detail["preview_rank"] = stability_rank(metrics, utilization)
        detail["search_depth"] = (
            search_depth(metrics, utilization, lower, complex_load) if len(items) > 1 else 0
        )

    describe(billed)
    remaining = deadline - monotonic()
    if search is None or remaining <= 0:
        return detail
    try:
        candidates = search(box, types, remaining, max_payload_g=payload)
    except (RuntimeError, ValueError, OverflowError, TimeoutError):
        return detail
    if not candidates:
        return detail
    # Packvium's one-based sequence identifies each instance within a product,
    # independently of the order in which placements are returned or displayed.
    instances = {
        (kind, sequence): index
        for kind, group in enumerate(grouped)
        for sequence, index in enumerate(group, 1)
    }

    def valid(rows: list[Row]) -> bool:
        return not validate(box, specs, rows) and load_ok(rows, specs, masses)

    def allowed(rows: list[Row]) -> bool:
        return limit is None or within_offset(box, rows, masses, limit)

    # Keep stable variant IDs for older clients. Rank independently of the bill.
    layouts: dict[str, Row] = {}
    seen: set[LayoutSignature] = set()
    if valid(original) and allowed(original):
        layouts["variant_1"] = dict(placements=items, metrics=billed, layout_source="packvium")
        seen.add(_signature(original, specs))

    verified = False
    for placed in candidates:
        try:
            rows = [dict(r, type=instances[r["type"], r["sequence"]]) for r in placed]
        except KeyError:
            continue
        if not valid(rows) or not allowed(rows):
            continue
        verified = True
        signature = _signature(rows, specs)
        if signature in seen:
            continue
        seen.add(signature)
        output = []
        for step, r in enumerate(rows, 1):
            output.append(
                dict(
                    items[r["type"]],
                    step=step,
                    rotation=r["rotation"],
                    position_mm=[v / 100 for v in r["pos"]],
                    oriented_size_mm=[v / 100 for v in r["size"]],
                    supported_by=[items[rows[k]["type"]]["instance_id"] for k in r["supports"]]
                    or ["FLOOR"],
                )
            )
        layouts[f"variant_{len(layouts) + 1}"] = dict(
            placements=output,
            metrics=_measure(box, rows, specs, masses, weighted),
            layout_source="packvium",
        )
        if monotonic() >= deadline:
            break
    if verified:
        # Older 1.1 clients still read these aliases. They add no extra choices.
        alternatives = sorted(
            list(layouts)[1:], key=lambda k: stability_rank(layouts[k]["metrics"], utilization)
        )
        keep = {"variant_1", *alternatives[: MAX_LAYOUTS - 1]}
        layouts = {
            f"variant_{i}": layout
            for i, layout in enumerate((v for k, v in layouts.items() if k in keep), 1)
        }
        recommended = min(layouts, key=lambda k: stability_rank(layouts[k]["metrics"], utilization))
        describe(layouts[recommended]["metrics"])
        first = layouts["variant_1"]
        layouts.update(compact=first, balanced=first, layered=first, floor=first)
        detail.update(layouts=layouts, recommended_mode=recommended)
    return detail
