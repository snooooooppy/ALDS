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
    load_ok,
    mass_center,
    metrics,
    placement_profile,
    validate,
    within_offset,
)
from alds.domain.packing3d.layers import UPRIGHT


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
                **{"rotations": UPRIGHT, **spec},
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


def solve(req: Row, seconds: float = 2) -> Row:
    if not req or not req["bins"] or not req["items"]:
        return failure("INVALID_INPUT", "箱型、尺寸或货物缺失")
    if sum(i["qty"] for i in req["items"]) > PACKING_ITEM_LIMIT:
        return failure("UNKNOWN", f"单温区超过 {PACKING_ITEM_LIMIT} 件")
    # Packvium receives the complete priced stock once, including cartons that
    # cannot hold the entire order on their own. Manual stock must be used exactly.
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
