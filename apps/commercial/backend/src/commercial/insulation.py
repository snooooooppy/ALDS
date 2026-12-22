"""Pack off-temperature cartons within one Site and original order."""

from collections import defaultdict
from dataclasses import replace
from decimal import Decimal

from fastapi import HTTPException

from .catalog import Catalog, Row, require
from .stow import Unit, dimensions, fill, floor, palletize


def prepare_order(
    cartons: list[Unit], lines: list[Row], catalog: Catalog, truck_zone: str, pallet: Row
) -> list[Unit]:
    # The caller has already isolated (Site, original order). Keep first-seen
    # group order, and never infer a shared lot from missing legacy values.
    groups: dict[tuple[str, str, str | int], list[Unit]] = defaultdict(list)
    for carton in cartons:
        line = lines[carton.row - 1]
        zone = line["温区"]
        lot = line.get("批号", "").strip()
        # An integer line index cannot collide with a string lot code.
        partition = lot if lot and zone != truck_zone else carton.row
        groups[zone, carton.sku, partition].append(carton)
    result: list[Unit] = []
    for (zone, _, _), group in groups.items():
        if zone == truck_zone:
            result.extend(group)
        else:
            result.extend(insulated(group, catalog, zone, truck_zone, pallet))
    return result


def insulated(
    cartons: list[Unit], catalog: Catalog, zone: str, truck_zone: str, pallet: Row
) -> list[Unit]:
    candidates = []
    vehicles = [v for v in catalog["车辆"] if v["温区"] == truck_zone]
    for box in catalog["温控箱"]:
        if (
            box["温区"] != zone
            or box.get("适用车温区") != truck_zone
            or box.get("随车占位") != "单层上托"
            or not box.get("随车单价元")
        ):
            continue
        inner = dimensions(box, "内")
        # A sealed container cannot be divided between pallets.
        payload = min(int(box["载重g"]), int(pallet["载重g"]) - int(box["自重g"]))
        try:
            bins = fill(inner, payload, [replace(u) for u in cartons])
            units = [
                Unit(
                    f"{box['箱型']} · {b[0].name}",
                    b[0].group,
                    dimensions(box),
                    int(box["自重g"]) + sum(u.weight for u in b),
                    b[0].row,
                    box["箱型"],
                    children=b,
                    inner=inner,
                )
                for b in bins
            ]
            trial = palletize(units, pallet)
            if not all(any(floor(v, [u]) for v in vehicles) for u in trial):
                continue
        except HTTPException:
            continue
        candidates.append((Decimal(box["随车单价元"]) * len(units), units))
    require(
        candidates,
        f"{zone} → {truck_zone} 无可用随车箱，请核对内外尺寸、载重、适用车温区、单层上托和单价",
    )
    return min(candidates, key=lambda x: (x[0], len(x[1])))[1]
