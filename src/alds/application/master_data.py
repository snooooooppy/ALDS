"""Build the pricing and geometry indexes once for a frozen simulation."""

from collections import defaultdict
from decimal import Decimal
from typing import Any

from alds.domain import engine as B
from alds.domain import master as M
from alds.domain import packing as V

Row = dict[str, str]


def prepare(
    data: dict[str, list[Row]], lines: list[Row], cfg: V.VolumeRuleConfig, alpha: str
) -> dict[str, Any]:
    for line in lines:
        line["zone_raw"] = M.zone_input(line["zone_raw"])
    products = [dict(r, dim_unit="mm", volume_l_per_unit=str(M.liters(r))) for r in data["pv"]]
    geo_rows = [
        dict(
            r, dim_unit="mm", nominal_volume_l=r["billing_volume_l"], volume_threshold_factor=alpha
        )
        for r in data["geo"]
    ]
    zones = {B.zone_key_from_raw(M.zone_input(t)): (t, t, t == "干冰") for t in M.TEMPERATURES}
    geo: dict[str, dict[Any, Any]] = {}
    for temp in M.TEMPERATURES:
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
            if low <= Decimal(box["billing_volume_l"]) <= high:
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


def check_orders(ctx: dict[str, Any]) -> list[str]:
    errors = []
    units: dict[str, set[str]] = defaultdict(set)
    price = B.build_rate_index(ctx["rates"], [], [])
    for line in ctx["line_rows"]:
        tag = f"第 {line['line_no']} 行"
        sap = line["sap_code"]
        if sap not in ctx["products"]:
            errors.append(f"{tag} 缺少产品尺寸 {sap}")
        if line["unit"]:
            units[sap].add(line["unit"])
        hit = B.norm_zone_token(line["zone_raw"], ctx["zone_registry"])
        if not hit:
            errors.append(f"{tag} 无法识别温区 {line['zone_raw']}")
            continue
        t = hit[0]
        boxes = ctx["geo_by_zone"][t]
        if not boxes:
            errors.append(f"{tag} {t} 无可用箱型")
        dest, _ = B.norm_city(line["dest_city"], ctx["region_dict"])
        if not dest:
            errors.append(f"{tag} 无法匹配城市 {line['dest_city']}")
        elif boxes and not any((s, t, b, ctx["default_origin"], dest) in price for s, b in boxes):
            errors.append(f"{tag} {t} 至 {dest} 无可用报价")
    errors.extend(f"{sap} 包装单位冲突" for sap, u in units.items() if len(u) > 1)
    return errors
