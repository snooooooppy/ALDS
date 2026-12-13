"""Fixed billable box groups, deterministic assignment, native search, independent checks."""

from collections import Counter
from decimal import Decimal
from itertools import chain, combinations, islice
from math import prod
from time import monotonic
from typing import Any

from alds.adapters.solvers.packingsolver_adapter import pack
from alds.config.constants import (
    PACKING_COMBINATION_LIMIT,
    PACKING_ITEM_LIMIT,
    PACKING_PLAN_LIMIT,
    PACKING_SEARCH_SECONDS,
)
from alds.domain import engine, master
from alds.domain.packing3d.geometry import (
    Row,
    Size,
    balance,
    fits,
    load_ok,
    mass_center,
    metrics,
    oriented,
    shelves,
    validate,
)
from alds.domain.packing3d.layers import ROTATIONS, build_layers, groups
from alds.domain.selection import Strategy, plan_key


def problem(ctx: Row, unit: Row, sid: str, boxes: list[Row]) -> Row:
    zone = unit["zone_id"]
    geo = ctx["geo_by_zone"][zone]
    rules = ctx.get("rules", {})
    items = []
    for line in unit["lines"]:
        sap = line["sap_code"]
        spec = rules.get("products", {}).get(sap, {})
        size = tuple(int(d * 100) for d in master.dims(ctx["products"][sap]))
        items.append(
            dict(
                sap_code=sap,
                line=line["line_no"],
                size=size,
                qty=int(line["qty"]),
                **{"rotations": ROTATIONS, **spec},
            )
        )
    bins: list[Row] = []
    for row in boxes:
        bid = row["box_id"]
        if (sid, bid) not in geo or not 1 <= int(row["n"]) <= ctx["cfg"].max_boxes_per_order:
            return {}
        g = geo[sid, bid]
        rule: Row = next(
            (
                b
                for b in rules.get("boxes", [])
                if (b["supplier"], b["box"], b["temperature"]) == (sid, bid, zone)
            ),
            {},
        )
        reserve = rule.get("reserved_height_mm", 0)
        x, y, z = (int(Decimal(v) * 100) for v in g["inner"])
        if z <= reserve * 100:
            return {}
        size = (x, y, z - reserve * 100)
        limits = {i["sap_code"]: ctx["limits"].get((sid, bid, i["sap_code"])) for i in items}
        bins.extend([dict(box_type=bid, size=size, limits=limits, rule=rule)] * int(row["n"]))
    if len(bins) > ctx["cfg"].max_boxes_per_order:
        return {}
    return dict(
        bins=bins,
        items=items,
        alpha=ctx["alpha"],
        temperature=zone,
        supplier=sid,
        unit_id=unit["unit_id"],
    )


def candidates(
    unit: Row,
    caps: dict[str, int],
    geo: dict[Any, Any],
    sid: str,
    cfg: Any,
    *,
    strategy: Strategy = "boxes",
    prices: dict[str, Decimal] | None = None,
    scalar: bool = False,
) -> list[Row]:
    mixed = len({item["sap_code"] for item in unit["lines"]}) > 1
    prices = prices or {}

    def rank(plan: Row) -> tuple[Any, ...]:
        return plan_key(plan, prices, strategy)

    plans = []
    for n in range(1, min(unit["qty"], cfg.max_boxes_per_order) + 1):
        choices = sorted(caps)
        singles = ((a,) * n for a in choices)
        pairs = (
            (a,) * k + (b,) * (n - k) for a, b in combinations(choices, 2) for k in range(1, n)
        )
        for ids in islice(
            chain(singles, pairs if cfg.allow_combo and n > 1 else ()), PACKING_COMBINATION_LIMIT
        ):
            usable = sum(geo[sid, b]["usable_volume_l"] for b in ids)
            capacity = sum(caps[b] for b in ids)
            if usable < unit["total_volume_l"] or not capacity:
                continue
            if (scalar or not mixed) and capacity < unit["qty"]:
                continue
            ratio = unit["total_volume_l"] / usable if mixed else Decimal(unit["qty"]) / capacity
            load = ratio.quantize(Decimal(".01"), rounding="ROUND_HALF_UP")
            p = engine._mkplan(list(Counter(ids).items()), n, load, n if load >= cfg.T else 0)
            p.update(
                volume_utilization=unit["total_volume_l"] / usable,
                volume_verified=True,
                volume_usable_l=usable,
            )
            plans.append(p)
            if len(plans) >= PACKING_PLAN_LIMIT * 2:
                plans = sorted(plans, key=rank)[:PACKING_PLAN_LIMIT]
        if strategy == "boxes" and len(plans) >= PACKING_PLAN_LIMIT:
            break
    return sorted(plans, key=rank)[:PACKING_PLAN_LIMIT]


