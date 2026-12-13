"""Preview-only layouts for a fixed billable bin. Internal grid is 0.01 mm."""

from math import hypot, prod

from alds.domain.packing3d.geometry import Row, Size, oriented, validate


def _grid(values: list[float]) -> Size:
    return tuple(round(v * 100) for v in values)


def _center(rows: list[Row], masses: list[int]) -> list[float]:
    total = sum(masses)
    return [
        sum((r["pos"][d] + r["size"][d] / 2) * masses[r["type"]] for r in rows) / total
        for d in range(3)
    ]


def _balanced(box: Size, rows: list[Row], masses: list[int]) -> list[Row]:
    center = _center(rows, masses)
    shifts = []
    for d in (0, 1):
        low = -min(r["pos"][d] for r in rows)
        high = box[d] - max(r["pos"][d] + r["size"][d] for r in rows)
        shifts.append(max(low, min(high, round(box[d] / 2 - center[d]))))
    return [
        dict(r, pos=(r["pos"][0] + shifts[0], r["pos"][1] + shifts[1], r["pos"][2])) for r in rows
    ]


def _shelves(box: Size, pieces: list[Row], swap: bool) -> list[Row]:
    """Fill rows on the floor first. Each upper item rests on a single column."""
    a, b = (1, 0) if swap else (0, 1)
    pieces = sorted(pieces, key=lambda r: (-r["size"][b], -r["size"][a]))
    columns: list[Row] = []
    upper = []
    x = y = depth = 0
    for r in pieces:
        length, width, h = r["size"][a], r["size"][b], r["size"][2]
        if length > box[a] or width > box[b] or h > box[2]:
            return []
        wrap = x + length > box[a]
        if y + (depth if wrap else 0) + width > box[b]:
            upper.append(r)
            continue
        if wrap:
            x, y, depth = 0, y + depth, 0
        columns.append(dict(r, pos=(y, x, 0) if swap else (x, y, 0)))
        x += length
        depth = max(depth, width)
    placed = columns.copy()
    # Prefer low columns near the footprint center, alternating sides on ties.
    mid = [max(c["pos"][d] + c["size"][d] for c in columns) / 2 for d in (0, 1)]
    drift = [0.0, 0.0]
    for r in upper:
        length, w, h = r["size"]
        options = []
        for j, c in enumerate(columns):
            x, y, z = c["pos"]
            cl, cw, ch = c["size"]
            if cl < length or cw < w or z + ch + h > box[2]:
                continue
            px, py = x + (cl - length) // 2, y + (cw - w) // 2
            dx, dy = px + length / 2 - mid[0], py + w / 2 - mid[1]
            options.append((z + ch, (dx + drift[0]) ** 2 + (dy + drift[1]) ** 2, j, px, py, dx, dy))
        if not options:
            return []
        height, _, index, px, py, dx, dy = min(options)
        drift[0] += dx
        drift[1] += dy
        columns[index] = dict(r, pos=(px, py, height))
        placed.append(columns[index])
    return placed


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
        center = _center(rows, masses)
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
            abs(v - box[d] / 2) <= limit * 100 for d, v in enumerate(_center(rows, masses)[:2])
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
            rows = _shelves(box, pieces, swap)
            if not rows or validate(box, specs, rows) or not _load_ok(rows, specs, masses):
                continue
            if not allowed(rows):
                rows = _balanced(box, rows, masses)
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
    centered = _balanced(box, best, masses)
    if centered != best:
        save("balanced", centered)
    return result
