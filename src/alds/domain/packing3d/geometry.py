"""Exact integer geometry. Each unit is 0.01 mm."""

from collections import Counter, defaultdict
from math import prod
from typing import Any

Row = dict[str, Any]
Size = tuple[int, ...]


def oriented(size: Size, rotation: str) -> Size:
    return tuple(size["XYZ".index(axis)] for axis in rotation)


def fits(size: Size, box: Size) -> bool:
    return all(a <= b for a, b in zip(size, box, strict=True))


def validate(size: Size, items: list[Row], placed: list[Row]) -> str | None:
    """Sort bottom-up. Prior boxes all end below the vertical insertion path
    wherever their footprints intersect. Require full bottom support."""
    if Counter(r["type"] for r in placed) != Counter({i: r["qty"] for i, r in enumerate(items)}):
        return "件数不符"
    placed.sort(key=lambda r: (r["pos"][2], r["pos"][1], r["pos"][0]))
    # Spatial hash limits pair tests to neighbouring footprints.
    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    step = max(1, max(size[:2]) // 32)
    for j, r in enumerate(placed):
        spec = items[r["type"]]
        if r["rotation"] not in spec["rotations"]:
            return "方向不允许"
        x, y, z = r["pos"]
        length, w, h = r["size"] = oriented(spec["size"], r["rotation"])
        if min(x, y, z) < 0 or not fits((x + length, y + w, z + h), size):
            return "超出箱体"
        keys = [
            (u, v)
            for u in range(x // step, (x + length - 1) // step + 1)
            for v in range(y // step, (y + w - 1) // step + 1)
        ]
        area = 0
        supports = []
        layers = 1
        for k in sorted({idx for key in keys for idx in cells[key]}):
            a = placed[k]
            ax, ay, az = a["pos"]
            al, aw, ah = a["size"]
            dx = min(x + length, ax + al) - max(x, ax)
            dy = min(y + w, ay + aw) - max(y, ay)
            if dx <= 0 or dy <= 0:
                continue
            if az + ah > z:
                return "货物重叠"
            if az + ah == z:
                supports.append(k)
                area += dx * dy
                layers = max(layers, a["layer"] + 1)
        if z and area != length * w:
            return "底面支撑不足"
        if spec.get("max_layers") and layers > spec["max_layers"]:
            return "超过允许层数"
        r.update(layer=layers, supports=supports)
        for key in keys:
            cells[key].append(j)
    return None


def load_ok(rows: list[Row], specs: list[Row], masses: list[int]) -> bool:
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


def metrics(size: Size, placed: list[Row], alpha: float) -> Row:
    volume = sum(prod(r["size"]) for r in placed)
    util = volume / prod(size)
    return dict(
        packed_count=len(placed),
        packed_volume_l=volume / 1e12,
        geometric_utilization=util,
        effective_utilization=util / alpha,
    )


def mass_center(rows: list[Row], masses: list[int]) -> list[float]:
    total = sum(masses[r["type"]] for r in rows)
    return [
        sum((r["pos"][d] + r["size"][d] / 2) * masses[r["type"]] for r in rows) / total
        for d in range(3)
    ]


def balance(box: Size, rows: list[Row], masses: list[int]) -> list[Row]:
    center = mass_center(rows, masses)
    shifts = []
    for d in (0, 1):
        low = -min(r["pos"][d] for r in rows)
        high = box[d] - max(r["pos"][d] + r["size"][d] for r in rows)
        shifts.append(max(low, min(high, round(box[d] / 2 - center[d]))))
    return [
        dict(r, pos=(r["pos"][0] + shifts[0], r["pos"][1] + shifts[1], r["pos"][2])) for r in rows
    ]


def shelves(box: Size, pieces: list[Row], swap: bool) -> list[Row]:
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
