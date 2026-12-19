"""Translate shipment requirements for Packvium and verify the result before billing."""

from collections import Counter
from collections.abc import Iterator
from decimal import ROUND_HALF_UP, Decimal
from math import prod
from time import monotonic
from typing import Any, NamedTuple

from alds.adapters.solvers.packvium_adapter import ENGINE, pack_containers
from alds.config.constants import PACKING_ITEM_LIMIT
from alds.domain import engine, master
from alds.domain.packing3d.geometry import (
    Row,
    Size,
    balance,
    box_requires_weight,
    fits,
    load_ok,
    mass_center,
    metrics,
    oriented,
    placement_profile,
    validate,
    within_offset,
)
from alds.domain.packing3d.layers import UPRIGHT


def problem(
    ctx: Row, unit: Row, sid: str, boxes: list[Row], *, rates: dict[Any, Any] | None = None
) -> Row:
    """With route rates, supply available stock. Without rates, freeze the exact bill."""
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
                **{"rotations": UPRIGHT, **spec},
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
            if rates is not None:
                continue
            return {}
        size = (x, y, z - reserve * 100)
        limits = {i["sap_code"]: ctx["limits"].get((sid, bid, i["sap_code"])) for i in items}
        box = dict(box_type=bid, size=size, limits=limits, rule=rule)
        if rates is not None and ctx.get("strategy") in ("cost", "balanced"):
            rate = rates.get((sid, unit["group_id"], bid, unit["origin_city"], unit["dest_city"]))
            if rate is not None:
                # The solver accepts integer costs. Preserve supplier prices to 0.001 yuan.
                box["cost_minor"] = int(rate["price"] * 1000)
        bins.extend([box] * int(row["n"]))
    if rates is None and len(bins) > ctx["cfg"].max_boxes_per_order:
        return {}
    request: Row = dict(
        bins=bins,
        items=items,
        alpha=ctx["alpha"],
        temperature=zone,
        supplier=sid,
        unit_id=unit["unit_id"],
    )
    if rates is not None:
        request.update(
            max_containers=ctx["cfg"].max_boxes_per_order,
            strategy=ctx.get("strategy", "boxes"),
            compare_multi_box_cost=ctx.get("compare_multi_box_cost", False),
        )
    return request


def failure(status: str, message: str) -> Row:
    return dict(status=status, message=message, bins=[])


class _UnbalancedCarton(NamedTuple):
    box_type: str


def _single_candidates(req: Row) -> list[Row]:
    """Necessary conditions for one carton. Never reduce multi-carton stock."""
    items = req["items"]
    alpha = Decimal(req["alpha"])
    volume = sum(prod(i["size"]) * i["qty"] for i in items)
    weight = sum((i.get("weight_g") or 0) * i["qty"] for i in items)
    unweighed = any(not i.get("weight_g") for i in items)
    counts: Counter[str] = Counter()
    for i in items:
        counts[i["sap_code"]] += i["qty"]

    def eligible(box: Row) -> bool:
        size, rule = box["size"], box["rule"]
        # problem() has already deducted the reserved top clearance.
        if volume > alpha * prod(size) or (unweighed and box_requires_weight(rule)):
            return False
        if rule.get("max_payload_g") is not None and weight > rule["max_payload_g"]:
            return False
        if any(n is not None and counts[sap] > n for sap, n in box["limits"].items()):
            return False
        return all(any(fits(oriented(i["size"], r), size) for r in i["rotations"]) for i in items)

    return sorted(
        filter(eligible, req["bins"]),
        key=lambda b: (b.get("cost_minor", 0), prod(b["size"]), b["box_type"]),
    )


def solve(req: Row, seconds: float = 2) -> Row:
    deadline = monotonic() + seconds
    if not req or not req["bins"] or not req["items"]:
        return failure("INVALID_INPUT", "箱型、尺寸或货物缺失")
    if sum(i["qty"] for i in req["items"]) > PACKING_ITEM_LIMIT:
        return failure("UNKNOWN", f"单温区超过 {PACKING_ITEM_LIMIT} 件")
    if req.get("strategy") != "cost" or "max_containers" not in req:
        return _solve_catalog(req, deadline)

    candidates = _single_candidates(req)
    for index, box in enumerate(candidates):
        # Share one worker deadline and leave a turn for the full catalog.
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        budget = remaining / (len(candidates) - index + 1)
        single = _solve_once(dict(req, bins=[box], max_containers=1), budget)
        if isinstance(single, _UnbalancedCarton) or single["status"] != "FEASIBLE":
            continue
        if not req.get("compare_multi_box_cost") or req["max_containers"] == 1:
            return single
        costs = {b["box_type"]: b.get("cost_minor", 0) for b in req["bins"]}
        single_price = costs[box["box_type"]]
        if 2 * min(costs.values()) >= single_price or monotonic() >= deadline:
            return single
        other = _solve_catalog(req, deadline)
        if (
            other["status"] == "FEASIBLE"
            and sum(costs[b["box_type"]] for b in other["bins"]) < single_price
        ):
            return other
        return single
    return _solve_catalog(req, deadline)


