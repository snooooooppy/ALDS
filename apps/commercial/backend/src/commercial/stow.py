"""Commercial shelf and column construction with independent shared geometry checks."""

from dataclasses import dataclass, field, replace
from math import prod
from typing import Any

from alds_packing.geometry import Size, fits, oriented, validate

from .catalog import Row, require


def dimensions(row: Row, prefix: str = "") -> Size:
    return tuple(int(row[prefix + axis + "mm"]) for axis in "长宽高")


@dataclass
class Unit:
    name: str
    group: str
    size: Size
    weight: int
    row: int
    sku: str
    rotations: tuple[str, ...] = ("XYZ", "YXZ")
    layers: int = 1
    accepts: str = ""
    children: list["Unit"] = field(default_factory=list)
    inner: Size = ()
    pos: Size = (0, 0, 0)
    rotation: str = "XYZ"

    def scene(self) -> dict[str, Any]:
        return dict(
            instance_id=self.name,
            group=self.group,
            weight_g=self.weight,
            oriented_size_mm=oriented(self.size, self.rotation),
            position_mm=self.pos,
            rotation=self.rotation,
            line=self.row,
            inner_size_mm=self.inner,
            placements=[u.scene() for u in self.children],
        )


def compatible(base: Unit, top: Unit) -> bool:
    return (base.accepts == "同品" and base.sku == top.sku) or (
        base.accepts not in ("", "禁止", "同品") and top.sku in base.accepts.split(",")
    )


def verify(space: Size, units: list[Unit], limit: int) -> None:
    require(sum(u.weight for u in units) <= limit, "装载超重")
    specs = [dict(qty=1, size=u.size, rotations=u.rotations, max_layers=u.layers) for u in units]
    placed: list[dict[str, Any]] = [
        dict(type=i, pos=u.pos, rotation=u.rotation) for i, u in enumerate(units)
    ]
    error = validate(space, specs, placed)
    require(not error, f"装载校验失败 {error}")
    for r in placed:
        child = units[r["type"]]
        limit_layers = child.layers
        node = r
        while node["supports"]:
            parent = placed[node["supports"][0]]
            base = units[parent["type"]]
            require(compatible(base, units[node["type"]]), "上下物料不兼容")
            limit_layers = min(limit_layers, base.layers)
            node = parent
        require(r["layer"] <= limit_layers, "超过堆叠层数")


def fill(space: Size, limit: int, units: list[Unit]) -> list[list[Unit]]:
    """Place on aligned supporting columns first, then on a new floor footprint."""
    bins: list[list[Unit]] = []
    x = y = width = weight = 0
    tops: list[tuple[Unit, int, int, Size, int, int, int]] = []
    for u in sorted(units, key=lambda x: -prod(x.size)):
        options = [
            (oriented(u.size, r), r) for r in u.rotations if fits(oriented(u.size, r), space)
        ]
        require(options and u.weight <= limit, f"{u.name} 尺寸或重量超过单件装载能力")
        if not bins or weight + u.weight > limit:
            new = True
        else:
            new = False
            for j, (base, x0, y0, foot, z, depth, cap) in enumerate(tops):
                if depth >= min(cap, u.layers) or not compatible(base, u):
                    continue
                choice = next(
                    ((s, r) for s, r in options if s[:2] == foot and z + s[2] <= space[2]), None
                )
                if choice:
                    s, u.rotation = choice
                    u.pos = (x0, y0, z)
                    tops[j] = (u, x0, y0, foot, z + s[2], depth + 1, min(cap, u.layers))
                    break
            else:
                choice = next(
                    ((s, r) for s, r in options if x + s[0] <= space[0] and y + s[1] <= space[1]),
                    None,
                )
                if not choice:
                    x, y, width = 0, y + width, 0
                    choice = next(((s, r) for s, r in options if y + s[1] <= space[1]), None)
                new = choice is None
                if choice:
                    s, u.rotation = choice
                    u.pos = (x, y, 0)
                    tops.append((u, x, y, s[:2], s[2], 1, u.layers))
                    x += s[0]
                    width = max(width, s[1])
        if new:
            bins.append([])
            s, u.rotation = options[0]
            x, y, width, weight = s[0], 0, s[1], 0
            u.pos = (0, 0, 0)
            tops = [(u, 0, 0, s[:2], s[2], 1, u.layers)]
        bins[-1].append(u)
        weight += u.weight
    for group in bins:
        verify(space, group, limit)
    return bins


def palletize(units: list[Unit], pallet: Row) -> list[Unit]:
    base = int(pallet["底高mm"])
    space = (int(pallet["长mm"]), int(pallet["宽mm"]), int(pallet["限高mm"]) - base)
    pallets = []
    for b in fill(space, int(pallet["载重g"]), [replace(u) for u in units]):
        height = max(u.pos[2] + oriented(u.size, u.rotation)[2] for u in b)
        pallets.append(
            Unit(
                "托-" + b[0].name,
                "、".join(dict.fromkeys(u.group for u in b)),
                (*space[:2], base + height),
                int(pallet["自重g"]) + sum(u.weight for u in b),
                b[0].row,
                pallet["托盘编码"],
                children=b,
                inner=(*space[:2], height),
            )
        )
    return pallets


def floor(vehicle: Row, pallets: list[Unit]) -> list[Unit] | None:
    """Try parallel strips with both pallet orientations along either vehicle axis."""
    space = dimensions(vehicle, "内")
    n = len(pallets)
    if (
        n > int(vehicle["托位"])
        or sum(u.weight for u in pallets) > int(vehicle["载重g"])
        or max(u.size[2] for u in pallets) > space[2]
    ):
        return None
    for axis in (0, 1):
        length, width = space[axis], space[1 - axis]
        a, b = pallets[0].size[axis], pallets[0].size[1 - axis]
        for rows in range(min(width // b, n), -1, -1):
            extra = (width - rows * b) // a
            if rows * (length // a) + extra * (length // b) < n:
                continue
            out: list[Unit] = []
            for count, length_step, w, start, rot in [
                (rows, a, b, 0, "XYZ"),
                (extra, b, a, rows * b, "YXZ"),
            ]:
                if length_step > length:
                    continue
                for j in range(count):
                    for i in range(length // length_step):
                        x, y = i * length_step, start + j * w
                        pos = (y, x, 0) if axis else (x, y, 0)
                        out.append(replace(pallets[len(out)], pos=pos, rotation=rot))
                        if len(out) == n:
                            verify(space, out, int(vehicle["载重g"]))
                            return out
    return None
