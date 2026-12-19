"""Geometric indicators for verified vertical columns, not a transport simulation."""

from collections import defaultdict

from alds.domain.packing3d.geometry import Row, Size


def lateral_metrics(box: Size, rows: list[Row]) -> Row:
    # validate() requires contiguous aligned footprints. Match opposite column
    # edges with a linear sweep per plane instead of testing every pair of items.
    tops: dict[tuple[int, int], int] = {}
    floor = []
    for r in rows:
        x, y, z = r["pos"]
        if not z:
            floor.append(r)
        tops[x, y] = max(tops.get((x, y), 0), z + r["size"][2])

    adjacent_height: dict[tuple[int, int], int] = defaultdict(int)
    contact = area = step = 0
    clearance = []
    for axis in (0, 1):
        edges: dict[tuple[int, int], list[tuple[int, int, tuple[int, int]]]] = defaultdict(list)
        lo, hi = box[axis], 0
        for r in floor:
            key = r["pos"][:2]
            a, b = key[axis], key[1 - axis]
            end = a + r["size"][axis]
            width = r["size"][1 - axis]
            face = width * tops[key]
            area += 2 * face
            lo, hi = min(lo, a), max(hi, end)
            for side, pos in enumerate((a, end)):
                if pos in (0, box[axis]):
                    contact += face
                else:
                    edges[pos, side].append((b, b + width, key))
        clearance.append((box[axis] - hi + lo) / 100)
        for (pos, side), left in edges.items():
            if side:
                continue
            right = sorted(edges.get((pos, 1), []))
            j = 0
            for start, end, key in sorted(left):
                while j < len(right) and right[j][1] <= start:
                    j += 1
                k = j
                while k < len(right) and right[k][0] < end:
                    a, b, other = right[k]
                    width = min(end, b) - max(start, a)
                    contact += 2 * width * min(tops[key], tops[other])
                    step = max(step, abs(tops[key] - tops[other]))
                    adjacent_height[key] = max(adjacent_height[key], tops[other])
                    adjacent_height[other] = max(adjacent_height[other], tops[key])
                    k += 1
    isolated = sum(1 for r in rows if r["pos"][2] and r["pos"][2] >= adjacent_height[r["pos"][:2]])
    return dict(
        isolated_upper_count=isolated,
        side_contact_ratio=contact / area if area else 0,
        lateral_clearance_mm=max(clearance),
        adjacent_step_mm=step / 100,
    )


def stability_rank(metrics: Row, utilization: float = 0) -> tuple[float, ...]:
    """Lower is preferable. Ties retain the original layout."""
    return (
        metrics["isolated_upper_count"],
        metrics["height_mm"],
        -metrics["floor_count"] if utilization <= 0.35 else metrics["center_height_mm"],
        metrics["center_height_mm"] if utilization <= 0.35 else -metrics["side_contact_ratio"],
        metrics["adjacent_step_mm"],
        metrics["column_height_spread_mm"],
        metrics["uneven_heights"],
        metrics["layer_inset"],
        -metrics["compactness"],
        sum(layer["regions"] for layer in metrics["layers"]),
        metrics["rotation_changes"],
        metrics["offset_mm"],
    )


def search_depth(metrics: Row, utilization: float, lower_mm: float, complex_load: bool) -> int:
    """Highest useful follow-up stage. The height bound alone cannot prove a fit."""
    height = metrics["height_mm"]
    if metrics["isolated_upper_count"]:
        return 2
    if height <= lower_mm or metrics["max_stack_layers"] == 1:
        return 0
    gap = (height - lower_mm) / height
    step = metrics["adjacent_step_mm"] / height
    if step >= 0.5 and gap >= 0.3:
        return 2
    # Roomier cartons justify exploring smaller improvements. Tight cartons
    # with no isolated items only benefit when there is a substantial step.
    if utilization <= 0.35:
        return int(gap >= 0.15 or step >= 0.25)
    if utilization <= 0.60:
        return int(gap >= 0.25 or step >= 0.35)
    if utilization <= 0.80:
        return int(complex_load and (gap >= 0.35 or step >= 0.4))
    return 0
