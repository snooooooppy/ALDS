"""Compare complete truck and independent temperature-box shipments on one snapshot."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal

from fastapi import HTTPException

from .catalog import INNER, Catalog, Row, require
from .planning import Options, plan
from .stow import Unit, dimensions, fill, verify


def hours(
    c: Catalog, mode: str, carrier: str, warehouse: str, province: str, city: str
) -> int | None:
    values = {
        int(t["时效小时"])
        for t in c["时效"]
        if (t["方式"], t["供应商"], t["物理仓"], t["省份"], t["城市"])
        == (mode, carrier, warehouse, province, city)
    }
    return values.pop() if len(values) == 1 else None


def duration(values: list[int | None]) -> int | None:
    return max((v for v in values if v is not None), default=None) if None not in values else None


def truck_times(c: Catalog, trips: list[dict]) -> int | None:
    return duration(
        [
            hours(c, "冷链车", t.get("carrier", ""), t["warehouse"], t["province"], city)
            for t in trips
            for city in t["cities"]
        ]
    )


@dataclass
class Packing:
    box: Row
    bins: list[list[Unit]]


def packings(c: Catalog, zone: str, units: list[Unit]) -> list[Packing]:
    choices = []
    for box in c["温控箱"]:
        if box["温区"] != zone:
            continue
        try:
            bins = fill(dimensions(box, "内"), int(box["载重g"]), [replace(u) for u in units])
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            continue
        choices.append(Packing(box, bins))
    return choices


@dataclass
class Charge:
    quote: Row
    packing: Packing

    @property
    def price(self) -> Decimal:
        return Decimal(self.quote["基价元"]) + Decimal(self.quote.get("附加费元") or "0")

    @property
    def total(self) -> Decimal:
        return self.price * len(self.packing.bins)


def amount(items: list[Charge]) -> Decimal:
    return sum((x.total for x in items), Decimal(0))


def cheapest(choices: list[Packing], quotes: list[Row]) -> Charge | None:
    return min(
        (Charge(q, p) for p in choices for q in quotes if q["规格"] == p.box["箱型"]),
        key=lambda x: (x.total, len(x.packing.bins)),
        default=None,
    )


def assorted(choices: list[Packing], quotes: list[Row]) -> list[Charge]:
    """One homogeneous line. Use only capacities actually packed and validated in 3D."""
    options = [Charge(q, p) for p in choices for q in quotes if q["规格"] == p.box["箱型"]]
    if not options:
        return []
    units = [u for b in choices[0].bins for u in b]
    costs = [Decimal(0)]
    picks = []
    for n in range(1, len(units) + 1):
        cost, i = min(
            (x.price + costs[max(0, n - len(x.packing.bins[0]))], i) for i, x in enumerate(options)
        )
        costs.append(cost)
        picks.append(i)
    groups: dict[int, list[list[Unit]]] = defaultdict(list)
    while units:
        i = picks[len(units) - 1]
        template = options[i].packing.bins[0]
        # Each prefix of a validated column layout also has full support.
        groups[i].append(
            [replace(units.pop(), pos=t.pos, rotation=t.rotation) for t in template if units]
        )
    return [
        Charge(options[i].quote, Packing(options[i].packing.box, bins))
        for i, bins in groups.items()
    ]


def parcel(c: Catalog, rows: list[tuple[int, Row]], products: dict[str, Row]) -> dict:
    """Compare one carrier per original order, with temperature zones kept separate."""
    row = rows[0][1]
    label = row["Site"] + "/" + row["原单号"]
    groups: dict[str, list[list[Unit]]] = defaultdict(list)
    detail: list[dict] = []
    for i, r in rows:
        p = products[r["物料编码"]]
        inner = p.get("零担装箱方式") == "拆箱"
        if inner:
            missing = [k for k in INNER if not p.get(k)]
            require(not missing, f"{p['物料编码']} 缺少拆箱参数 {'、'.join(missing)}")
        factor = int(p["每箱内包装数"]) if inner else 1
        qty = int(r["数量"]) * factor
        require(qty + sum(d["pieces"] for d in detail) <= 5000, "单笔零担展开超过 5000 件")
        detail.append(
            dict(
                line=i,
                sku=p["物料编码"],
                cartons=int(r["数量"]),
                pieces=qty,
                unit="内包装" if inner else "外箱",
            )
        )
        size = dimensions(p, "内" if inner else "")
        groups[r["温区"]].append(
            [
                Unit(
                    f"L{i}-{j // factor + 1}" + (f".{j % factor + 1}" if inner else ""),
                    label,
                    size,
                    int(p["内重g"] if inner else p["毛重g"]),
                    i,
                    p["物料编码"],
                    tuple(p["朝向"].split(",")),
                    int(p["最大层数"]),
                    p["可承载物料"],
                )
                for j in range(qty)
            ]
        )
    zones = []
    for zone, parts in groups.items():
        separate = [packings(c, zone, part) for part in parts]
        require(all(separate), f"{zone} 缺可装箱型，请核对内尺寸、载重和朝向")
        mixed = (
            packings(c, zone, [u for part in parts for u in part])
            if len(parts) > 1
            else separate[0]
        )
        zones.append((mixed, separate))
    quotes = [
        q
        for q in c["报价"]
        if q["方式"] == "温控箱"
        and q["物理仓"] == row["物理仓"]
        and q["省份"] == row["省份"]
        and q["城市组合"].strip() == row["城市"]
    ]
    offers = []
    winners: list[tuple[Decimal, dict, list[Charge]]] = []
    for supplier in c["供应商"]:
        carrier = supplier["供应商"]
        rates = [q for q in quotes if q["供应商"] == carrier]
        selected: list[Charge] = []
        for mixed, separate in zones:
            combined = cheapest(mixed, rates)
            partial = [assorted(part, rates) for part in separate]
            candidates: list[list[Charge]] = [[combined]] if combined else []
            if all(partial):
                candidates.append([x for group in partial for x in group])
            if not candidates:
                break
            winner = min(candidates, key=amount)
            selected.extend(winner)
        else:
            cost = amount(selected)
            eta = hours(c, "温控箱", carrier, row["物理仓"], row["省份"], row["城市"])
            offer = dict(
                carrier=carrier,
                total=f"{cost:.2f}",
                hours=eta,
                charges=[
                    dict(
                        quote=x.quote["报价编号"],
                        spec=x.packing.box["箱型"],
                        count=len(x.packing.bins),
                        price=f"{x.price:.2f}",
                    )
                    for x in selected
                ],
            )
            offers.append(offer)
            winners.append((cost, offer, selected))
            continue
        offers.append(dict(carrier=carrier, total=None))
    require(winners, f"{row['物理仓']} → {row['城市']} 缺完整零担箱型报价")
    _, best, chosen = min(winners, key=lambda x: x[0])
    boxes: list[dict] = []
    for charge in chosen:
        b = charge.packing.box
        for items in charge.packing.bins:
            verify(dimensions(b, "内"), items, int(b["载重g"]))
            boxes.append(
                dict(
                    spec=b["箱型"],
                    weight=int(b["自重g"]) + sum(u.weight for u in items),
                    inner_size_mm=dimensions(b, "内"),
                    placements=[u.scene() for u in items],
                )
            )
    actual = Counter(u["instance_id"] for box in boxes for u in box["placements"])
    require(
        actual == Counter(u.name for parts in groups.values() for part in parts for u in part),
        "零担装箱件数不守恒",
    )
    return dict(**best, boxes=boxes, detail=detail, offers=offers)


def parcels(batch: dict) -> dict:
    c = batch["catalog"]
    products = {p["物料编码"]: p for p in c["产品"]}
    orders: dict[tuple[str, str], list[tuple[int, Row]]] = defaultdict(list)
    for i, r in enumerate(batch["lines"], 1):
        orders[r["Site"], r["原单号"]].append((i, r))
    results = []
    count = 0
    for key, rows in orders.items():
        r = rows[0][1]
        try:
            count += sum(
                int(line["数量"])
                * (int(p.get("每箱内包装数") or "1") if p.get("零担装箱方式") == "拆箱" else 1)
                for _, line in rows
                for p in [products[line["物料编码"]]]
            )
            require(count <= 20000, "单批零担展开超过 20000 件")
            info = parcel(c, rows, products)
        except HTTPException as exc:
            info = dict(error=exc.detail, total=None)
        results.append(dict(order="/".join(key), city=r["城市"], province=r["省份"], **info))
    complete = all(item["total"] is not None for item in results)
    total = sum(Decimal(item["total"]) for item in results) if complete else None
    return dict(
        orders=results,
        total=None if total is None else f"{total:.2f}",
        hours=duration([item.get("hours") for item in results]),
    )


def compare(batch: dict, opts: Options) -> dict:
    require(batch["confirmed"], "请先确认并锁定批次")
    c = batch["catalog"]
    try:
        truck = plan(batch, opts)
    except HTTPException as exc:
        truck = dict(total=None, error=exc.detail, trips=[], splits=[])
    truck["hours"] = truck_times(c, truck["trips"])
    for offer in truck.get("offers", []):
        offer["hours"] = truck_times(c, offer["trips"])
    box = parcels(batch)
    prices = {
        k: Decimal(v["total"])
        for k, v in [("冷链车", truck), ("温控箱", box)]
        if v["total"] is not None
    }
    best = [k for k, v in prices.items() if v == min(prices.values())]
    delta = max(prices.values()) - min(prices.values()) if len(prices) == 2 else None
    defaults = {r["默认省份"]: r["供应商"] for r in c["供应商"] if r["默认省份"]}
    return dict(
        truck=truck,
        box=box,
        best=best,
        difference=None if delta is None else f"{delta:.2f}",
        defaults={r["省份"]: defaults.get(r["省份"]) for r in batch["lines"]},
        cartons=sum(int(r["数量"]) for r in batch["lines"]),
    )
