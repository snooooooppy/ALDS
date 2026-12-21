"""Commercial dispatch revisions. Only validated server reconstructions may be saved."""

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .batches import database, encode, latest, masters
from .catalog import Row, require, review
from .comparison import compare, parcel
from .planning import Options, Order, Trip, loads, orders_for, palletize, rate, score
from .stow import Unit, dimensions, floor


class Adjustment(BaseModel):
    options: Options
    mode: Literal["冷链车", "温控箱"]
    catalog_version: int = 0
    parent: int = 0
    moves: dict[str, int] = Field(default_factory=dict)
    vehicles: dict[str, str] = Field(default_factory=dict)
    carriers: dict[str, str] = Field(default_factory=dict)
    actual: dict[str, int] = Field(default_factory=dict)
    delta: str = Field(default="0", pattern=r"^-?[0-9]{1,10}(\.[0-9]{1,2})?$")
    reason: str = Field(default="", max_length=500)


class SavePlan(BaseModel):
    config: Adjustment
    digest: str
    name: str = Field(min_length=1, max_length=100)
    reviewed: bool = False


def revisions(db: sqlite3.Connection, key: str) -> list[dict]:
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='plans'").fetchone():
        return []
    return [
        dict(r)
        for r in db.execute(
            "SELECT version,name,mode,total,reviewed,created FROM plans "
            "WHERE batch=? ORDER BY version DESC",
            (key,),
        )
    ]


def read_plan(db: sqlite3.Connection, key: str, version: int) -> dict:
    if revisions(db, key):
        row = db.execute(
            "SELECT data FROM plans WHERE batch=? AND version=?", (key, version)
        ).fetchone()
        if row:
            return json.loads(row[0])
    raise HTTPException(404, "未找到该批次方案")


def resize(pallets: list[Unit], n: int, p: Row) -> list[Unit]:
    """Increase footprint by moving whole cartons/insulated units to additional pallets."""
    if n < len(pallets) or n > sum(len(u.children) for u in pallets):
        return []
    result = pallets.copy()
    while len(result) < n:
        idx = max(range(len(result)), key=lambda i: len(result[i].children))
        contents = result.pop(idx).children
        half = len(contents) // 2
        result.extend(palletize(contents[:half], p))
        result.extend(palletize(contents[half:], p))
    return result if len(result) == n else []


def adjust_trucks(batch: dict, config: Adjustment, base: dict) -> dict:
    opts = config.options
    require(base["trips"], base.get("error") or "请先批准超限订单拆单并重新比价")
    c = batch["catalog"]
    lines = batch["lines"]
    p = next(x for x in c["托盘"] if x["托盘编码"] == opts.pallet)
    vehicles = [v for v in c["车辆"] if v["温区"] == opts.zone]
    orders, splits = orders_for(batch, p, vehicles, opts)
    original = {
        item["instance_id"]: i
        for i, t in enumerate(base["trips"], 1)
        for pl in t["placements"]
        for item in pl["placements"]
    }
    groups: dict[int, list[Order]] = defaultdict(list)
    assignments = []
    for o in orders:
        first = o.pallets[0].children[0]
        key = first.name
        target = config.moves.get(key, original[key])
        require(1 <= target <= 9999, "车次请填 1 至 9999")
        groups[target].append(o)
        assignments.append(
            dict(
                key=key,
                order=first.group,
                stop=o.line["收货点"],
                route=target,
                original=original[key],
                split=not o.units,
            )
        )
    require(set(config.moves) <= {a["key"] for a in assignments}, "组托已改变，请重置调度")
    available = {str(k) for k in groups}
    require(
        (set(config.vehicles) | set(config.carriers)) <= available, "请清除空车次的车型或承运商"
    )
    stops = {f"{k}:{o.line['收货点']}" for k, group in groups.items() for o in group}
    require(set(config.actual) <= stops, "车次有变化，请重新复核实托")
    fixed = set(config.carriers.values()) - {""}
    require(opts.multi_supplier or len(fixed) <= 1, "请启用多承运商或选择同一家")
    providers = [""] if opts.multi_supplier else sorted(fixed or {r["供应商"] for r in c["供应商"]})
    paths: dict[str, list[Trip]] = {supplier: [] for supplier in providers}
    for number, group in sorted(groups.items()):
        route = str(number)
        require(len({(o.line["物理仓"], o.line["省份"]) for o in group}) == 1, "禁止跨仓或跨省拼车")
        require(len({o.line["收货点"] for o in group}) <= 3, f"第 {route} 车超过三个停靠点")
        best: dict[str, Trip] = {}
        fits = False
        variants = loads(group, p, opts.mix)
        estimates = Counter(lines[u.row - 1]["收货点"] for u in min(variants, key=len))
        for variant in variants:
            by_stop: dict[str, list[Unit]] = defaultdict(list)
            for pl in variant:
                by_stop[lines[pl.row - 1]["收货点"]].append(pl)
            adjusted = []
            checks = []
            for stop, units in by_stop.items():
                code = route + ":" + stop
                count = config.actual.get(code, len(units))
                resized = resize(units, count, p)
                if not resized:
                    break
                adjusted.extend(resized)
                checks.append(dict(key=code, stop=stop, expected=estimates[stop], actual=count))
            else:
                for v in vehicles:
                    if config.vehicles.get(route) and config.vehicles[route] != v["车型"]:
                        continue
                    placed = floor(v, adjusted)
                    if not placed:
                        continue
                    fits = True
                    for carrier in paths:
                        info = rate(c, group, v, config.carriers.get(route) or carrier, placed)
                        if "cost" not in info:
                            continue
                        trip = Trip(
                            dict(**info, route=route, checks=checks), dimensions(v, "内"), placed
                        )
                        if carrier not in best or score([trip]) < score([best[carrier]]):
                            best[carrier] = trip
        require(fits, f"第 {route} 车实托、载重或尺寸不满足，请调整车型、组托或分车")
        paths = {k: [*path, best[k]] for k, path in paths.items() if k in best}
        require(paths, f"第 {route} 车缺少匹配报价，请核对城市组合、车型与承运商")
    trips = min(paths.values(), key=score)
    actual = Counter(
        u.name
        for t in trips
        for pl in t.pallets
        for item in pl.children
        for u in (item.children or [item])
    )
    expected = Counter(
        f"L{i}-{j + 1}" for i, r in enumerate(lines, 1) for j in range(int(r["数量"]))
    )
    require(actual == expected, "外箱数量不守恒")
    return dict(
        assignments=assignments,
        splits=splits,
        total=f"{score(trips)[1]:.2f}",
        trips=[
            dict(**t.info, inner_size_mm=t.space, placements=[u.scene() for u in t.pallets])
            for t in trips
        ],
    )


