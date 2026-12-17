"""Build the pricing and geometry indexes once for a frozen simulation."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from alds.domain import engine as B
from alds.domain import master as M
from alds.domain import packing as V

Row = dict[str, str]


def carrier_boxes(geo: list[Row], quotes: list[Row]) -> list[Row]:
    # Shared sizes become carrier-specific only for explicitly quoted routes.
    boxes = list(geo)
    linked = {r["box_ref"]: r for r in boxes if r.get("box_ref")}
    existing = {(r["supplier_id"], r.get("box_ref")) for r in boxes}
    for quote in quotes:
        ref = quote.get("box_ref")
        sid = quote["supplier_id"]
        if ref and ref in linked and (sid, ref) not in existing:
            label = "×".join(map(str, M.dims(linked[ref]))) + "mm"
            boxes.append(dict(linked[ref], supplier_id=sid, box_id=label, shared="1"))
            existing.add((sid, ref))
    return [r for r in boxes if r["supplier_id"] != "*"]


def prepare(
    data: dict[str, list[Row]],
    lines: list[Row],
    cfg: V.VolumeRuleConfig,
    alpha: str,
    temperatures: list[str],
) -> dict[str, Any]:
    for line in lines:
        line["zone_raw"] = M.zone_input(line["zone_raw"])
    products = [dict(r, dim_unit="mm", volume_l_per_unit=str(M.liters(r))) for r in data["pv"]]
    boxes = carrier_boxes(data["geo"], data["quotes"])
    geo_rows = [
        dict(
            r, dim_unit="mm", nominal_volume_l=r["billing_volume_l"], volume_threshold_factor=alpha
        )
        for r in boxes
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
    regions = {r[k]: r[k] for r in data["quotes"] for k in ("origin_city", "dest_city")}
    rates = []
    mapping = {}
    by_scope: dict[tuple[str, str], list[Row]] = defaultdict(list)
    for r in geo_rows:
        by_scope[r["supplier_id"], r["temperature"]].append(r)
    for q in data["quotes"]:
        sid, t = q["supplier_id"], q["temperature"]
        low, high = M.bounds(q["volume_range"])
        for box in by_scope[sid, t]:
            if q.get("box_ref"):
                matches = q["box_ref"] == box.get("box_ref")
            else:
                matches = not box.get("shared") and low <= Decimal(box["billing_volume_l"]) <= high
            if matches:
                bid = box["box_id"]
                mapping[sid, t, bid] = bid
                rates.append(dict(q, price_zone_group_id=t, volume_band_id=bid))
    return dict(
        cfg=cfg,
        region_dict=regions,
        zone_registry=zones,
        pv_rows=products,
        geo_rows=geo_rows,
        line_rows=lines,
        cap_rows=data.get("cap", []),
        volume_map=mapping,
        rates=rates,
        suppliers=sorted({r["supplier_id"] for r in data["quotes"]}),
        geo_by_zone=geo,
        capacity_source_map={},
        capacity_notes=[],
        alpha=alpha,
        default_origin=cfg.default_origin_city,
        limits={
            (r["supplier_id"], r["box_id"], r["sap_code"]): int(r["max_qty"])
            for r in data.get("cap", [])
        },
        products={r["sap_code"]: r for r in products},
    )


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
    quantities: dict[str, int] = defaultdict(int)
    for line in unit["lines"]:
        quantities[line["sap_code"]] += line["qty"]
    for (supplier, box), g in geo.items():
        if supplier != sid:
            continue
        qty = int(g["usable_volume_l"] // Decimal(unit["v_max"]))
        # Scalar plans use a conservative capacity at the shipment's SKU proportions.
        # Native search checks exact allocations instead.
        if len(quantities) == 1 or ctx.get("mode") != "enforce_3d":
            for sap, count in quantities.items():
                limit = ctx["limits"].get((sid, box, sap))
                if limit is not None:
                    qty = min(qty, limit * unit["qty"] // count)
        if qty > 0:
            result[box] = qty
    return result


@dataclass(frozen=True)
class OrderIssue:
    row: int
    field: Literal["drug_sap", "unit", "hospital_city", "zone_raw"]
    message: str
    master: Literal["pv", "quotes", "geo", "zones"] | None


def order_gaps(
    ctx: dict[str, Any],
    suppliers: list[str],
    *,
    allow_manual: bool = False,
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
    for line in ctx["line_rows"]:
        if line["unit"]:
            units[line["sap_code"]].add(line["unit"])
    priced: dict[str, set[str]] = {}
    manual: dict[str, set[str]] = {}
    missing_rates: dict[str, list[OrderIssue]] = defaultdict(list)
    ticket_rows: dict[str, list[int]] = defaultdict(list)

    def report(oid: str, issue: OrderIssue, *, blocking: bool = True) -> None:
        if blocking:
            gaps[oid].append(f"第 {issue.row} 行 {issue.message}")
        if issues is not None:
            issues.append(issue)

    for line in ctx["line_rows"]:
        oid = line["order_id"]
        row = int(line["line_no"])
        ticket_rows[oid].append(row)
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
        if not available[zone]:
            report(oid, OrderIssue(row, "zone_raw", f"{zone} 无可用箱型，请维护箱型规格", "geo"))
        if dest:
            candidates = routes[zone, dest]
            priced.setdefault(oid, selected.copy()).intersection_update(candidates)
            manual.setdefault(oid, selected.copy()).intersection_update(available[zone])
            if not candidates:
                missing_rates[oid].append(
                    OrderIssue(
                        row,
                        "hospital_city",
                        f"{origin} 至 {dest} {zone} 请维护供应商报价和计价容积",
                        "quotes",
                    )
                )
    # Preserve explicit manual pricing for a batch with no quoted alternative.
    has_priced = any(options and oid not in gaps for oid, options in priced.items())
    for oid, options in priced.items():
        if options:
            continue
        # A manually priced shipment still needs its original missing rate recorded.
        blocking = not (allow_manual and not has_priced and manual[oid] and oid not in gaps)
        if missing_rates[oid]:
            for issue in missing_rates[oid]:
                report(oid, issue, blocking=blocking)
        else:
            message = "请维护同一供应商覆盖整票温区的箱型及报价"
            if blocking:
                gaps[oid].append(message)
            if issues is not None:
                issues.extend(
                    OrderIssue(i, "zone_raw", message, "quotes") for i in ticket_rows[oid]
                )
    return dict(gaps)


def check_orders(ctx: dict[str, Any]) -> list[str]:
    gaps = order_gaps(ctx, ctx["suppliers"])
    return [f"{oid} · {message}" for oid, messages in gaps.items() for message in messages]
