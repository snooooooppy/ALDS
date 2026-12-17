"""模拟上下文与单范围运行（run_scope 的应用层移植）。

领域算法全部来自 alds.domain，不引用 prototype。
"""

from __future__ import annotations

from dataclasses import asdict, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from alds.adapters.persistence.repositories import DatasetSnapshot
from alds.application import master_data
from alds.application import packing_service as packing
from alds.domain import capacity, master, pricing
from alds.domain import packing as V
from alds.domain import schema as SCH
from alds.domain.comparison import build_dispatch
from alds.domain.selection import proposal_key
from alds.shared.errors import AppError

Q2 = Decimal("0.01")


def order_id(row: dict[str, Any]) -> str:
    return "|".join(
        str(row.get(key, "") or "").strip() for key in ("plan_id", "center_id", "center_sap")
    )


def issue_details(
    rows: list[dict[str, str]], issues: list[master_data.OrderIssue]
) -> list[dict[str, Any]]:
    """Freeze draft row identity before removing whole tickets from the solver input."""
    details = []
    for issue in sorted(issues, key=lambda item: item.row):
        row = rows[issue.row - 1]
        details.append(
            dict(
                row=issue.row,
                order_id=order_id(row),
                sap_code=row["drug_sap"].strip(),
                master=issue.master,
                message=issue.message,
            )
        )
    return details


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
    temperatures: list[str],
) -> tuple[dict[str, Any], V.VolumeRuleConfig]:
    missing = [kind for kind in master.CORE if kind not in datasets]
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

    if len({datasets[k].source_file == "内置示例" for k in master.CORE}) > 1:
        raise AppError("MIXED_SAMPLE", "请完整导入三类正式主数据，不能与示例混用", 409)
    cfg = replace(cfg, default_origin_city=master.city(origin), engine_version="alds-3d-1")
    data = {k: _rows(datasets, k) for k in datasets}
    if (
        "cap" in datasets
        and datasets["cap"].source_file == "内置示例"
        and datasets["quotes"].source_file != "内置示例"
    ):
        data.pop("cap")
    ctx = master_data.prepare(data, orders_to_lines(order_rows), cfg, alpha_value, temperatures)
    ctx["raw_orders"] = order_rows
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
        mode, suppliers = capacity.resolve_scope(scope, ctx["suppliers"])
    else:
        unknown = [supplier for supplier in suppliers_override if supplier not in ctx["suppliers"]]
        if unknown:
            raise AppError(
                "SCOPE_SUPPLIER_UNKNOWN",
                f"供应商不在报价清单中：{unknown}",
                422,
            )
        mode, suppliers = "multi", sorted(set(suppliers_override))

    pv = {}
    for code, row in ctx["products"].items():
        pv[code] = {
            "sap_code": code,
            "v": master.liters(row),
            "unit": "",
            "drug_name": "",
            "volume_source": "calc",
            "override_reason": "",
        }
    units, excluded = capacity.build_ship_units_v2(
        ctx["line_rows"], pv, cfg, ctx["region_dict"], issues, ctx["zone_registry"]
    )
    raw = {row["line_no"]: row for row in ctx["line_rows"]}
    included = {item["line_no"] for unit in units for item in unit["lines"]}
    missing = [n for n in raw if n not in included]
    if missing:
        raise AppError(
            "ORDER_LINES_EXCLUDED",
            "以下订单数据行无法参与模拟，请核对城市、温区及产品尺寸：" + "、".join(missing[:10]),
            422,
            [{"row": int(n), "field": "order_id", "value": raw[n]["order_id"]} for n in missing],
        )
    destinations: dict[str, str] = {}
    for row in raw.values():
        oid = row["order_id"]
        dest = master.city(row["dest_city"])
        if destinations.setdefault(oid, dest) != dest:
            raise AppError("DESTINATION_CONFLICT", f"订单 {oid} 包含不同收货城市，请拆票", 422)
        if oid.count("|") != 2 or "/" in oid or "#" in oid:
            raise AppError("ORDER_ID_INVALID", f"订单 {oid} 的编号含保留字符 |、/ 或 #", 422)
    if any(len(unit["unit_id"]) > 128 for unit in units):
        raise AppError("ORDER_ID_INVALID", "订单与温区组合编号超过 128 个字符", 422)
    for unit in units:
        unit["total_volume_l"] = sum(i["volume_l_per_unit"] * i["qty"] for i in unit["lines"])
        for item in unit["lines"]:
            item["volume_l"] = item["volume_l_per_unit"] * item["qty"]
            row = raw[item["line_no"]]
            item.update(drug_name=row["drug_name"] or item["sap_code"], unit=row["unit"])
    rate_index = pricing.build_rate_index(ctx["rates"], [], issues)

    by_order: dict[str, list[dict[str, Any]]] = {}
    for unit in units:
        by_order.setdefault(unit["order_id"], []).append(unit)

    strategy = ctx.get("strategy", "boxes")
    comparisons: list[dict[str, Any]] = []
    for oid in sorted(by_order):
        order_units = sorted(by_order[oid], key=lambda item: item["unit_id"])
        proposals: list[dict[str, Any]] = []
        for supplier_id in suppliers:
            lines: list[dict[str, Any]] = []
            complete = True
            reasons: list[str] = []
            for unit in order_units:
                geo = master_data.priced_boxes(ctx, unit, supplier_id, rate_index)
                if not geo:
                    complete = False
                    reasons.append(f"{unit['unit_id']}:NO_ROUTE_PRICE")
                    # Keep an unpriced packing option for explicit manual release.
                    geo = {
                        key: spec
                        for key, spec in ctx["geo_by_zone"][unit["zone_id"]].items()
                        if key[0] == supplier_id
                    }
                    if not geo:
                        continue
                caps = master_data.capacities(ctx, unit, supplier_id, geo)
                crosscheck.extend(
                    capacity.capacity_volume_crosscheck(unit, caps, supplier_id, geo, cfg)
                )
                reason = "VOLUME_INFEASIBLE"
                if ctx.get("mode") == "enforce_3d":
                    plan, reason = packing.select_verified(
                        ctx, unit, supplier_id, caps, geo, rate_index
                    )
                elif strategy != "boxes":
                    plans = packing.ranked_plans(
                        ctx, unit, supplier_id, caps, geo, rate_index, scalar=True
                    )
                    plan = plans[0] if plans else None
                else:
                    plan = capacity.choose_boxes_with_volume(
                        unit, caps, supplier_id, geo, cfg, issues, rejects
                    )
                if plan is None:
                    complete = False
                    reasons.append(f"{unit['unit_id']}:{reason}")
                    continue
                line = pricing.price_unit(
                    unit, plan, supplier_id, ctx["volume_map"], rate_index, cfg, issues
                )
                line["box_options"] = [
                    {"box_id": box_id, "label": box_id, "capacity": caps[box_id]}
                    for box_id in sorted(caps)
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
        if ctx.get("mode") == "enforce_3d":
            # select_verified already checked each frozen segment before pricing.
            for p in proposals:
                p["packing_status"] = (
                    "FEASIBLE" if len(p["lines"]) == len(order_units) else "UNKNOWN"
                )
        elif ctx.get("mode") == "shadow_3d":
            for p in proposals:
                p["packing_status"] = packing.verify_proposal(ctx, order_units, p)["status"]
        eligible = [proposal for proposal in proposals if proposal["complete"]]
        recommended = (
            min(
                eligible,
                key=lambda proposal: proposal_key(proposal, strategy),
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
        dispatch.extend(build_dispatch(comparison, cfg))

    inputs = {
        "product_volume": ctx["pv_rows"],
        "box_geo": ctx["geo_rows"],
        "order_lines": ctx["line_rows"],
        "cap_rows": ctx["cap_rows"],
        "volume_map": {str(key): value for key, value in ctx["volume_map"].items()},
        "rates": ctx["rates"],
        "scope": scope,
        "mode": ctx.get("mode"),
        "strategy": strategy,
        "rules": ctx.get("rules"),
    }
    geo = {
        (s, f"{t}|{b}"): g for t, boxes in ctx["geo_by_zone"].items() for (s, b), g in boxes.items()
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