def _solve_catalog(req: Row, deadline: float) -> Row:
    seconds = deadline - monotonic()
    while True:
        result = _solve_once(req, seconds)
        if not isinstance(result, _UnbalancedCarton):
            return result
        # Repack the entire segment using the remaining stock and time.
        # A manual bill must keep every specified carton.
        if "max_containers" not in req:
            break
        bins = [b for b in req["bins"] if b["box_type"] != result.box_type]
        seconds = deadline - monotonic()
        if not bins or seconds <= 0:
            break
        req = dict(req, bins=bins)
    return failure("VALIDATION_FAILED", "重心偏移超限")


def _solve_once(req: Row, seconds: float) -> Row | _UnbalancedCarton:
    items = req["items"]
    alpha = Decimal(req["alpha"])
    fixed = "max_containers" not in req
    maximum = req.get("max_containers", len(req["bins"]))
    catalog = {b["box_type"]: b for b in req["bins"]}
    stock = Counter(b["box_type"] for b in req["bins"])
    if not fixed:
        stock = Counter(dict.fromkeys(catalog, maximum))
    unweighed = [i for i in items if not i.get("weight_g")]
    if unweighed and (
        any(i.get("max_above_g") is not None for i in unweighed)
        or all(box_requires_weight(b["rule"]) for b in catalog.values())
        or (maximum == 1 and any(i.get("max_above_g") is not None for i in items))
    ):
        return failure("INVALID_INPUT", "启用重量约束后必须提供同箱所有货物的单件重量")

    if fixed and sum(i["qty"] for i in items) < maximum:
        return failure("INFEASIBLE", "货物件数少于指定箱数")
    boxes = [dict(b, quantity=stock[bid]) for bid, b in catalog.items()]
    status, packed = pack_containers(
        boxes,
        items,
        seconds,
        alpha=alpha,
        max_containers=maximum,
        strategy=req.get("strategy", "boxes"),
        fixed=fixed,
    )
    if status != "FEASIBLE":
        if status == "UNKNOWN" and fixed and len(boxes) == 1:
            for sap, limit in boxes[0]["limits"].items():
                total = sum(i["qty"] for i in items if i["sap_code"] == sap)
                if limit is not None and total > limit * maximum:
                    return failure("INFEASIBLE", "超过单箱数量上限")
        messages = {
            "INVALID_INPUT": "箱体尺寸或货物参数超出 Packvium 支持范围",
            "VALIDATION_FAILED": "Packvium 布局未通过校验",
            "INFEASIBLE": "当前箱型和限制下无法装入全部货物",
        }
        return failure(status, messages.get(status, "Packvium 未找到通过约束的完整布局"))
    used = Counter(bid for bid, _ in packed)
    if not used or not used <= stock or not used.keys() <= catalog.keys() or len(packed) > maximum:
        return failure("VALIDATION_FAILED", "箱型或箱数不符")
    if fixed and used != stock:
        return failure("UNKNOWN", "Packvium 未使用全部指定箱，请调整箱数")
    counts = Counter(row["type"] for _, rows in packed for row in rows)
    if counts != Counter({k: item["qty"] for k, item in enumerate(items)}):
        return failure("VALIDATION_FAILED", "订单行件数不符")

    result = []
    masses = [i.get("weight_g") or 0 for i in items]
    for bid, placed in packed:
        if not placed:
            return failure("VALIDATION_FAILED", "存在空箱")
        b = catalog[bid]
        size: Size = b["size"]
        rule = b["rule"]
        assigned = Counter(row["type"] for row in placed)
        subset = [dict(item, qty=assigned[k]) for k, item in enumerate(items)]
        counts_by_sap = Counter(items[row["type"]]["sap_code"] for row in placed)
        if any(
            limit is not None and counts_by_sap[sap] > limit for sap, limit in b["limits"].items()
        ):
            return failure("VALIDATION_FAILED", "超过单箱数量上限")
        weighted = all(masses[k] for k in assigned)
        if not weighted and (
            box_requires_weight(rule)
            or any(items[k].get("max_above_g") is not None for k in assigned)
        ):
            return failure("INVALID_INPUT", "启用重量约束后必须提供同箱所有货物的单件重量")
        weight = sum(masses[k] * n for k, n in assigned.items())
        if rule.get("max_payload_g") and weight > rule["max_payload_g"]:
            return failure("VALIDATION_FAILED", "超过箱体载重")
        if sum(prod(items[k]["size"]) * n for k, n in assigned.items()) > alpha * prod(size):
            return failure("VALIDATION_FAILED", "超过有效容积")
        error = validate(size, subset, placed)
        if error:
            return failure("VALIDATION_FAILED", error)
        offset = rule.get("max_offset_mm")
        if offset is not None:
            # One rigid translation preserves every relative position and support.
            placed = balance(size, placed, masses)
            if not within_offset(size, placed, masses, offset):
                return _UnbalancedCarton(bid)
        if not load_ok(placed, subset, masses):
            return failure("VALIDATION_FAILED", "超过货物上方承重限制")
        info = metrics(size, placed, float(alpha))
        measures = masses if weighted else [prod(s["size"]) for s in subset]
        info.update(placement_profile(placed, measures).metrics_mm())
        info["max_stack_layers"] = max(row["layer"] for row in placed)
        if weighted:
            center = [v / 100 for v in mass_center(placed, masses)]
            info.update(center_of_gravity_mm=center, packed_weight_g=weight)
        output: list[Row] = []
        for step, r in enumerate(placed, 1):
            spec = subset[r["type"]]
            line = spec["line"]
            output.append(
                dict(
                    instance_id=f"{line}-{r['sequence']}",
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
                engine=ENGINE,
                metrics=info,
                placements=output,
                checks=dict(
                    bounds="PASS",
                    collision="PASS",
                    rotation="PASS",
                    support="PASS",
                    same_sku_stack="PASS",
                    single_support="PASS",
                    top_loading="PASS",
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


def selection_problem(
    ctx: Row, unit: Row, sid: str, geo: dict[Any, Any], rates: dict[Any, Any]
) -> Row:
    boxes = [dict(box_id=bid, n=1) for supplier, bid in sorted(geo) if supplier == sid]
    return problem(ctx, unit, sid, boxes, rates=rates)


def select_verified(
    ctx: Row,
    unit: Row,
    sid: str,
    caps: dict[str, int],
    geo: dict[Any, Any],
    rates: dict[Any, Any],
    *,
    seconds: float = 2,
    cancel: Any = None,
) -> tuple[Row | None, str]:
    req = selection_problem(ctx, unit, sid, geo, rates)
    result = ctx["worker"].run(req, seconds, cancel)
    if result["status"] != "FEASIBLE":
        return None, result["status"]
    counts = Counter(b["box_type"] for b in result["bins"])
    return selection_plan(unit, sid, caps, geo, tuple(sorted(counts.items()))), "FEASIBLE"


def selection_plan(
    unit: Row,
    sid: str,
    caps: dict[str, int],
    geo: dict[Any, Any],
    counts: tuple[tuple[str, int], ...],
) -> Row:
    usable = sum(geo[sid, b]["usable_volume_l"] * n for b, n in counts)
    utilization = Decimal(unit["total_volume_l"]) / usable
    capacity = sum(caps.get(b, 0) * n for b, n in counts)
    mixed = len({i["sap_code"] for i in unit["lines"]}) > 1
    ratio = utilization if mixed or not capacity else Decimal(unit["qty"]) / capacity
    return dict(
        boxes=list(counts),
        n_boxes=sum(n for _, n in counts),
        load_rate=ratio.quantize(Decimal(".01"), rounding=ROUND_HALF_UP),
        volume_utilization=utilization,
        volume_verified=True,
        volume_usable_l=usable,
    )


def alternatives(
    ctx: Row,
    units: list[Row],
    proposal: Row,
    rates: dict[Any, Any],
    *,
    deadline: float,
    cancel: Any,
) -> Iterator[Row]:
    """Ask Packvium for alternative stock, leaving all other segments unchanged."""
    from alds.application.master_data import capacities, priced_boxes

    if proposal.get("manually_adjusted") or not proposal.get("complete"):
        return
    sid = proposal["supplier_id"]
    for unit in units:
        geo = priced_boxes(ctx, unit, sid, rates)
        current = next(line for line in proposal["lines"] if line["unit_id"] == unit["unit_id"])
        for b in current["boxes"]:
            geo.pop((sid, b["box_id"]), None)
        while geo and not cancel.is_set() and monotonic() < deadline:
            plan, _ = select_verified(
                ctx,
                unit,
                sid,
                capacities(ctx, unit, sid, geo),
                geo,
                rates,
                seconds=min(2, deadline - monotonic()),
                cancel=cancel,
            )
            if not plan:
                break
            for bid, _ in plan["boxes"]:
                geo.pop((sid, bid))
            line = engine.price_unit(unit, plan, sid, ctx["volume_map"], rates, ctx["cfg"], [])
            if line["amount"] is None:
                continue
            lines = [line if old is current else old for old in proposal["lines"]]
            amount = sum(Decimal(entry["amount"]) for entry in lines)
            yield dict(supplier_id=sid, lines=lines, total_amount=str(amount), alternative=True)
