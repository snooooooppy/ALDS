"""Verified, preview-only alternatives for the contents of a fixed billable bin."""

from collections import defaultdict
from collections.abc import Callable
from math import hypot, prod
from time import monotonic

from alds.domain.packing3d.geometry import Row, Size, balance, mass_center, shelves, validate
from alds.domain.packing3d.layers import ROTATIONS, build_layers, groups, regions

NativeSearch = Callable[[Size, list[Row], float], tuple[str, list[Row]]]


def _grid(values: list[float]) -> Size:
    return tuple(round(v * 100) for v in values)


def _load_ok(rows: list[Row], specs: list[Row], masses: list[int]) -> bool:
    # Without measured pressure distribution, charge the full load to each support.
    if not any(s.get("max_above_g") is not None for s in specs):
        return True
    above = [0] * len(rows)
    for i in reversed(range(len(rows))):
        r = rows[i]
        limit = specs[r["type"]].get("max_above_g")
        if limit is not None and above[i] > limit:
            return False
        for k in r["supports"]:
            above[k] += above[i] + masses[r["type"]]
    return True


def _stats(box: Size, rows: list[Row], specs: list[Row], masses: list[int], weighted: bool) -> Row:
    planes: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        planes[row["pos"][2]].append(row)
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
        floor_count=layers[0]["count"],
        floor_ratio=layers[0]["coverage"],
        height_mm=max(r["pos"][2] + r["size"][2] for r in rows) / 100,
        offset_mm=hypot(center[0] - box[0] / 2, center[1] - box[1] / 2) / 100,
        center_height_mm=center[2] / 100,
        layer_count=len(layers),
        layers=layers,
        compactness=area / occupied,
        uneven_heights=irregular,
        **({"center_of_gravity_mm": [v / 100 for v in center]} if weighted else {}),
    )


def _rank(info: Row, mode: str) -> tuple[float, ...]:
    layers = info["layers"]
    lower = layers[:-1] or layers
    regular = (
        info["uneven_heights"],
        len(layers),
        sum(p["regions"] for p in layers),
        -sum(p["coverage"] for p in lower) / len(lower),
        -info["compactness"],
    )
    low = (info["height_mm"], info["center_height_mm"])
    offset = (round(info["offset_mm"], 6),)
    if mode == "layered":
        return regular[:3] + (-info["compactness"], regular[3]) + low + offset
    if mode == "compact":
        return (low[0], -info["compactness"], low[1]) + regular + offset
    if mode == "balanced":
        return offset + regular + low
    if mode == "floor":
        return (-info["floor_count"], -info["floor_ratio"]) + low
    return regular + low + offset


def preview_layouts(
    bin_data: Row, supplier: str, rules: Row, seconds: float = 2, native: NativeSearch | None = None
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
                **{"rotations": ROTATIONS, **spec},
            )
        )
        original.append(dict(type=i, pos=_grid(item["position_mm"]), rotation=rot, size=dims))
    weighted = all(s.get("weight_g") for s in specs)
    masses = [s["weight_g"] if weighted else prod(s["size"]) for s in specs]
    metrics = _stats(box, original, specs, masses, weighted)
    winners: dict[str, tuple[tuple[float, ...], str, list[Row], Row]] = {}

    def consider(rows: list[Row], source: str) -> None:
        if not rows or validate(box, specs, rows) or not _load_ok(rows, specs, masses):
            return
        if rule.get("max_payload_g") and (not weighted or sum(masses) > rule["max_payload_g"]):
            return

        def allowed(candidate: list[Row]) -> bool:
            return limit is None or (
                weighted
                and all(
                    abs(v - box[d] / 2) <= limit * 100
                    for d, v in enumerate(mass_center(candidate, masses)[:2])
                )
            )

        # Rigid translation preserves all support, load and collision checks.
        centered = balance(box, rows, masses)
        if not allowed(centered):
            return
        info = _stats(box, centered, specs, masses, weighted)
        for mode in ("layered", "compact", "balanced", "floor"):
            rank = _rank(info, mode)
            if mode not in winners or rank < winners[mode][0]:
                if mode == "floor" and allowed(rows):
                    winners[mode] = (rank, source, rows, _stats(box, rows, specs, masses, weighted))
                else:
                    winners[mode] = (rank, source, centered, info)

    grouped = groups(specs)
    large = len(items) > 1000
    for policy in range(2 if large else (16 if seconds > 2 else 14)):
        if monotonic() >= deadline:
            break
        rows = build_layers(box, specs, grouped, policy, deadline)
        source = "maxrects_area" if policy % 2 else "maxrects_short"
        consider(rows, source)
        if rows and rows[-1]["pos"][2]:
            # Independently align each plane to the box center, retaining only
            # arrangements that still have full support after the move.
            planes: dict[int, list[Row]] = defaultdict(list)
            for row in rows:
                planes[row["pos"][2]].append(row)
            consider([p for plane in planes.values() for p in balance(box, plane, masses)], source)
    if monotonic() < deadline:
        consider([dict(r) for r in original], "original")
    if not large:
        for swap in (False, True):
            if monotonic() >= deadline:
                break
            consider(shelves(box, original, swap), "shelves")
        remaining = deadline - monotonic()
        if native and remaining > 0.05 and len(items) > 1:
            types = [dict(specs[g[0]], qty=len(g)) for g in grouped]
            try:
                status, placed = native(box, types, remaining)
            except (RuntimeError, ValueError, OverflowError):
                # A failed secondary search must not discard already verified candidates.
                status, placed = "UNKNOWN", []
            if status == "FEASIBLE":
                pools = [list(reversed(g)) for g in grouped]
                for row in placed:
                    row["type"] = pools[row["type"]].pop()
                consider(placed, "open_z")

    layouts: Row = {}
    for mode, (_, source, rows, info) in winners.items():
        output = []
        for step, r in enumerate(rows, 1):
            item = items[r["type"]]
            output.append(
                dict(
                    item,
                    step=step,
                    rotation=r["rotation"],
                    position_mm=[v / 100 for v in r["pos"]],
                    oriented_size_mm=[v / 100 for v in r["size"]],
                    supported_by=[items[rows[k]["type"]]["instance_id"] for k in r["supports"]]
                    or ["FLOOR"],
                )
            )
        layouts[mode] = dict(placements=output, metrics=info, layout_source=source)
    return dict(
        metrics={**bin_data["metrics"], **metrics},
        layouts=layouts,
        recommended_mode=min(
            (m for m in ("layered", "compact", "balanced") if m in winners),
            key=lambda m: _rank(winners[m][3], "smart"),
            default="original",
        ),
        layout_source=bin_data.get("engine", "original"),
    )
