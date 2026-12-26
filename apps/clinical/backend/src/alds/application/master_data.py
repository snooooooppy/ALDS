"""Build the pricing and geometry indexes once for a frozen simulation."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from alds.domain import engine as B
from alds.domain import master as M
from alds.domain import packing as V
from alds.domain.duration import DurationRules
from alds.shared.errors import AppError

Row = dict[str, str]


def has_dimensions(row: Row) -> bool:
    try:
        return all(d.is_finite() and d > 0 for d in M.dims(row))
    except (KeyError, InvalidOperation, TypeError):
        return False


def _positive(value: str) -> Decimal | None:
    try:
        number = Decimal(value)
    except (InvalidOperation, TypeError):
        return None
    return number if number.is_finite() and number > 0 else None


@dataclass(frozen=True)
class RouteIssue:
    master: Literal["geo", "quotes"]
    message: str


def _route_issue(box: Row | None, quote: Row) -> RouteIssue | None:
    if box is None:
        return RouteIssue("geo", "请补充同供应商、箱型和温区的箱型规格")
    if box.get("enabled") == "0":
        return RouteIssue("geo", "该供应商、箱型和温区的规格已停用")
    if not has_dimensions(box):
        return RouteIssue("geo", "请补齐箱型有效内尺寸")
    if _positive(quote.get("unit_price", "")) is None:
        return RouteIssue("quotes", "请维护有效的每箱价格")
    if _positive(quote.get("duration_hours", "")) is None:
        return RouteIssue("quotes", "请维护报价的线路时效")
    return None


def blocked_counts(data: dict[str, list[Row]]) -> dict[str, int]:
    """Use the solver's eligibility checks when reporting readiness on the home page."""
    boxes = {M.business_key("geo", r): r for r in data["geo"]}
    return {
        "pv": sum(not has_dimensions(r) for r in data["pv"]),
        "geo": sum(r.get("enabled") != "0" and not has_dimensions(r) for r in data["geo"]),
        "quotes": sum(
            _route_issue(boxes.get(M.business_key("geo", q)), q) is not None for q in data["quotes"]
        ),
    }


