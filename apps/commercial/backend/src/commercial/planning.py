"""P6. Construct feasible whole-order routes from an immutable batch snapshot."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, replace
from decimal import Decimal
from math import prod

from fastapi import HTTPException
from pydantic import BaseModel, Field

from alds_packing.geometry import fits, oriented

from .catalog import Catalog, Row, require
from .stow import Unit, dimensions, fill, floor


class Options(BaseModel):
    pallet: str
    zone: str
    multi_supplier: bool = False
    mix: bool = True
    approved: list[int] = Field(default_factory=list)


def insulated(
    cartons: list[Unit], catalog: Catalog, zone: str, truck_zone: str, pallet: Row
) -> list[Unit]:
    candidates = []
    for box in catalog["温控箱"]:
        if (
            box["温区"] != zone
            or box.get("适用车温区") != truck_zone
            or box.get("随车占位") != "单层上托"
            or not box.get("随车单价元")
        ):
            continue
        inner = dimensions(box, "内")
        try:
            bins = fill(inner, int(box["载重g"]), [replace(u) for u in cartons])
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
            vehicles = [v for v in catalog["车辆"] if v["温区"] == truck_zone]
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


@dataclass
class Order:
    line: Row
    units: list[Unit]
    pallets: list[Unit]


def exceeds(order: Order, p: Row, vehicles: list[Row]) -> bool:
    # Necessary bounds only. A failed heuristic is never proof of infeasibility.
    units = order.units
    # Insulation box selection is heuristic. Only the raw contents provide
    # invariant mass/volume bounds across other possible box combinations.
    raw = [item for u in units for item in (u.children or [u])]
    weight = sum(u.weight for u in raw)
    area = int(p["长mm"]) * int(p["宽mm"])
    height = int(p["限高mm"]) - int(p["底高mm"])
    volume = sum(prod(u.size) for u in raw)
    footprints = [min(prod(oriented(u.size, r)[:2]) for r in u.rotations) for u in units]
    layers = min(
        max(u.layers for u in units),
        height // min(oriented(u.size, r)[2] for u in units for r in u.rotations),
    )
    capacity = (area // min(footprints)) * layers

    def ceil(a: int, b: int) -> int:
        return (a + b - 1) // b

    lower = max(
        ceil(volume, area * height),
        ceil(weight, int(p["载重g"])),
        ceil(len(units), capacity) if not any(u.children for u in units) else 0,
    )
    for v in vehicles:
        x, y, z = dimensions(v, "内")
        if (
            min(int(v["托位"]), x * y // area) >= lower
            and int(v["载重g"]) >= weight + lower * int(p["自重g"])
            and any(
                fits(oriented(order.pallets[0].size[:2] + (1,), r), (x, y, z))
                for r in ("XYZ", "YXZ")
            )
        ):
            return False
    return True


def orders_for(
    batch: dict, p: Row, vehicles: list[Row], opts: Options
) -> tuple[list[Order], list[dict]]:
    catalog = batch["catalog"]
    products = {r["物料编码"]: r for r in catalog["产品"]}
    orders: dict[tuple[str, str], list[Unit]] = defaultdict(list)
    lines = batch["lines"]
    require(sum(int(r["数量"]) for r in lines) <= 5000, "单次试算最多 5000 箱，请分批处理")
    for i, r in enumerate(lines, 1):
        sku = r["物料编码"]
        product = products[sku]
        key = r["Site"], r["原单号"]
        units = [
            Unit(
                f"L{i}-{j + 1}",
                "/".join(key),
                dimensions(product),
                int(product["毛重g"]),
                i,
                sku,
                tuple(product["朝向"].split(",")),
                int(product["最大层数"]),
                product["可承载物料"],
            )
            for j in range(int(r["数量"]))
        ]
        if r["温区"] != opts.zone:
            units = insulated(units, catalog, r["温区"], opts.zone, p)
        orders[key].extend(units)
    out = []
    splits = []
    for units in orders.values():
        pallets = palletize(units, p)
        line = lines[units[0].row - 1]
        order = Order(line, units, pallets)
        if any(floor(v, pallets) for v in vehicles):
            out.append(order)
            continue
        require(
            all(any(floor(v, [u]) for v in vehicles) for u in pallets),
            f"{units[0].group} 单托无法装车，请调整组托或车型",
        )
        require(
            exceeds(order, p, vehicles),
            f"{units[0].group} 未求得整单摆位，无法证明超限，请调整托盘或车型",
        )
        splits.append(dict(line=units[0].row, order=units[0].group, count=len(pallets)))
        out.extend(Order(line, [], [u]) for u in pallets)
    return out, splits


def loads(orders: list[Order], pallet: Row, mix: bool) -> list[list[Unit]]:
    separate = [u for o in orders for u in o.pallets]
    variants = [separate]
    if mix:
        by_stop: dict[tuple[str, str], list[Unit]] = defaultdict(list)
        for order in orders:
            by_stop[order.line["Site"], order.line["收货点"]].extend(order.units)
        if len(by_stop) < len(orders) and all(o.units for o in orders):
            combined = [u for group in by_stop.values() for u in palletize(group, pallet)]
            variants.append(combined)
    return variants


def rate(
    catalog: Catalog, orders: list[Order], vehicle: Row, carrier: str, placed: list[Unit]
) -> dict:
    row = orders[0].line
    cities = sorted({o.line["城市"] for o in orders})
    stops = sorted({o.line["收货点"] for o in orders})
    boxes = Counter(u.sku for p in placed for u in p.children if u.children)
    fees = sum(
        (
            Decimal(b["随车单价元"]) * boxes[b["箱型"]]
            for b in catalog["温控箱"]
            if b["箱型"] in boxes
        ),
        Decimal(0),
    )
    quotes = []
    for q in catalog["报价"]:
        if (
            q["方式"] != "冷链车"
            or q["规格"] != vehicle["车型"]
            or (carrier and carrier != q["供应商"])
            or any(q[k] != row[k] for k in ("物理仓", "省份"))
            or {s.strip() for s in q["城市组合"].replace("，", ",").split(",")} != set(cities)
            or (len(stops) > 1 and not q["加点费元"])
        ):
            continue
        extra = Decimal(q["加点费元"] or "0") * (len(stops) - 1)
        surcharge = Decimal(q.get("附加费元") or "0")
        cost = Decimal(q["基价元"]) + extra + surcharge + fees
        quotes.append(
            dict(
                carrier=q["供应商"],
                quote=q["报价编号"],
                base=q["基价元"],
                extra=f"{extra:.2f}",
                surcharge=f"{surcharge:.2f}",
                cost=f"{cost:.2f}",
            )
        )
    best = min(quotes, key=lambda r: Decimal(r["cost"])) if quotes else {}
    slots = int(vehicle["托位"])
    return dict(
        warehouse=row["物理仓"],
        province=row["省份"],
        cities=cities,
        stops=stops,
        vehicle=vehicle["车型"],
        slots=slots,
        boxes=boxes,
        fee=f"{fees:.2f}",
        weight=sum(p.weight for p in placed),
        limit=int(vehicle["载重g"]),
        utilization=f"{Decimal(len(placed)) * 100 / slots:.2f}",
        **best,
    )


@dataclass
class Trip:
    info: dict
    space: tuple[int, ...]
    pallets: list[Unit]


def score(trips: list[Trip]) -> tuple:
    return (
        any("cost" not in t.info for t in trips),
        sum(Decimal(t.info.get("cost", "0")) for t in trips)
        if all("cost" in t.info for t in trips)
        else Decimal(0),
        len(trips),
        sum(len(t.pallets) for t in trips),
        sum(t.info["slots"] for t in trips),
    )


def partitions(orders: list[Order], exhaustive: bool) -> Iterator[tuple[int, int, tuple[int, ...]]]:
    """Each edge adds one vehicle. Small batches also try non-adjacent orders."""
    n = len(orders)
    if exhaustive:
        for state in range(1 << n):
            remaining = ((1 << n) - 1) ^ state
            # The next vehicle must contain the first unassigned order.
            first = remaining & -remaining
            subset = remaining
            while subset:
                if not subset & first:
                    subset = (subset - 1) & remaining
                    continue
                yield state, state | subset, tuple(i for i in range(n) if subset & (1 << i))
                subset = (subset - 1) & remaining
    else:
        for i in range(n):
            stops = set()
            for j in range(i, n):
                stops.add(orders[j].line["收货点"])
                if len(stops) > 3 or any(
                    orders[i].line[k] != orders[j].line[k] for k in ("物理仓", "省份")
                ):
                    break
                yield i, j + 1, tuple(range(i, j + 1))


def schedule(
    orders: list[Order], vehicles: list[Row], catalog: Catalog, pallet: Row, opts: Options
) -> dict[str, list[Trip]]:
    # Partition orders. Never split a mixed pallet between vehicles.
    orders.sort(
        key=lambda o: tuple(o.line[k] for k in ("物理仓", "省份", "城市", "收货点", "Site"))
    )
    carriers = sorted({q["供应商"] for q in catalog["报价"] if q["方式"] == "冷链车"})
    if opts.multi_supplier or not carriers:
        carriers.insert(0, "")
    paths: dict[str, dict[int, list[Trip]]] = {c: {0: []} for c in carriers}
    exhaustive = len(orders) <= 8 and sum(len(o.units) for o in orders) <= 600
    last = (1 << len(orders)) - 1 if exhaustive else len(orders)
    cache: dict[tuple[int, ...], dict[str, Trip]] = {}
    steps = 0
    for i, j, indices in partitions(orders, exhaustive):
        if not any(i in dp for dp in paths.values()):
            continue
        if indices not in cache:
            segment = [orders[k] for k in indices]
            if (
                len({(o.line["物理仓"], o.line["省份"]) for o in segment}) > 1
                or len({o.line["收货点"] for o in segment}) > 3
            ):
                continue
            steps += sum(len(o.units) + 1 for o in segment)
            require(steps <= 200000, "试算组合过多，请缩小批次")
            best: dict[str, Trip] = {}
            for pallets in loads(segment, pallet, opts.mix):
                for v in vehicles:
                    placed = floor(v, pallets)
                    if not placed:
                        continue
                    for carrier in paths:
                        trip = Trip(
                            rate(catalog, segment, v, carrier, placed), dimensions(v, "内"), placed
                        )
                        if carrier not in best or score([trip]) < score([best[carrier]]):
                            best[carrier] = trip
            if exhaustive:
                cache[indices] = best
        else:
            best = cache[indices]
        for carrier, trip in best.items():
            dp = paths[carrier]
            if i in dp:
                candidate = dp[i] + [trip]
                if j not in dp or score(candidate) < score(dp[j]):
                    dp[j] = candidate
    return {carrier: dp[last] for carrier, dp in paths.items()}


def plan(batch: dict, opts: Options) -> dict:
    require(batch["confirmed"], "请先确认并锁定批次")
    catalog = batch["catalog"]
    p = next((p for p in catalog["托盘"] if p["托盘编码"] == opts.pallet), None)
    if p is None:
        raise HTTPException(422, "请选择批次内的托盘")
    vehicles = [v for v in catalog["车辆"] if v["温区"] == opts.zone]
    require(vehicles, "所选温区没有车辆")
    orders, splits = orders_for(batch, p, vehicles, opts)
    require(set(opts.approved) <= {s["line"] for s in splits}, "拆单批准与本次试算不符")
    if {s["line"] for s in splits} != set(opts.approved):
        return dict(splits=splits, trips=[], total=None)
    routes = schedule(orders, vehicles, catalog, p, opts)
    trips = min(routes.values(), key=score)
    offers = []
    for carrier, route in routes.items():
        unavailable, amount, *_ = score(route)
        offers.append(
            dict(
                carrier=carrier or ("逐车择优" if opts.multi_supplier else "未配置"),
                total=None if unavailable else f"{amount:.2f}",
                trips=[t.info for t in route],
            )
        )
    actual = Counter(
        u.name
        for t in trips
        for pl in t.pallets
        for item in pl.children
        for u in (item.children or [item])
    )
    expected = Counter(
        f"L{i}-{j + 1}" for i, r in enumerate(batch["lines"], 1) for j in range(int(r["数量"]))
    )
    require(actual == expected, "订单数量不守恒")
    missing, total, *_ = score(trips)
    return dict(
        splits=splits,
        total=None if missing else f"{total:.2f}",
        offers=offers,
        cartons=len(actual),
        trips=[
            dict(**t.info, inner_size_mm=t.space, placements=[u.scene() for u in t.pallets])
            for t in trips
        ],
    )
