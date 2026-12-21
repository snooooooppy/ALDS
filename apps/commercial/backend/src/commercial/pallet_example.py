"""Synthetic floor-only loads for checking the shared viewer, not dispatch decisions."""

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from alds_packing.geometry import Row, Size, validate
from alds_packing.packvium_adapter import pack_containers


@dataclass(frozen=True)
class Pallet:
    uid: str
    order: str
    size_mm: Size
    weight_g: int


TRUCK = (4200, 2100, 2200)
PAYLOAD = 2000000
PALLETS = [
    Pallet(f"PL-{i + 1:02}", order, (1200, 1000, h), kg * 1000)
    for i, (order, h, kg) in enumerate(
        [
            ("A01", 1450, 320),
            ("A01", 1050, 250),
            ("A02", 1350, 260),
            ("A03", 1150, 210),
            ("A03", 1600, 310),
            ("A03", 1250, 250),
        ]
    )
]


def units(size: Size) -> Size:
    if len(size) != 3 or any(type(x) is not int or x <= 0 for x in size):
        raise ValueError("尺寸须为正整数毫米")
    return tuple(x * 100 for x in size)


def specs(pallets: list[Pallet]) -> list[Row]:
    return [
        dict(
            tag=p.uid,
            qty=1,
            size=units(p.size_mm),
            weight_g=p.weight_g,
            rotations=("XYZ", "YXZ"),
            max_layers=1,
        )
        for p in pallets
    ]


def checked_scene(pallets: list[Pallet], placements: list[Row]) -> Row:
    if (
        not pallets
        or len({p.uid for p in pallets}) != len(pallets)
        or any(not p.uid for p in pallets)
    ):
        raise ValueError("托盘编号缺失或重复")
    if any(p.weight_g <= 0 for p in pallets) or sum(p.weight_g for p in pallets) > PAYLOAD:
        raise ValueError("载重不符")
    if any(r["pos"][2] != 0 for r in placements):
        raise ValueError("托盘必须落地")
    rows = [dict(r) for r in placements]
    error = validate(units(TRUCK), specs(pallets), rows)
    if error:
        raise ValueError(error)
    return dict(
        inner_size_mm=TRUCK,
        metrics={},
        placements=[
            dict(
                instance_id=p.uid,
                group=p.order,
                weight_g=p.weight_g,
                position_mm=[x / 100 for x in r["pos"]],
                oriented_size_mm=[x / 100 for x in r["size"]],
                rotation=r["rotation"],
            )
            for r in rows
            for p in [pallets[r["type"]]]
        ],
    )


def solve_example(seconds: float = 2) -> Row:
    box = dict(
        box_type="truck", size=units(TRUCK), quantity=1, limits={}, rule={"max_payload_g": PAYLOAD}
    )
    status, packed, _ = pack_containers(
        [box], specs(PALLETS), seconds, alpha=Decimal(1), max_containers=1, fixed=True
    )
    if status != "FEASIBLE" or len(packed) != 1:
        raise RuntimeError(f"示例未生成，求解状态 {status}")
    return checked_scene(PALLETS, packed[0][1])


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[3] / "web/src/examples/pallets.json"
    out.write_text(json.dumps(solve_example(), indent=2) + "\n", encoding="utf-8")