def failure(status: str, message: str) -> Row:
    return dict(status=status, message=message, bins=[])


def fixed_grid(size: Size, item: Row) -> list[Row]:
    """Choose the lowest complete grid, keeping the preferred rotation on ties."""
    best = None
    for rotation in item["rotations"]:
        x, y, z = oriented(item["size"], rotation)
        nx, ny = size[0] // x, size[1] // y
        if not nx or not ny:
            continue
        layers = (item["qty"] + nx * ny - 1) // (nx * ny)
        if layers * z > size[2] or (item.get("max_layers") and layers > item["max_layers"]):
            continue
        if best is None or layers * z < best[0]:
            best = (layers * z, rotation, x, y, z, nx, ny)
    if best is None:
        return []
    _, rotation, x, y, z, nx, ny = best
    return [
        dict(
            type=0, rotation=rotation, pos=((i % nx) * x, (i // nx % ny) * y, (i // (nx * ny)) * z)
        )
        for i in range(item["qty"])
    ]


def mixed_shelves(size: Size, items: list[Row]) -> list[Row]:
    """Try two floor-first layouts for small, unweighted fixed-orientation mixes."""
    if sum(i["qty"] for i in items) > 256 or any(
        i.get("weight_g") or len(i["rotations"]) != 1 for i in items
    ):
        return []
    pieces = [
        dict(type=k, rotation=i["rotations"][0], size=oriented(i["size"], i["rotations"][0]))
        for k, i in enumerate(items)
        for _ in range(i["qty"])
    ]
    for swap in (False, True):
        layout = shelves(size, pieces, swap)
        if layout and not validate(size, items, layout):
            return layout
    return []


def supported_layers(size: Size, items: list[Row], rule: Row, deadline: float) -> list[Row]:
    """Search supported planes before spending the remaining budget on native search."""
    if sum(i["qty"] for i in items) > 1000:
        return []
    # The layer builder indexes individual units, the solver indexes order lines.
    lines = [k for k, item in enumerate(items) for _ in range(item["qty"])]
    units = [items[k] for k in lines]
    grouped = groups(units)
    masses = [i.get("weight_g") or 0 for i in items]
    offset = rule.get("max_offset_mm")
    for policy in (1, 0, *range(2, 16)):
        if monotonic() >= deadline:
            break
        rows = build_layers(size, units, grouped, policy, deadline)
        if not rows:
            continue
        for r in rows:
            r["type"] = lines[r["type"]]
        if validate(size, items, rows) or not load_ok(rows, items, masses):
            continue
        if offset is not None:
            centered = balance(size, rows, masses)
            if any(
                abs(v - size[d] / 2) > offset * 100
                for d, v in enumerate(mass_center(centered, masses)[:2])
            ):
                continue
        return rows
    return []


def solve(req: Row, seconds: float = 2) -> Row:
    if not req or not req["bins"] or not req["items"]:
        return failure("INVALID_INPUT", "箱型、尺寸或货物缺失")
    end = monotonic() + seconds
    bins = req["bins"]
    items = req["items"]
    alpha = Decimal(req["alpha"])
    if sum(x["qty"] for x in items) > PACKING_ITEM_LIMIT:
        return failure("UNKNOWN", f"单温区超过 {PACKING_ITEM_LIMIT} 件")
    if sum(prod(i["size"]) * i["qty"] for i in items) > sum(prod(b["size"]) * alpha for b in bins):
        return failure("INFEASIBLE", "超过有效容积")
    choices = [
        [
            j
            for j, b in enumerate(bins)
            if any(fits(oriented(i["size"], r), b["size"]) for r in i["rotations"])
        ]
        for i in items
    ]
    if any(b["rule"].get("max_payload_g") for b in bins) and not all(
        i.get("weight_g") for i in items
    ):
        return failure("INVALID_INPUT", "启用载重限制时请填写单件重量")
    if len(bins) == 1:
        counts_by_sap: Counter[str] = Counter()
        for item in items:
            counts_by_sap[item["sap_code"]] += item["qty"]
        if any(limit and counts_by_sap[sap] > limit for sap, limit in bins[0]["limits"].items()):
            return failure("INFEASIBLE", "超过单箱数量上限")
        max_weight = bins[0]["rule"].get("max_payload_g")
        if max_weight and sum(i["weight_g"] * i["qty"] for i in items) > max_weight:
            return failure("INFEASIBLE", "超过箱体载重")
    if not all(choices):
        return failure("INFEASIBLE", "单件尺寸超限或方向受限")
    # Balance normalized volume, assigning constrained and large goods first.
    assigned: list[Counter[int]] = [Counter() for b in bins]
    counts: list[Counter[str]] = [Counter() for b in bins]
    volumes = [0] * len(bins)
    weights = [0] * len(bins)
    for k in sorted(range(len(items)), key=lambda i: (len(choices[i]), -prod(items[i]["size"]))):
        item = items[k]
        v = prod(item["size"])
        sap = item["sap_code"]
        for _ in range(item["qty"]):
            options = []
            for j in choices[k]:
                b = bins[j]
                limit = b["limits"].get(sap)
                if limit and counts[j][sap] >= limit:
                    continue
                weight = b["rule"].get("max_payload_g")
                if weight and weights[j] + (item.get("weight_g") or 0) > weight:
                    continue
                if volumes[j] + v <= alpha * prod(b["size"]):
                    options.append(j)
            if not options:
                return failure("UNKNOWN", "当前分配未满足容量、承重或数量限制")
            j = min(options, key=lambda n: volumes[n] / prod(bins[n]["size"]))
            assigned[j][k] += 1
            counts[j][sap] += 1
            volumes[j] += v
            weights[j] += item.get("weight_g") or 0
    import packingsolver  # type: ignore[import-untyped]

    result = []
    serial: Counter[str] = Counter()
    for idx, b in enumerate(bins):
        subset = [dict(items[k], qty=n) for k, n in assigned[idx].items()]
        if not subset:
            return failure("UNKNOWN", "存在空箱，请调整箱数")
        size: Size = b["size"]
        rule = b["rule"]
        weighted = all(i.get("weight_g") for i in subset)
        if not weighted and (
            rule.get("max_payload_g")
            or rule.get("max_offset_mm") is not None
            or any(i.get("max_above_g") is not None for i in subset)
        ):
            return failure("INVALID_INPUT", "启用重量约束后必须提供全部单件重量")
        remaining = end - monotonic()
        if remaining <= 0:
            return failure("UNKNOWN", "达到求解时间上限")
        engine_name = f"packingsolver.box {packingsolver.__version__}"
        grid = fixed_grid(size, subset[0]) if len(subset) == 1 and not weighted else []
        if grid:
            placed = grid
            status = "FEASIBLE"
            engine_name = "ALDS fixed grid"
        elif len(subset) == 1 and not weighted and len(subset[0]["rotations"]) == 1:
            return failure("UNKNOWN" if len(bins) > 1 else "INFEASIBLE", "固定方向网格容量不足")
        elif len(subset) > 1 and (layout := mixed_shelves(size, subset)):
            placed = layout
            status = "FEASIBLE"
            engine_name = "ALDS shelves"
        elif layout := supported_layers(size, subset, rule, monotonic() + remaining / 2):
            placed = layout
            status = "FEASIBLE"
            engine_name = "ALDS supported layers"
        else:
            remaining = end - monotonic()
            if remaining <= 0:
                return failure("UNKNOWN", "达到求解时间上限")
            status, placed = pack(size, subset, remaining)
        if status != "FEASIBLE":
            return failure("UNKNOWN" if len(bins) > 1 else status, "未找到通过约束的完整布局")
        error = validate(size, subset, placed)
        if error == "底面支撑不足":
            return failure("UNKNOWN", "当前布局底面支撑不足，搜索未找到完整支撑的摆法")
        if error:
            return failure("VALIDATION_FAILED", error)
        masses = [i.get("weight_g") or 0 for i in subset]
        offset = rule.get("max_offset_mm")
        if weighted and offset is not None:
            placed = balance(size, placed, masses)
            error = validate(size, subset, placed)
            if error:
                return failure("VALIDATION_FAILED", error)
            if any(
                abs(v - size[d] / 2) > offset * 100
                for d, v in enumerate(mass_center(placed, masses)[:2])
            ):
                return failure("VALIDATION_FAILED", "重心偏移超限")
        info = metrics(size, placed, float(alpha))
        if weighted:
            center = [v / 100 for v in mass_center(placed, masses)]
            info.update(center_of_gravity_mm=center, packed_weight_g=weights[idx])
        output: list[Row] = []
        for step, r in enumerate(placed, 1):
            spec = subset[r["type"]]
            line = spec["line"]
            serial[line] += 1
            output.append(
                dict(
                    instance_id=f"{line}-{serial[line]}",
                    sap_code=spec["sap_code"],
                    position_mm=[v / 100 for v in r["pos"]],
                    oriented_size_mm=[v / 100 for v in r["size"]],
                    rotation=r["rotation"],
                    step=step,
                    supported_by=[output[m]["instance_id"] for m in r["supports"]] or ["FLOOR"],
                )
            )
        result.append(
            dict(
                box_type=b["box_type"],
                temperature=req["temperature"],
                inner_size_mm=[v / 100 for v in size],
                sequence_mode="verified_loading",
                engine=engine_name,
                metrics=info,
                placements=output,
                checks=dict(
                    bounds="PASS",
                    collision="PASS",
                    rotation="PASS",
                    support="PASS",
                    weight="PASS" if rule.get("max_payload_g") else "NOT_VERIFIED",
                    center_of_gravity="PASS"
                    if rule.get("max_offset_mm") is not None
                    else "NOT_VERIFIED",
                    coolant="PASS" if rule.get("reserved_height_mm") else "NOT_VERIFIED",
                ),
            )
        )
    return dict(status="FEASIBLE", bins=result)


def verify_proposal(
    ctx: Row, units: list[Row], proposal: Row, seconds: float = 2, cancel: Any = None
) -> Row:
    indexed = {u["unit_id"]: u for u in units}
    lines = proposal["lines"]
    if not indexed or len(lines) != len(units) or {r["unit_id"] for r in lines} != set(indexed):
        return failure("INVALID_INPUT", "缺少温区方案")
    bins: list[Row] = []
    for line in lines:
        unit = indexed[line["unit_id"]]
        req = problem(ctx, unit, proposal["supplier_id"], line["boxes"])
        result = ctx["worker"].run(req, seconds, cancel)
        if result["status"] != "FEASIBLE":
            return result
        for b in result["bins"]:
            price = next(
                (
                    part.get("unit_price")
                    for part in line.get("parts", [])
                    if part["box_id"] == b["box_type"]
                ),
                line.get("unit_price"),
            )
            g = ctx["geo_by_zone"][unit["zone_id"]][proposal["supplier_id"], b["box_type"]]
            bins.append(
                dict(
                    b,
                    bin_id=str(len(bins) + 1),
                    unit_price=price,
                    billing_volume_l=str(g["nominal_volume_l"]),
                )
            )
    return dict(status="FEASIBLE", bins=bins)


def ranked_plans(
    ctx: Row,
    unit: Row,
    sid: str,
    caps: dict[str, int],
    geo: dict[Any, Any],
    rates: dict[Any, Any],
    *,
    scalar: bool = False,
) -> list[Row]:
    prices = {}
    for supplier, bid in geo:
        rate = rates.get((supplier, unit["group_id"], bid, unit["origin_city"], unit["dest_city"]))
        if rate is not None:
            prices[bid] = rate["price"]
    return candidates(
        unit,
        caps,
        geo,
        sid,
        ctx["cfg"],
        strategy=ctx.get("strategy", "boxes"),
        prices=prices,
        scalar=scalar,
    )


def select_verified(
    ctx: Row, unit: Row, sid: str, caps: dict[str, int], geo: dict[Any, Any], rates: dict[Any, Any]
) -> tuple[Row | None, str]:
    end = monotonic() + PACKING_SEARCH_SECONDS
    status = "UNKNOWN"
    # The scalar maximum SKU can exclude small boxes useful in a mixed shipment.
    for (supplier, bid), g in geo.items():
        if supplier == sid and bid not in caps:
            cap = int(g["usable_volume_l"] // min(i["volume_l_per_unit"] for i in unit["lines"]))
            if cap:
                caps[bid] = cap
    for plan in ranked_plans(ctx, unit, sid, caps, geo, rates):
        if monotonic() >= end:
            return None, "UNKNOWN"
        boxes = [dict(box_id=b, n=n) for b, n in plan["boxes"]]
        result = ctx["worker"].run(problem(ctx, unit, sid, boxes), min(2, end - monotonic()))
        status = result["status"]
        if status == "FEASIBLE":
            return plan, status
    return None, "UNKNOWN" if status == "INFEASIBLE" else status


def alternatives(ctx: Row, units: list[Row], proposal: Row, rates: dict[Any, Any]) -> list[Row]:
    """Change one segment at a time. Never rewrite a saved or manually priced proposal."""
    from alds.application.master_data import capacities, priced_boxes

    if proposal.get("manually_adjusted") or not proposal.get("complete"):
        return []
    sid = proposal["supplier_id"]
    options = []
    for unit in units:
        geo = priced_boxes(ctx, unit, sid, rates)
        caps = capacities(ctx, unit, sid, geo)
        current = next(line for line in proposal["lines"] if line["unit_id"] == unit["unit_id"])
        frozen = dict(unit, total_volume_l=Decimal(unit["total_volume_l"]))
        for plan in ranked_plans(ctx, frozen, sid, caps, geo, rates):
            if dict(plan["boxes"]) == {b["box_id"]: b["n"] for b in current["boxes"]}:
                continue
            line = engine.price_unit(unit, plan, sid, ctx["volume_map"], rates, ctx["cfg"], [])
            if line["amount"] is None:
                continue
            lines = [line if old is current else old for old in proposal["lines"]]
            amount = sum(Decimal(entry["amount"]) for entry in lines)
            options.append(
                dict(supplier_id=sid, lines=lines, total_amount=str(amount), alternative=True)
            )
            if len(options) >= 12:
                return options
    return options
