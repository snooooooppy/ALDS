"""Preview-only layouts for a fixed billable bin. Internal grid is 0.01 mm."""

from math import hypot, prod

from alds.domain.packing3d.geometry import (
    Row,
    Size,
    balance,
    mass_center,
    oriented,
    shelves,
    validate,
)


def _grid(values: list[float]) -> Size:
    return tuple(round(v * 100) for v in values)


def _load_ok(rows: list[Row], specs: list[Row], masses: list[int]) -> bool:
    above = [0] * len(rows)
    for i in reversed(range(len(rows))):
        r = rows[i]
        limit = specs[r["type"]].get("max_above_g")
        if limit is not None and above[i] > limit:
            return False
        if r["supports"]:
            if len(r["supports"]) != 1:
                return False
            above[r["supports"][0]] += above[i] + masses[r["type"]]
    return True


def preview_layouts(bin_data: Row, supplier: str, rules: Row) -> Row:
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
    specs = []
    original = []
    for i, item in enumerate(items):
        rot = item["rotation"]
        dims = _grid(item["oriented_size_mm"])
        spec = rules.get("products", {}).get(item["sap_code"], {})
        specs.append(
            dict(
                size=tuple(dims[rot.index(axis)] for axis in "XYZ"),
                qty=1,
                **{"rotations": ["XYZ"], **spec},
            )
        )
        original.append(dict(type=i, pos=_grid(item["position_mm"]), rotation=rot, size=dims))
    weighted = all(s.get("weight_g") for s in specs)
    masses = [s["weight_g"] if weighted else prod(s["size"]) for s in specs]

    def stats(rows: list[Row]) -> Row:
        base = [r for r in rows if r["pos"][2] == 0]
        center = mass_center(rows, masses)
        offset = [abs(center[d] - box[d] / 2) / 100 for d in (0, 1)]
        return dict(
            floor_count=len(base),
            floor_ratio=sum(r["size"][0] * r["size"][1] for r in base) / (box[0] * box[1]),
            height_mm=max(r["pos"][2] + r["size"][2] for r in rows) / 100,
            offset_mm=hypot(*offset),
            center_height_mm=center[2] / 100,
            **({"center_of_gravity_mm": [v / 100 for v in center]} if weighted else {}),
        )

    def allowed(rows: list[Row]) -> bool:
        return limit is None or all(
            abs(v - box[d] / 2) <= limit * 100 for d, v in enumerate(mass_center(rows, masses)[:2])
        )

    def score(rows: list[Row]) -> tuple[float, ...]:
        m = stats(rows)
        return (
            -m["floor_count"],
            -m["floor_ratio"],
            m["height_mm"],
            m["center_height_mm"],
            m["offset_mm"],
        )

    info = stats(original)
    layouts: Row = {}
    result = dict(metrics={**bin_data["metrics"], **info}, layouts=layouts)
    # Bound interactive search and response size; the verified layout stays available.
    if len(items) > 1000:
        return result
    best = original
    candidates = [original]
    if len({(s["size"], tuple(s["rotations"])) for s in specs}) == 1:
        for rotation in dict.fromkeys(specs[0]["rotations"]):
            if all(r["rotation"] == rotation for r in original):
                continue
            candidates.append(
                [
                    dict(r, rotation=rotation, size=oriented(specs[0]["size"], rotation))
                    for r in original
                ]
            )
    for pieces in candidates:
        for swap in (False, True):
            rows = shelves(box, pieces, swap)
            if not rows or validate(box, specs, rows) or not _load_ok(rows, specs, masses):
                continue
            if not allowed(rows):
                rows = balance(box, rows, masses)
            if allowed(rows) and score(rows) < score(best):
                best = rows

    def save(name: str, rows: list[Row]) -> None:
        if not allowed(rows) or all(
            r["pos"] == original[r["type"]]["pos"]
            and r["rotation"] == original[r["type"]]["rotation"]
            for r in rows
        ):
            return
        # Translation preserves native support relations, including multi-column loads.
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
                    supported_by=(
                        [items[rows[k]["type"]]["instance_id"] for k in r["supports"]] or ["FLOOR"]
                    )
                    if "supports" in r
                    else item["supported_by"],
                )
            )
        layouts[name] = dict(placements=output, metrics=stats(rows))

    save("floor", best)
    centered = balance(box, best, masses)
    if centered != best:
        save("balanced", centered)
    return result
