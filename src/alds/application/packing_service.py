"""Translate shipment requirements for Packvium and verify the result before billing."""

import json
import zlib
from collections import Counter
from collections.abc import Iterator
from decimal import ROUND_HALF_UP, Decimal
from math import prod
from time import monotonic
from typing import Any

from alds.adapters.solvers.packvium_adapter import ENGINE, pack_containers
from alds.config.constants import PACKING_ITEM_LIMIT
from alds.domain import engine, master
from alds.domain.packing3d.geometry import (
    Row,
    Size,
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
from alds.domain.packing3d.layers import DEFAULT_ROTATIONS, UPRIGHT


def _ordered_lines(unit: Row) -> list[Row]:
    # Stable input across spreadsheet reordering. The original line stays on every item.
    return sorted(unit["lines"], key=lambda line: (line["sap_code"], int(line["qty"])))


def max_box_count(unit: Row) -> int:
    """Each nonempty carton needs at least one item from this temperature segment."""
    return int(unit["qty"])


def problem(
    ctx: Row, unit: Row, sid: str, boxes: list[Row], *, rates: dict[Any, Any] | None = None
) -> Row:
    """With route rates, supply available stock. Without rates, freeze the exact bill."""
    zone = unit["zone_id"]
    maximum = max_box_count(unit)
    if rates is None and sum(int(row["n"]) for row in boxes) > maximum:
        return {}
    geo = ctx["geo_by_zone"][zone]
    rules = ctx.get("rules", {})
    items = []
    for line in _ordered_lines(unit):
        sap = line["sap_code"]
        spec = rules.get("products", {}).get(sap, {})
        size = tuple(int(d * 100) for d in master.dims(ctx["products"][sap]))
        items.append(
            dict(
                sap_code=sap,
                line=line["line_no"],
                size=size,
                qty=int(line["qty"]),
                **{"rotations": DEFAULT_ROTATIONS, **spec},
            )
        )
    bins: list[Row] = []
    for row in boxes:
        bid = row["box_id"]
        if (sid, bid) not in geo or not 1 <= int(row["n"]) <= maximum:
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
        if rates is not None:
            rate = rates.get((sid, unit["group_id"], bid, unit["origin_city"], unit["dest_city"]))
            if rate is None or rate["price"] <= 0:
                continue
            # The solver accepts integer costs. Preserve supplier prices to 0.001 yuan.
            box["cost_minor"] = int(rate["price"] * 1000)
        else:
            # Keep the exact bill compact even for thousands of identical cartons.
            box["quantity"] = int(row["n"])
        bins.append(box)
    request: Row = dict(
        bins=bins,
        items=items,
        alpha=ctx["alpha"],
        temperature=zone,
        supplier=sid,
        unit_id=unit["unit_id"],
    )
    if rates is not None:
        request["max_containers"] = maximum
    return request


def failure(status: str, message: str) -> Row:
    return dict(status=status, message=message, bins=[])


def failure_details(result: Row) -> Row:
    """Keep business diagnostics and native termination, never expose worker exceptions."""
    code = result["status"]
    termination = result.get("termination")
    if code == "ENGINE_ERROR":
        message = "装箱计算进程异常，请重试"
    elif code == "INFEASIBLE":
        message = "当前箱型和限制下无法装入全部货物，请核对尺寸、数量和箱数上限"
    elif code == "VALIDATION_FAILED" and result.get("message") == "重心偏移超限":
        message = "候选布局重心偏移超限，未找到符合要求的布局，可人工指定其他箱型复核"
    elif code == "UNKNOWN" and termination in ("time_limit", "effort_limit"):
        limit = "计算时限" if termination == "time_limit" else "计算工作量上限"
        message = f"达到{limit}，未找到完整布局，可重试或人工指定箱型和箱数"
    else:
        message = result.get("message") or "未找到通过校验的完整布局，请核对装箱条件"
    return dict(code=code, message=message, termination=termination)


def _parallel_limit(item: Row, size: Size) -> int | None:
    """Upper bound for identical long packages whose columns cannot cross.

    Each column has a fixed footprint. If even the narrowest edge plus the
    shortest long edge exceeds both floor dimensions, perpendicular columns
    must intersect. Parallel columns share one strip across the box.
    """
    turns = [oriented(item["size"], r) for r in item["rotations"]]
    options = [(max(x, y), min(x, y), z) for x, y, z in turns if fits((x, y, z), size)]
    if not options:
        return 0
    span = max(size[:2])
    if min(t[0] for t in options) + min(t[1] for t in options) <= span:
        return None
    # Relax direction and ignore any stack limits. Every column of width w
    # holds at most floor(H/z) copies, so this density bound is conservative.
    return max(span * (size[2] // z) // w for _, w, z in options)


def _can_try_single(req: Row, box: Row) -> bool:
    size, rule = box["size"], box["rule"]
    counts: Counter[str] = Counter()
    volume = weight = 0
    for item in req["items"]:
        limit = _parallel_limit(item, size)
        if limit is not None and item["qty"] > limit:
            return False
        counts[item["sap_code"]] += item["qty"]
        volume += prod(item["size"]) * item["qty"]
        weight += (item.get("weight_g") or 0) * item["qty"]
    if volume > Decimal(req["alpha"]) * prod(size):
        return False
    if rule.get("max_payload_g") is not None and weight > rule["max_payload_g"]:
        return False
    return not any(
        limit is not None and counts[sap] > limit for sap, limit in box["limits"].items()
    )


def cost_bound(req: Row, result: Row) -> int:
    """Lower bound in thousandths of a yuan, on the unrestricted catalog only."""
    boxes = req["bins"]
    cheapest = min(b["cost_minor"] for b in boxes)
    if cheapest <= 0:
        return 0
    # In any multi-carton solution the largest carton must be able to
    # accommodate at least the average volume. Price the rest at the minimum.
    volume = sum(prod(i["size"]) * i["qty"] for i in req["items"])
    bounds = []
    # Count equal-volume goods exactly. Otherwise round capacities UP to a grid. Even
    # the cheapest unbounded mix in this relaxation must be paid for.
    unit_volumes = {prod(i["size"]) for i in req["items"]}
    exact = len(unit_volumes) == 1 and sum(i["qty"] for i in req["items"]) <= 2048
    step = next(iter(unit_volumes)) if exact else max(1, (volume + 255) // 256)
    needed = (volume + step - 1) // step
    options = []
    for box in boxes:
        price = box["cost_minor"]
        if box["box_type"] not in result.get("excluded_singles", ()) and _can_try_single(req, box):
            bounds.append(price)
        capacity = int(Decimal(req["alpha"]) * prod(box["size"]))
        if capacity and req.get("max_containers", 1) > 1:
            units = capacity // step if exact else (capacity + step - 1) // step
            if units:
                options.append((units, price))
            n = max(2, (volume + capacity - 1) // capacity)
            bounds.append(price + (n - 1) * cheapest)
    if options and volume > max(int(Decimal(req["alpha"]) * prod(b["size"])) for b in boxes):
        dp = [0]
        for units in range(1, needed + 1):
            dp.append(min(price + dp[max(0, units - cap)] for cap, price in options))
        cheapest = max(cheapest, dp[-1])
    # lowest_cost starts with unpacked count, then total price. Later
    # components (box count, unused volume, height) cannot improve that price.
    native = (result.get("optimality") or {}).get("lower_bound") or []
    floor = native[1] if len(native) >= 2 and native[0] == 0 else 0
    return max(cheapest, min(bounds, default=cheapest), floor, result.get("catalog_floor", 0))


def minimum_cost_confirmed(req: Row, result: Row) -> bool:
    if result["status"] != "FEASIBLE" or not result["bins"]:
        return False
    prices = {b["box_type"]: b["cost_minor"] for b in req["bins"]}
    total = sum(prices[b["box_type"]] for b in result["bins"])
    return total > 0 and (
        total == cost_bound(req, result)
        or (result.get("optimality") or {}).get("code") == "proven_optimal"
    )


def solve(req: Row, seconds: float = 2) -> Row:
    if not req or not req["bins"] or not req["items"]:
        return failure("INVALID_INPUT", "箱型、尺寸或货物缺失")
    if sum(i["qty"] for i in req["items"]) > PACKING_ITEM_LIMIT:
        return failure("UNKNOWN", f"单温区超过 {PACKING_ITEM_LIMIT} 件")
    if req.get("search_stage"):
        return _solve_stock(req, seconds)
    # A larger search space can displace a cheaper upright solution within
    # Packvium's effort budget. Keep that solution as an incumbent.
    if not any(tuple(i["rotations"]) == DEFAULT_ROTATIONS for i in req["items"]):
        return _search(req, seconds)
    upright = [
        dict(i, rotations=UPRIGHT) if tuple(i["rotations"]) == DEFAULT_ROTATIONS else i
        for i in req["items"]
    ]
    start = monotonic()
    baseline = _search(dict(req, items=upright), seconds)
    if baseline["status"] != "FEASIBLE":
        remaining = seconds - (monotonic() - start)
        if remaining <= 0:
            return failure("UNKNOWN", "计算超时，尚未验证侧放")
        return _search(req, remaining)

    # Recheck the price bound with every permitted rotation.
    # Fixed inventory only needs a verified layout. Preview still tries all turns.
    baseline.pop("optimality", None)
    if "max_containers" not in req:
        return baseline
    prices = {b["box_type"]: b["cost_minor"] for b in req["bins"]}

    volumes = {b["box_type"]: prod(b["size"]) for b in req["bins"]}

    def cost(result: Row) -> tuple[int, int, int]:
        ids = [b["box_type"] for b in result["bins"]]
        return sum(prices[k] for k in ids), len(ids), sum(volumes[k] for k in ids)

    bound = cost(baseline)
    if bound[1] == 1 and minimum_cost_confirmed(req, baseline):
        return baseline
    remaining = seconds - (monotonic() - start)
    if remaining <= 0:
        return baseline
    expanded = _search(req, remaining)
    if expanded["status"] == "FEASIBLE" and cost(expanded) < bound:
        return expanded
    if expanded.get("single_attempts"):
        baseline["expanded_attempts"] = expanded["single_attempts"]
    if expanded.get("optimality") and cost_bound(req, expanded) == bound[0]:
        # The expanded request, not the restricted incumbent, supplied this bound.
        baseline["catalog_floor"] = bound[0]
    return baseline


def _search(req: Row, seconds: float) -> Row:
    boxes = req["bins"]
    if len(boxes) < 2 or not req.get("max_containers") or seconds <= 0:
        return _solve_stock(req, seconds)

    prices = {b["box_type"]: b.get("cost_minor", 0) for b in boxes}
    low, high = min(prices.values()), max(prices.values())
    if low <= 0 or low == high:
        return _solve_stock(req, seconds)

    # Give cheaper singles a chance in price order before expensive stock consumes
    # the search budget. A timeout is not evidence that a cheaper carton fails.
    start = monotonic()
    incumbent = None
    attempts: list[Row] = []
    candidates = sorted(
        (b for b in boxes if b["cost_minor"] < high and _can_try_single(req, b)),
        key=lambda b: (b["cost_minor"], prod(b["size"]), b["box_type"]),
    )
    for index, box in enumerate(candidates):
        remaining = seconds / 2 - (monotonic() - start)
        if remaining <= 0:
            break
        # Each remaining price candidate gets a share. Unused time rolls over.
        probe = _solve_stock(
            dict(req, bins=[box], max_containers=1), remaining / (len(candidates) - index)
        )
        if probe["status"] != "FEASIBLE":
            attempts.append(
                dict(
                    box=box["box_type"],
                    status=probe["status"],
                    termination=probe.get("termination"),
                    refusals=probe.get("refusals", []),
                )
            )
            continue
        probe.pop("optimality", None)
        if attempts:
            probe["single_attempts"] = attempts
        if minimum_cost_confirmed(req, probe):
            return probe
        incumbent = probe
        break

    result = _solve_stock(req, max(0, seconds - (monotonic() - start)))
    if attempts:
        result["single_attempts"] = attempts
    if incumbent is None:
        return result
    if result["status"] == "FEASIBLE":
        cost = sum(prices[b["box_type"]] for b in result["bins"])
        volumes = {b["box_type"]: prod(b["size"]) for b in boxes}
        volume = sum(volumes[b["box_type"]] for b in result["bins"])
        key = incumbent["bins"][0]["box_type"]
        if (cost, len(result["bins"]), volume) <= (prices[key], 1, volumes[key]):
            return result
    return incumbent


def _solve_stock(req: Row, seconds: float) -> Row:
    items = req["items"]
    alpha = Decimal(req["alpha"])
    fixed = "max_containers" not in req
    catalog = {b["box_type"]: b for b in req["bins"]}
    if fixed:
        stock: Counter[str] = Counter()
        for b in req["bins"]:
            stock[b["box_type"]] += b.get("quantity", 1)
        maximum = stock.total()
    else:
        maximum = req["max_containers"]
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
    status, packed, facts = pack_containers(
        boxes,
        items,
        seconds,
        alpha=alpha,
        max_containers=maximum,
        fixed=fixed,
        stage=req.get("search_stage", 0),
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
        message = facts.get("message") or messages.get(status, "Packvium 未找到通过约束的完整布局")
        return {**facts, **failure(status, message)}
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
        if offset is not None and not within_offset(size, placed, masses, offset):
            return failure("VALIDATION_FAILED", "重心偏移超限")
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
                    aligned_stack="PASS",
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
    return dict(status="FEASIBLE", bins=result, **facts)


def _replay(unit: Row, saved: Row) -> list[Row]:
    """Rebind a shared verified layout to the current ticket without moving anything."""
    lines = [str(line["line_no"]) for line in _ordered_lines(unit)]
    bins: list[Row] = json.loads(zlib.decompress(saved["layout"]))

    def local_id(identifier: str) -> str:
        if identifier == "FLOOR":
            return identifier
        index, sequence = identifier.rsplit("-", 1)
        return f"{lines[int(index)]}-{sequence}"

    for box in bins:
        for row in box["placements"]:
            row["instance_id"] = local_id(row["instance_id"])
            row["supported_by"] = [local_id(ref) for ref in row["supported_by"]]
    return bins


def verify_proposal(
    ctx: Row,
    units: list[Row],
    proposal: Row,
    seconds: float = 2,
    cancel: Any = None,
    *,
    save_manual: bool = False,
) -> Row:
    if not proposal.get("under_constraint", True):
        return failure(
            "VALIDATION_FAILED", proposal.get("constraint_reason_cn") or "该方案不符合人工指定条件"
        )
    indexed = {u["unit_id"]: u for u in units}
    lines = proposal["lines"]
    for line in lines:
        if not line.get("boxes") and (issue := line.get("packing_failure")):
            return failure(issue["code"], f"{line['zone_id']} · {issue['message']}")
    if not indexed or len(lines) != len(units) or {r["unit_id"] for r in lines} != set(indexed):
        return failure("INVALID_INPUT", "缺少温区方案")
    bins: list[Row] = []
    for line in lines:
        unit = indexed[line["unit_id"]]
        sid = proposal["supplier_id"]
        saved = ctx.get("verified_layouts", {}).get((unit["unit_id"], sid))
        bill = tuple(sorted((b["box_id"], int(b["n"])) for b in line["boxes"]))
        if saved and saved["counts"] == bill:
            packed = _replay(unit, saved)
        elif line.get("_verified_bins"):
            packed = json.loads(line["_verified_bins"])
        else:
            req = problem(ctx, unit, sid, line["boxes"])
            result = ctx["worker"].run(req, seconds, cancel)
            if result["status"] != "FEASIBLE":
                return result
            packed = result["bins"]
            if save_manual:
                # Store on the private edit snapshot. Undo restores the previous layout too.
                line["_verified_bins"] = json.dumps(packed, separators=(",", ":"))
        for b in packed:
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
            request = selection_problem(ctx, unit, sid, geo, rates)
            result = ctx["worker"].run(request, min(2, deadline - monotonic()), cancel)
            if result["status"] != "FEASIBLE":
                break
            counts = Counter(b["box_type"] for b in result["bins"])
            plan = selection_plan(
                unit, sid, capacities(ctx, unit, sid, geo), geo, tuple(sorted(counts.items()))
            )
            for bid, _ in plan["boxes"]:
                geo.pop((sid, bid))
            line = engine.price_unit(unit, plan, sid, ctx["volume_map"], rates, ctx["cfg"], [])
            if line["amount"] is None:
                continue
            line["_verified_bins"] = json.dumps(result["bins"], separators=(",", ":"))
            lines = [line if old is current else old for old in proposal["lines"]]
            amount = sum(Decimal(entry["amount"]) for entry in lines)
            yield dict(supplier_id=sid, lines=lines, total_amount=str(amount), alternative=True)
