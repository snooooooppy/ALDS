"""Group identical item specifications and summarize layers of a verified layout."""

from collections import Counter, defaultdict
from typing import Literal

from alds.domain.packing3d.geometry import Row

RotationCode = Literal["XYZ", "YXZ", "XZY", "ZXY", "YZX", "ZYX"]
UPRIGHT: tuple[RotationCode, ...] = ("XYZ", "YXZ")
DEFAULT_ROTATIONS: tuple[RotationCode, ...] = (*UPRIGHT, "XZY", "ZXY")
ROTATIONS = (*DEFAULT_ROTATIONS, "YZX", "ZYX")


def groups(specs: list[Row]) -> list[list[int]]:
    by_product: dict[tuple[object, ...], list[int]] = defaultdict(list)
    for i, s in enumerate(specs):
        by_product[s["sap_code"], s["size"], tuple(s["rotations"])].append(i)
    return list(by_product.values())


def region_counts(rows: list[Row], specs: list[Row]) -> tuple[int, int]:
    """Count edge-connected SKU regions and single-item regions in one plane."""
    parent = list(range(len(rows)))

    def root(i: int) -> int:
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edges: dict[tuple[str, int, int, int], list[tuple[int, int, int]]] = defaultdict(list)
    for i, r in enumerate(rows):
        for axis in (0, 1):
            a, b = r["pos"][axis], r["pos"][1 - axis]
            for side in (0, 1):
                edges[specs[r["type"]]["sap_code"], axis, a + side * r["size"][axis], side].append(
                    (b, b + r["size"][1 - axis], i)
                )
    for (sku, d, pos, side), left in edges.items():
        if side:
            continue
        right = sorted(edges.get((sku, d, pos, 1), []))
        j = 0
        for a, b, i in sorted(left):
            while j < len(right) and right[j][1] <= a:
                j += 1
            k = j
            while k < len(right) and right[k][0] < b:
                parent[root(i)] = root(right[k][2])
                k += 1
    sizes = Counter(root(i) for i in range(len(rows)))
    return len(sizes), sum(n == 1 for n in sizes.values())


def regions(rows: list[Row], specs: list[Row]) -> int:
    """Count edge-connected SKU regions within one horizontal layer."""
    return region_counts(rows, specs)[0]