def adjust_parcels(batch: dict, config: Adjustment) -> dict:
    require(not (config.actual or config.moves or config.vehicles), "零担不适用车次或托数")
    c = batch["catalog"]
    groups: dict[tuple[str, str], list[tuple[int, Row]]] = defaultdict(list)
    products = {r["物料编码"]: r for r in c["产品"]}
    for i, r in enumerate(batch["lines"], 1):
        groups[r["Site"], r["原单号"]].append((i, r))
    results = []
    require(set(config.carriers) <= {str(g[0][0]) for g in groups.values()}, "原单编号无效")
    for key, rows in groups.items():
        route = str(rows[0][0])
        selected = config.carriers.get(route)
        suppliers = [s for s in c["供应商"] if not selected or s["供应商"] == selected]
        info = parcel({**c, "供应商": suppliers}, rows, products)
        results.append(dict(**info, order="/".join(key), route=route, city=rows[0][1]["城市"]))
    total = sum(Decimal(r["total"]) for r in results)
    return dict(orders=results, total=f"{total:.2f}")


def preview(path: Path, key: str, config: Adjustment) -> dict:
    with database(path) as db:
        batch = latest(db, key)
        require(batch["confirmed"], "请先锁定批次")
        if config.parent:
            read_plan(db, key, config.parent)
        version = config.catalog_version
        if version == -1:
            version = masters(db).version
        if version and version != batch["catalog_version"]:
            row = db.execute("SELECT data FROM catalog WHERE version=?", (version,)).fetchone()
            require(row, "找不到主数据版本")
            batch["catalog"] = json.loads(row[0])
            updated = review(batch["lines"], batch["catalog"])
            require(not any(r["问题"] for r in updated), "主数据变化导致订单失配，请重新核对批次")
            batch["lines"] = [
                {**r, **fresh} for r, fresh in zip(batch["lines"], updated, strict=True)
            ]
            batch["catalog_version"] = version
    config = config.model_copy(update={"catalog_version": batch["catalog_version"]})
    result = compare(batch, config.options)
    if config.mode == "冷链车" and result["truck"]["splits"] and not result["truck"]["trips"]:
        raise HTTPException(
            422, dict(pending=result["truck"]["splits"], version=batch["catalog_version"])
        )
    if config.mode == "冷链车":
        selected = adjust_trucks(batch, config, result["truck"])
    else:
        require(result["box"]["total"] is not None, "零担存在未解决的装箱或报价问题")
        selected = adjust_parcels(batch, config)
    delta = Decimal(config.delta)
    require(not delta or config.reason.strip(), "调整费用须填写原因")
    cost = Decimal(selected["total"]) + delta
    require(cost >= 0, "调整后总费用不能为负")
    snapshot = dict(
        batch=batch,
        config=config.model_dump(),
        selected=selected,
        total=f"{cost:.2f}",
        recommendation=result["best"],
        defaults=result["defaults"],
        rule="P8.1",
        solver="commercial-stow-1",
        baseline=result["truck" if config.mode == "冷链车" else "box"],
    )
    checksum = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    return dict(**snapshot, digest=checksum)


def persist(path: Path, key: str, value: SavePlan) -> dict:
    data = preview(path, key, value.config)
    require(data["digest"] == value.digest, "试算内容已变化，请重新校验")
    require(value.name.strip(), "请填写方案名称")
    with database(path, True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS plans(batch TEXT,version INTEGER,name TEXT,
          mode TEXT,total TEXT,reviewed INTEGER,created TEXT DEFAULT CURRENT_TIMESTAMP,
          data TEXT, PRIMARY KEY(batch,version))""")
        version = len(revisions(db, key)) + 1
        saved = dict(**data, version=version, name=value.name.strip(), reviewed=value.reviewed)
        db.execute(
            "INSERT INTO plans(batch,version,name,mode,total,reviewed,data) VALUES(?,?,?,?,?,?,?)",
            (
                key,
                version,
                saved["name"],
                value.config.mode,
                data["total"],
                value.reviewed,
                encode(saved),
            ),
        )
        return saved
