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


def metrics(size: Size, placed: list[Row], alpha: float) -> Row:
    volume = sum(prod(r["size"]) for r in placed)
    util = volume / prod(size)
    return dict(
        packed_count=len(placed),
        packed_volume_l=volume / 1e12,
        geometric_utilization=util,
        effective_utilization=util / alpha,
    )
