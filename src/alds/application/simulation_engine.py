"""模拟上下文与单范围运行（run_scope 的应用层移植）。

领域算法全部来自 alds.domain，不引用 prototype。
"""

from __future__ import annotations

from dataclasses import asdict, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from alds.adapters.persistence.repositories import DatasetSnapshot
from alds.domain import adjustments as ADP
from alds.domain import engine as B
from alds.domain import packing as V
from alds.domain import schema as SCH
from alds.shared.errors import AppError

Q2 = Decimal("0.01")
REQUIRED_KINDS = ("quotes", "geo", "pv", "zones", "region", "allowed_boxes", "volume_map")


def order_id(row: dict[str, Any]) -> str:
    return "|".join(
        str(row.get(key, "") or "").strip() for key in ("plan_id", "center_id", "center_sap")
    )


def orders_to_lines(order_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """35 列英文订单 → 引擎内部品规行（与原型 raw_orders_to_lines 同口径）。"""
    lines: list[dict[str, Any]] = []
    for index, row in enumerate(order_rows, start=1):
        if not any(str(value).strip() for value in row.values()):
            continue
        lines.append(
            {
                "order_id": order_id(row),
                "line_no": str(index),
                "sap_code": str(row.get("drug_sap", "") or "").strip(),
                "drug_name": str(row.get("drug_name", "") or "").strip(),
                "qty": str(row.get("qty", "") or "").strip(),
                "unit": str(row.get("unit", "") or "").strip(),
                "project_id": str(row.get("plan_id", "") or "").strip(),
                "zone_raw": str(row.get("zone_raw", "") or "").strip(),
                "dest_city": str(row.get("hospital_city", "") or "").strip(),
                "origin_override": "",
                "business_date": str(row.get("arrival_time", "") or "")[:10],
                "remark": str(row.get("special_requirement", "") or "").strip(),
                "_raw_order": row,
                "_raw_line": index,
            }
        )
    return lines


def _rows(datasets: dict[str, DatasetSnapshot], kind: str) -> list[dict[str, str]]:
    snapshot = datasets.get(kind)
    return [dict(row) for row in snapshot.rows] if snapshot is not None else []


def build_context(
    datasets: dict[str, DatasetSnapshot],
    order_rows: list[dict[str, Any]],
    origin: str,
    alpha: str,
) -> tuple[dict[str, Any], V.VolumeRuleConfig]:
    missing = [kind for kind in REQUIRED_KINDS if kind not in datasets]
    if missing:
        raise AppError(
            "DATASETS_MISSING",
            "缺少必需数据：" + "、".join(missing),
            409,
            [{"row": None, "field": kind, "value": "missing"} for kind in missing],
        )

    try:
        alpha_value = SCH.validate_alpha(alpha)
    except ValueError as exc:
        raise AppError("ALPHA_INVALID", str(exc), 422) from exc

    cfg = replace(
        V.VolumeRuleConfig(),
        default_origin_city=origin,
        load_threshold_T=SCH.FIXED_T,
    )

    region_dict = {row["raw_city"]: row["standard_city"] for row in _rows(datasets, "region")}
    zone_registry = B.build_zone_registry(_rows(datasets, "zones"))
    pv_rows = _rows(datasets, "pv")
    geo_rows = ADP.inject_alpha(_rows(datasets, "geo"), alpha_value)
    line_rows = orders_to_lines(order_rows)
    cap_rows = _rows(datasets, "cap")

    allowed_by_zone: dict[str, set[str]] = {}
    for row in _rows(datasets, "allowed_boxes"):
        allowed_by_zone.setdefault(row["zone_id"], set()).add(row["box_id"])
    volume_map = {
        (row["supplier_id"], row["price_zone_group_id"], row["box_id"]): row["volume_band_id"]
        for row in _rows(datasets, "volume_map")
    }
    rates = _rows(datasets, "quotes")
    suppliers = sorted({row["supplier_id"] for row in rates})

    geo_index = V.build_box_geo_index(geo_rows, [])
    pv_index = V.build_product_volume_index(pv_rows, [])
    projection = ADP.project_cap_rows(
        cap5=cap_rows,
        line_rows=line_rows,
        geo_idx=geo_index,
        alpha=alpha_value,
        suppliers=suppliers,
        pv_idx=pv_index,
        allowed_by_zone=allowed_by_zone,
    )

    for row in order_rows:
        city = str(row.get("hospital_city", "") or "").strip()
        if city.endswith("市") and len(city) > 2:
            region_dict.setdefault(city, city[:-1])

    ctx: dict[str, Any] = {
        "cfg": cfg,
        "region_dict": region_dict,
        "zone_registry": zone_registry,
        "pv_rows": pv_rows,
        "geo_rows": geo_rows,
        "line_rows": line_rows,
        "cap_rows": projection.cap_rows,
        "allowed_by_zone": allowed_by_zone,
        "volume_map": volume_map,
        "rates": rates,
        "suppliers": suppliers,
        "geo_index": geo_index,
        "capacity_source_map": {
            f"{project_id}|{box_id}": source
            for (project_id, box_id), source in projection.source_map.items()
        },
        "capacity_notes": list(projection.notes),
        "alpha": alpha_value,
        "default_origin": origin,
        "raw_orders": order_rows,
    }
    return ctx, cfg


def run_scope(
    ctx: dict[str, Any], scope: str, suppliers_override: list[str] | None = None
) -> dict[str, Any]:
    """移植自 run_volume_sim.run_scope：任意供应商组合的分配模拟。"""
    cfg = ctx["cfg"]
    issues: list[Any] = []
    rejects: list[Any] = []
    crosscheck: list[Any] = []
    if suppliers_override is None:
        mode, suppliers = V.resolve_scope(scope, ctx["suppliers"])
    else:
        unknown = [supplier for supplier in suppliers_override if supplier not in ctx["suppliers"]]
        if unknown:
            raise AppError(
                "SCOPE_SUPPLIER_UNKNOWN",
                f"供应商不在报价清单中：{unknown}",
                422,
            )
        mode, suppliers = "multi", sorted(set(suppliers_override))

    pv = V.build_product_volume_index(ctx["pv_rows"], issues)
    geo = V.build_box_geo_index(ctx["geo_rows"], issues)
    units, excluded = V.build_ship_units_v2(
        ctx["line_rows"], pv, cfg, ctx["region_dict"], issues, ctx["zone_registry"]
    )
    rate_index = B.build_rate_index(ctx["rates"], [], issues)

    by_order: dict[str, list[dict[str, Any]]] = {}
    for unit in units:
        by_order.setdefault(unit["order_id"], []).append(unit)

    comparisons: list[dict[str, Any]] = []
    for oid in sorted(by_order):
        order_units = sorted(by_order[oid], key=lambda item: item["unit_id"])
        proposals: list[dict[str, Any]] = []
        for supplier_id in suppliers:
            lines: list[dict[str, Any]] = []
            complete = True
            reasons: list[str] = []
            for unit in order_units:
                caps = V.capacities_for(
                    unit, supplier_id, ctx["cap_rows"], ctx["allowed_by_zone"], geo
                )
                crosscheck.extend(V.capacity_volume_crosscheck(unit, caps, supplier_id, geo, cfg))
                plan = V.choose_boxes_with_volume(
                    unit, caps, supplier_id, geo, cfg, issues, rejects
                )
                if plan is None:
                    complete = False
                    reasons.append(f"{unit['unit_id']}:VOLUME_INFEASIBLE")
                    continue
                line = B.price_unit(
                    unit, plan, supplier_id, ctx["volume_map"], rate_index, cfg, issues
                )
                line["box_options"] = [
                    {"box_id": box_id, "label": box_id} for box_id in sorted(caps)
                ]
                line["total_volume_l"] = str(unit["total_volume_l"])
                line["v_max"] = str(unit["v_max"])
                line["volume_utilization"] = (
                    "" if plan["volume_utilization"] is None else str(plan["volume_utilization"])
                )
                line["volume_verified"] = plan["volume_verified"]
                line["volume_usable_l"] = str(plan["volume_usable_l"])
                line["spec_lines"] = [
                    {
                        "sap_code": item["sap_code"],
                        "drug_name": item["drug_name"],
                        "qty": item["qty"],
                        "unit": item["unit"],
                        "project_id": item["project_id"],
                        "volume_l_per_unit": str(item["volume_l_per_unit"]),
                        "volume_l": str(item["volume_l"]),
                        "volume_source": item["volume_source"],
                        "override_reason": item["override_reason"],
                    }
                    for item in unit["lines"]
                ]
                lines.append(line)
                if line["amount"] is None:
                    complete = False
                    reasons.append(f"{unit['unit_id']}:{line['amount_status']}")
            total = None
            if complete:
                total = sum((Decimal(line["amount"]) for line in lines), Decimal("0")).quantize(
                    Q2, rounding=ROUND_HALF_UP
                )
            proposals.append(
                {
                    "supplier_id": supplier_id,
                    "one_order_one_supplier": True,
                    "complete": complete,
                    "total_amount": str(total) if total is not None else None,
                    "incomplete_reasons": reasons,
                    "lines": lines,
                }
            )
        eligible = [proposal for proposal in proposals if proposal["complete"]]
        recommended = (
            min(
                eligible,
                key=lambda proposal: (Decimal(proposal["total_amount"]), proposal["supplier_id"]),
            )["supplier_id"]
            if eligible
            else None
        )
        for proposal in proposals:
            proposal["is_recommended"] = proposal["supplier_id"] == recommended
            proposal["is_selected"] = proposal["supplier_id"] == recommended
        comparisons.append(
            {
                "order_id": oid,
                "proposals": proposals,
                "recommended_supplier": recommended,
                "selected_supplier": recommended,
                "selection_source": "recommended_auto" if mode == "multi" else "single_scope",
            }
        )

    dispatch: list[dict[str, Any]] = []
    for comparison in comparisons:
        dispatch.extend(B.build_dispatch(comparison, cfg))

    inputs = {
        "product_volume": ctx["pv_rows"],
        "box_geo": ctx["geo_rows"],
        "order_lines": ctx["line_rows"],
        "cap_rows": ctx["cap_rows"],
        "volume_map": {str(key): value for key, value in ctx["volume_map"].items()},
        "rates": ctx["rates"],
        "scope": scope,
    }
    snapshot = V.freeze_snapshot_v2(cfg, inputs, rate_index, issues, pv, geo)
    return {
        "scope": scope,
        "mode": mode,
        "suppliers": suppliers,
        "batch": snapshot,
        "units": [
            {
                key: (str(value) if isinstance(value, Decimal) else value)
                for key, value in unit.items()
            }
            for unit in units
        ],
        "comparisons": comparisons,
        "dispatch": dispatch,
        "excluded": excluded,
        "issues": [asdict(issue) for issue in issues],
        "rejects": rejects,
        "crosscheck": crosscheck,
        "product_volume_ref": sorted(pv.keys()),
        "box_geo_ref": sorted(f"{supplier}|{box}" for (supplier, box) in geo),
    }