def prepare(
    data: dict[str, list[Row]],
    lines: list[Row],
    cfg: V.VolumeRuleConfig,
    alpha: str,
    temperatures: list[str],
    *,
    duration_limit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    for line in lines:
        line["zone_raw"] = M.zone_input(line["zone_raw"])
    # Older CAP snapshots can still contain supplier aliases. Check for collisions before indexing.
    cap_rows = M.normalized_limits(data.get("cap", []))
    products = [
        dict(r, dim_unit="mm", volume_l_per_unit=str(M.liters(r)))
        for r in data["pv"]
        if has_dimensions(r)
    ]
    boxes = {M.business_key("geo", row): row for row in data["geo"]}
    geo_rows = [
        dict(r, dim_unit="mm", nominal_volume_l=str(M.liters(r)), volume_threshold_factor=alpha)
        for r in boxes.values()
        if r.get("enabled") != "0" and has_dimensions(r)
    ]
    zones = {
        (B.zone_key_from_raw(M.zone_input(t)) or ("label", t)): (t, t, t == "干冰")
        for t in temperatures
    }
    geo: dict[str, dict[Any, Any]] = {}
    for temp in temperatures:
        subset = [r for r in geo_rows if r["temperature"] == temp]
        geo[temp] = V.build_box_geo_index(subset, [])
        for r in subset:
            geo[temp][r["supplier_id"], r["box_id"]]["usable_volume_l"] = M.liters(r) * Decimal(
                alpha
            )
    # Keep even blocked routes in the city index so review shows the actual data gap.
    regions: dict[str, str] = {}
    rates = []
    mapping = {}
    routes: dict[tuple[str, str, str, str], dict[str, RouteIssue | None]] = defaultdict(dict)
    restrictions = DurationRules(duration_limit)
    for q in data["quotes"]:
        sid, temp, bid = q["supplier_id"], q["temperature"], q["box_id"]
        origin, dest = M.city(q["origin_city"]), M.city(q["dest_city"])
        regions[origin], regions[dest] = origin, dest
        issue = _route_issue(boxes.get(M.business_key("geo", q)), q)
        if issue is None and (reason := restrictions.exclusion(sid, bid, q["duration_hours"])):
            issue = RouteIssue("quotes", reason)
        routes[sid, temp, origin, dest][bid] = issue
        if issue is None:
            mapping[sid, temp, bid] = bid
            rates.append(
                dict(
                    q,
                    origin_city=origin,
                    dest_city=dest,
                    price_zone_group_id=temp,
                    volume_band_id=bid,
                )
            )
    return dict(
        cfg=cfg,
        region_dict=regions,
        zone_registry=zones,
        pv_rows=products,
        geo_rows=geo_rows,
        line_rows=lines,
        cap_rows=cap_rows,
        volume_map=mapping,
        rates=rates,
        box_routes=dict(routes),
        suppliers=sorted({r["supplier_id"] for r in data["geo"]}),
        geo_by_zone=geo,
        capacity_source_map={},
        capacity_notes=[],
        alpha=alpha,
        default_origin=cfg.default_origin_city,
        limits={
            (r["supplier_id"], r["box_id"], r["sap_code"]): int(r["max_qty"]) for r in cap_rows
        },
        products={r["sap_code"]: r for r in products},
    )


def route_issues(
    ctx: dict[str, Any], sid: str, zone: str, origin: str, dest: str
) -> list[RouteIssue]:
    options = ctx["box_routes"].get((sid, zone, origin, dest), {})
    grouped: dict[RouteIssue, list[str]] = defaultdict(list)
    for bid, issue in options.items():
        if issue is not None:
            grouped[issue].append(bid)
    return [
        RouteIssue(issue.master, f"{sid} {'、'.join(boxes)} {issue.message}")
        for issue, boxes in grouped.items()
    ]


def require_eligible(ctx: dict[str, Any], unit: dict[str, Any], sid: str, bid: str) -> None:
    """A price override never supplies a missing route or extends a box's lifetime."""
    route = (sid, unit["zone_id"], unit["origin_city"], unit["dest_city"])
    options = ctx["box_routes"].get(route, {})
    if bid not in options:
        raise AppError("BOX_NO_QUOTE", f"{sid} {bid} 缺少本线路和温区的报价及线路时效", 422)
    if issue := options[bid]:
        raise AppError("BOX_INELIGIBLE", f"{sid} {bid} {issue.message}", 422)


def priced_boxes(
    ctx: dict[str, Any], unit: dict[str, Any], sid: str, rates: dict[Any, Any]
) -> dict[Any, Any]:
    """Only rank boxes that can be priced on this exact route."""
    return {
        (supplier, box): spec
        for (supplier, box), spec in ctx["geo_by_zone"][unit["zone_id"]].items()
        if supplier == sid
        and (sid, unit["group_id"], box, unit["origin_city"], unit["dest_city"]) in rates
    }


def capacities(
    ctx: dict[str, Any], unit: dict[str, Any], sid: str, geo: dict[Any, Any]
) -> dict[str, int]:
    result = {}
    products = {line["sap_code"] for line in unit["lines"]}
    smallest = min(Decimal(line["volume_l_per_unit"]) for line in unit["lines"])
    for (supplier, box), g in geo.items():
        if supplier != sid:
            continue
        qty = int(g["usable_volume_l"] // Decimal(unit["v_max"]))
        # Display estimate only. Packvium enforces per-SAP limits on actual allocations.
        if len(products) == 1:
            limit = ctx["limits"].get((sid, box, next(iter(products))))
            if limit is not None:
                qty = min(qty, limit)
        elif not qty:
            qty = int(g["usable_volume_l"] // smallest)
        if qty > 0:
            result[box] = qty
    return result


@dataclass(frozen=True)
class OrderIssue:
    row: int
    field: Literal[
        "drug_sap", "unit", "hospital_city", "zone_raw", "hospital_address", "arrival_time"
    ]
    message: str
    master: Literal["pv", "quotes", "geo", "zones"] | None


def _arrival_key(value: str) -> str:
    """Normalize ordinary spreadsheet timestamps, preserving free-text delivery windows."""
    text = " ".join(value.split())
    if not text:
        return ""
    date = text.replace("/", "-")
    # A date alone does not specify a midnight delivery.
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(date.replace("T", " "), fmt).strftime(
                fmt if "%H" not in fmt else "%Y-%m-%d %H:%M:%S"
            )
        except ValueError:
            continue
    return text


def order_gaps(
    ctx: dict[str, Any],
    suppliers: list[str],
    *,
    issues: list[OrderIssue] | None = None,
) -> dict[str, list[str]]:
    """Group data gaps by ticket so even a valid sibling line cannot be shipped alone."""
    gaps: dict[str, list[str]] = defaultdict(list)
    routes: dict[tuple[str, str], set[str]] = defaultdict(set)
    origin = ctx["default_origin"]
    selected = set(suppliers)
    for rate in ctx["rates"]:
        if rate["origin_city"] == origin and rate["supplier_id"] in selected:
            routes[rate["temperature"], rate["dest_city"]].add(rate["supplier_id"])
    available = {
        zone: {s for s, _ in boxes} & selected for zone, boxes in ctx["geo_by_zone"].items()
    }
    units: dict[str, set[str]] = defaultdict(set)
    addresses: dict[str, set[str]] = defaultdict(set)
    arrivals: dict[str, set[str]] = defaultdict(set)
    for line in ctx["line_rows"]:
        if line["unit"]:
            units[line["sap_code"]].add(line["unit"])
        raw = line.get("_raw_order", {})
        if address := " ".join(raw.get("hospital_address", "").split()):
            addresses[line["order_id"]].add(address)
        if arrival := _arrival_key(raw.get("arrival_time", "")):
            arrivals[line["order_id"]].add(arrival)
    priced: dict[str, set[str]] = {}
    missing_route: set[str] = set()
    ticket_rows: dict[str, list[int]] = defaultdict(list)

    def report(oid: str, issue: OrderIssue) -> None:
        gaps[oid].append(f"第 {issue.row} 行 {issue.message}")
        if issues is not None:
            issues.append(issue)

    for line in ctx["line_rows"]:
        oid = line["order_id"]
        row = int(line["line_no"])
        ticket_rows[oid].append(row)
        if len(addresses[oid]) > 1:
            report(
                oid,
                OrderIssue(
                    row, "hospital_address", "同票收货地址不一致，请核对医院地址或拆票", None
                ),
            )
        if len(arrivals[oid]) > 1:
            report(
                oid,
                OrderIssue(row, "arrival_time", "同票到货时间不一致，请核对到货时间或拆票", None),
            )
        sap = line["sap_code"]
        if sap not in ctx["products"]:
            report(oid, OrderIssue(row, "drug_sap", f"缺少产品尺寸 {sap}，请维护产品尺寸", "pv"))
        if len(units[sap]) > 1:
            report(oid, OrderIssue(row, "unit", f"{sap} 包装单位冲突，请核对订单", None))
        city = line["dest_city"]
        dest, _ = B.norm_city(city, ctx["region_dict"])
        if not dest:
            action = (
                "请填写具体城市"
                if city.endswith(("省", "自治区"))
                else "请核对城市并维护供应商报价"
            )
            report(
                oid, OrderIssue(row, "hospital_city", f"无法匹配城市 {city}，{action}", "quotes")
            )
        hit = B.norm_zone_token(line["zone_raw"], ctx["zone_registry"])
        if not hit or len(B.split_zone_raw(line["zone_raw"])) != 1:
            report(
                oid,
                OrderIssue(
                    row,
                    "zone_raw",
                    f"请核对订单并维护适用温区 {line['_raw_order']['zone_raw']}",
                    "zones",
                ),
            )
            continue
        zone = hit[0]
        if not dest:
            continue
        candidates = routes[zone, dest]
        priced.setdefault(oid, selected.copy()).intersection_update(candidates)
        if candidates:
            continue
        missing_route.add(oid)
        problems = [
            issue
            for sid in sorted(selected)
            for issue in route_issues(ctx, sid, zone, origin, dest)
        ]
        if not problems:
            if not available[zone]:
                problems.append(RouteIssue("geo", "无可用箱型，请维护箱型规格和有效内尺寸"))
            else:
                problems.append(RouteIssue("quotes", "请维护供应商报价和线路时效"))
        for problem in problems:
            message = f"{origin} 至 {dest} {zone} {problem.message}"
            field: Literal["zone_raw", "hospital_city"] = (
                "zone_raw" if problem.master == "geo" else "hospital_city"
            )
            report(oid, OrderIssue(row, field, message, problem.master))
    for oid, options in priced.items():
        # Distinguish a missing route from disjoint carriers, even when dimensions are missing.
        if options or oid in missing_route:
            continue
        message = "请维护同一供应商覆盖整票温区的箱型及报价"
        gaps[oid].append(message)
        if issues is not None:
            issues.extend(OrderIssue(i, "zone_raw", message, "quotes") for i in ticket_rows[oid])
    return dict(gaps)


def check_orders(ctx: dict[str, Any]) -> list[str]:
    gaps = order_gaps(ctx, ctx["suppliers"])
    return [f"{oid} · {message}" for oid, messages in gaps.items() for message in messages]


def duration_impact(geo: list[Row], quotes: list[Row], limit: dict[str, Any]) -> dict[str, Any]:
    boxes = {M.business_key("geo", b): b for b in geo}
    rules = DurationRules(limit)
    impacted: set[tuple[str, ...]] = set()
    remaining: set[tuple[str, ...]] = set()
    excluded = 0
    for q in quotes:
        if _route_issue(boxes.get(M.business_key("geo", q)), q):
            continue
        route = (
            q["supplier_id"],
            M.city(q["origin_city"]),
            M.city(q["dest_city"]),
            q["temperature"],
        )
        if rules.exclusion(q["supplier_id"], q["box_id"], q["duration_hours"]):
            excluded += 1
            impacted.add(route)
        else:
            remaining.add(route)
    blocked = sorted(impacted - remaining)
    return dict(
        excluded=excluded,
        routes=len(impacted),
        blocked=len(blocked),
        examples=[f"{sid} · {origin} → {dest} · {zone}" for sid, origin, dest, zone in blocked[:3]],
        warnings=rules.warnings(),
    )


def lost_routes(
    previous: dict[str, list[Row]],
    current: dict[str, list[Row]],
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> list[str]:
    """Compare the actual sets of serviceable routes, including changes to boxes and prices."""

    def usable(data: dict[str, list[Row]], limit: dict[str, Any] | None) -> set[tuple[str, ...]]:
        boxes = {M.business_key("geo", b): b for b in data["geo"]}
        rules = DurationRules(limit)
        return {
            (q["supplier_id"], M.city(q["origin_city"]), M.city(q["dest_city"]), q["temperature"])
            for q in data["quotes"]
            if not _route_issue(boxes.get(M.business_key("geo", q)), q)
            and not rules.exclusion(q["supplier_id"], q["box_id"], q["duration_hours"])
        }

    return [
        f"{sid} · {origin} → {dest} · {zone}"
        for sid, origin, dest, zone in sorted(usable(previous, before) - usable(current, after))
    ]
