"""Exact integer geometry. Each unit is 0.01 mm."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from fractions import Fraction
from math import prod
from typing import Any, NamedTuple

Row = dict[str, Any]
Size = tuple[int, ...]


class StackProfile(NamedTuple):
    height: int
    spread: int
    center_height: Fraction

    def metrics_mm(self) -> Row:
        return dict(
            height_mm=self.height / 100,
            column_height_spread_mm=self.spread / 100,
            center_height_mm=float(self.center_height / 100),
        )


def stack_profile(columns: Iterable[tuple[int, int, int, int, int]]) -> StackProfile:
    """Measure (x, y, z, height, mass) in a common unit, ignoring unused floor space."""
    tops: dict[tuple[int, int], int] = {}
    total = moment = 0
    for x, y, z, height, mass in columns:
        tops[x, y] = max(tops.get((x, y), 0), z + height)
        total += mass
        moment += (2 * z + height) * mass
    highest = max(tops.values())
    return StackProfile(highest, highest - min(tops.values()), Fraction(moment, 2 * total))


def placement_profile(rows: list[Row], masses: list[int]) -> StackProfile:
    return stack_profile(
        (r["pos"][0], r["pos"][1], r["pos"][2], r["size"][2], masses[r["type"]]) for r in rows
    )


def oriented(size: Size, rotation: str) -> Size:
    return tuple(size["XYZ".index(axis)] for axis in rotation)


def fits(size: Size, box: Size) -> bool:
    return all(a <= b for a, b in zip(size, box, strict=True))


def validate(size: Size, items: list[Row], placed: list[Row]) -> str | None:
    """Verify upright insertion through an open top in z, y, x playback order.

    Each earlier item with an intersecting footprint must end at or below the
    current base. That also proves the entire vertical sweep is unobstructed.
    """
    if Counter(r["type"] for r in placed) != Counter({i: r["qty"] for i, r in enumerate(items)}):
        return "件数不符"
    placed.sort(key=lambda r: (r["pos"][2], r["pos"][1], r["pos"][0]))
    # Valid columns are continuous with a fixed, disjoint footprint. Index
    # each floor footprint once and only compare against its current top.
    cells: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    tops: dict[tuple[int, int], int] = {}
    step = max(1, max(size[:2]) // 32)
    for j, r in enumerate(placed):
        spec = items[r["type"]]
        if r["rotation"] not in spec["rotations"]:
            return "方向不允许"
        sap = spec["sap_code"]
        x, y, z = r["pos"]
        length, w, h = r["size"] = oriented(spec["size"], r["rotation"])
        if min(x, y, z) < 0 or not fits((x + length, y + w, z + h), size):
            return "超出箱体"
        top = tops.get((x, y))
        if z and top is not None and placed[top]["size"][:2] == (length, w):
            neighbors = [top]
        else:
            # Check new floor footprints and diagnose shifted or bridging boxes.
            keys = [
                (u, v)
                for u in range(x // step, (x + length - 1) // step + 1)
                for v in range(y // step, (y + w - 1) // step + 1)
            ]
            neighbors = sorted({tops[origin] for key in keys for origin in cells[key]})
            if not z:
                for key in keys:
                    cells[key].append((x, y))
        area = 0
        supports = []
        layers = 1
        for k in neighbors:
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
        if z:
            if len(supports) != 1:
                return "禁止跨盒支撑"
            below = placed[supports[0]]
            if items[below["type"]]["sap_code"] != sap:
                return "禁止不同产品叠放"
            if below["pos"][:2] != r["pos"][:2] or below["size"][:2] != r["size"][:2]:
                return "上下包装未对齐"
        if spec.get("max_layers") and layers > spec["max_layers"]:
            return "超过允许层数"
        r.update(layer=layers, supports=supports)
        tops[x, y] = j
    return None


def box_requires_weight(rule: Row) -> bool:
    return rule.get("max_payload_g") is not None or rule.get("max_offset_mm") is not None


def load_ok(rows: list[Row], specs: list[Row], masses: list[int]) -> bool:
    # Each verified column transfers its cumulative load to one item below.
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


def within_offset(box: Size, rows: list[Row], masses: list[int], limit_mm: int) -> bool:
    return all(
        abs(v - box[d] / 2) <= limit_mm * 100 for d, v in enumerate(mass_center(rows, masses)[:2])
    )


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
