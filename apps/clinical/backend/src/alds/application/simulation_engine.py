"""构建模拟上下文，按供应商和温区调用 Packvium 并汇总报价。"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from dataclasses import asdict, replace
from decimal import ROUND_HALF_UP, Decimal
from threading import Lock
from time import monotonic
from typing import Any

from alds.adapters.persistence.repositories import DatasetSnapshot
from alds.application import master_data
from alds.application import packing_service as packing
from alds.application.contract_quotes import update_quotes
from alds.application.cost_search import refine
from alds.application.dimensions import AXES, Sizes, apply_sizes
from alds.domain import capacity, master, pricing
from alds.domain import packing as V
from alds.domain import schema as SCH
from alds.domain.comparison import build_dispatch
from alds.domain.selection import proposal_key
from alds.shared.errors import AppError

Q2 = Decimal("0.01")


def order_id(row: dict[str, Any], *, validate: bool = False) -> str:
    fields = [str(row.get(k, "") or "").strip() for k in ("plan_id", "center_id", "center_sap")]
    oid = "|".join(fields)
    if oid.count("|") == 2 and "/" not in oid and "#" not in oid:
        return oid
    if validate:
        raise AppError("ORDER_ID_INVALID", f"订单 {oid} 的编号含保留字符 |、/ 或 #", 422)
    # A draft may still be corrected. Keep its key distinct from every valid ticket.
    return "#" + json.dumps(fields, ensure_ascii=False, separators=(",", ":"))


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
    temporary_sizes: Sizes | None = None,
    *,
    duration_limit: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], V.VolumeRuleConfig]:
    missing = [kind for kind in master.CORE if kind not in datasets or not datasets[kind].row_count]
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
        default_origin_city=master.city(origin),
        load_threshold_T=SCH.FIXED_T,
        engine_version=packing.ENGINE,
    )

    if len({datasets[k].source_file == "内置示例" for k in master.CORE}) > 1:
        raise AppError("MIXED_SAMPLE", "请完整导入三类正式主数据，不能与示例混用", 409)
    data = {k: _rows(datasets, k) for k in datasets}
    if (
        "cap" in datasets
        and datasets["cap"].source_file == "内置示例"
        and datasets["quotes"].source_file != "内置示例"
    ):
        data.pop("cap")
    trace = apply_sizes(data["pv"], order_rows, temporary_sizes or {})
    ctx = master_data.prepare(
        data,
        orders_to_lines(order_rows),
        cfg,
        alpha_value,
        temperatures,
        duration_limit=duration_limit,
    )
    ctx["temporary_dimensions"] = trace
    ctx["temporary_by_sap"] = {r["sap_code"]: {k: r[k] for k in AXES} for r in trace}
    ctx["raw_orders"] = order_rows
    return ctx, cfg


def _confirm_order(
    comparison: dict[str, Any],
    units: list[dict[str, Any]],
    selections: dict[tuple[str, str], dict[str, Any]],
) -> None:
    """Compare supplier totals only after same-bill promotions and segment rounding."""
    sid = comparison["selected_supplier"]
    if not sid:
        return
    selected = next(p for p in comparison["proposals"] if p["supplier_id"] == sid)
    price = Decimal(selected["total_amount"])
    unresolved = []
    for proposal in comparison["proposals"]:
        supplier = proposal["supplier_id"]
        answers = [selections.get((unit["unit_id"], supplier)) for unit in units]
        if any(a is None for a in answers):
            # Missing a required route tariff makes this carrier ineligible.
            continue
        total = Decimal(0)
        boxes = []
        for answer in answers:
            assert answer is not None
            total += (Decimal(answer.get("catalog_floor", 0)) / 1000).quantize(
                Q2, rounding=ROUND_HALF_UP
            )
            boxes.extend(answer.get("pending_boxes", ()))
        if total < price:
            unresolved.append(dict(supplier=supplier, boxes=list(dict.fromkeys(boxes))))
    comparison["minimum_cost_confirmed"] = not unresolved
    comparison["cost_review"] = unresolved


def run_scope(
    ctx: dict[str, Any],
    scope: str,
    suppliers_override: list[str] | None = None,
    *,
    rate_index: dict[Any, Any] | None = None,
    rate_issues: Sequence[Any] = (),
    selection_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """按指定供应商范围生成整票推荐。"""
    cfg = ctx["cfg"]
    issues: list[Any] = []
    crosscheck: list[Any] = []
    if suppliers_override is None:
        mode, suppliers = capacity.resolve_scope(scope, ctx["suppliers"])
    else:
        unknown = [supplier for supplier in suppliers_override if supplier not in ctx["suppliers"]]
        if unknown:
            raise AppError(
                "SCOPE_SUPPLIER_UNKNOWN",
                f"供应商不在箱型规格中：{unknown}",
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
    if any(len(unit["unit_id"]) > 128 for unit in units):
        raise AppError("ORDER_ID_INVALID", "订单与温区组合编号超过 128 个字符", 422)
    for unit in units:
        unit["total_volume_l"] = sum(i["volume_l_per_unit"] * i["qty"] for i in unit["lines"])
        for item in unit["lines"]:
            item["volume_l"] = item["volume_l_per_unit"] * item["qty"]
            row = raw[item["line_no"]]
            item.update(drug_name=row["drug_name"] or item["sap_code"], unit=row["unit"])
    if rate_index is None:
        rate_index = pricing.build_rate_index(ctx["rates"], [], issues)
    else:
        # Keep rate diagnostics after unit diagnostics, as in a standalone run.
        issues.extend(rate_issues)

    by_order: dict[str, list[dict[str, Any]]] = {}
    for unit in units:
        by_order.setdefault(unit["order_id"], []).append(unit)

    # The eligible catalog depends on the route, not on the cargo of each ticket.
    routes: dict[tuple[str, ...], dict[Any, Any]] = {}

    def eligible_boxes(unit: dict[str, Any], sid: str) -> dict[Any, Any]:
        key = (sid, unit["zone_id"], unit["group_id"], unit["origin_city"], unit["dest_city"])
        if key not in routes:
            routes[key] = master_data.priced_boxes(ctx, unit, sid, rate_index)
        return routes[key]

    def requests() -> Iterator[tuple[tuple[str, str], dict[str, Any]]]:
        for unit in units:
            for sid in ctx["suppliers"]:
                if geo := eligible_boxes(unit, sid):
                    yield (
                        (unit["unit_id"], sid),
                        packing.selection_problem(ctx, unit, sid, geo, rate_index),
                    )

    cache = selection_cache if selection_cache is not None else {}
    progress = ctx.get("progress")
    if progress:
        progress(f"正在校验 {len(units)} 个温区装箱单元")
        lock = Lock()
        checked = 0
        last = monotonic()

        def on_group(size: int) -> None:
            nonlocal checked, last
            with lock:
                checked += size
                if monotonic() - last >= 1:
                    last = monotonic()
                    progress(f"已核验 {checked} 组供应商与温区组合")

        selections = ctx["worker"].select(requests(), cache, on_group=on_group)
        progress(f"已核验 {len(selections)} 组组合，正在复核低价箱型")
    else:
        selections = ctx["worker"].select(requests(), cache)
    refine(ctx["worker"], requests(), selections, cache)
    if ctx.get("queued") and any(
        sid in suppliers and item["status"] == "ENGINE_ERROR"
        for (_, sid), item in selections.items()
    ):
        raise AppError("ENGINE_ERROR", "装箱进程异常，请重试", 503)
    layouts = ctx.setdefault("verified_layouts", {})
    comparisons: list[dict[str, Any]] = []
    if progress:
        progress(f"正在逐票比较 {len(by_order)} 票整票运费")
        last = monotonic()
    for oid in sorted(by_order):
        order_units = sorted(by_order[oid], key=lambda item: item["unit_id"])
        proposals: list[dict[str, Any]] = []
        for supplier_id in ctx["suppliers"]:
            lines: list[dict[str, Any]] = []
            complete = True
            reasons: list[str] = []
            for unit in order_units:
                geo = eligible_boxes(unit, supplier_id)
                if not geo:
                    complete = False
                    problems = master_data.route_issues(
                        ctx, supplier_id, unit["zone_id"], unit["origin_city"], unit["dest_city"]
                    )
                    detail = "；".join(problem.message for problem in problems)
                    reasons.append(f"{unit['zone_id']} · {detail or '请维护供应商报价和线路时效'}")
                    continue
                caps = master_data.capacities(ctx, unit, supplier_id, geo)
                if supplier_id in suppliers:
                    crosscheck.extend(
                        capacity.capacity_volume_crosscheck(unit, caps, supplier_id, geo, cfg)
                    )
                ticket = (unit["unit_id"], supplier_id)
                solution = selections[ticket]
                status = solution["status"]
                options = [
                    {"box_id": box_id, "label": box_id, "capacity": caps.get(box_id)}
                    for _, box_id in sorted(geo)
                ]
                if status != "FEASIBLE":
                    complete = False
                    issue = packing.failure_details(solution)
                    reasons.append(f"{unit['zone_id']} · {issue['message']}")
                    line = pricing.unpriced_unit(unit, supplier_id)
                    line.update(
                        amount_status=status,
                        reason=issue["message"],
                        packing_failure=issue,
                        box_options=options,
                    )
                    lines.append(line)
                    continue
                if supplier_id in suppliers:
                    layouts[ticket] = solution
                plan = packing.selection_plan(unit, supplier_id, caps, geo, solution["counts"])
                line = pricing.price_unit(
                    unit,
                    plan,
                    supplier_id,
                    ctx["volume_map"],
                    rate_index,
                    cfg,
                    issues if supplier_id in suppliers else [],
                )
                if supplier_id not in suppliers:
                    lines.append(line)
                    if line["amount"] is None:
                        complete = False
                    continue
                line["optimality"] = solution.get("optimality")
                line["minimum_cost_confirmed"] = solution.get("minimum_cost_confirmed")
                line["termination"] = solution.get("termination")
                line["box_options"] = options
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
                    reasons.append(f"{unit['zone_id']} · 未找到可用的箱型合同报价")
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
                    "incomplete_reasons_cn": "；".join(reasons),
                    "lines": lines,
                }
            )
        for p in proposals:
            failures = {
                ln["packing_failure"]["code"] for ln in p["lines"] if ln.get("packing_failure")
            }
            p["packing_status"] = (
                "FEASIBLE"
                if p["complete"]
                else next(iter(failures))
                if len(failures) == 1
                else "UNKNOWN"
            )
        market = {p["supplier_id"]: p for p in proposals if p["supplier_id"] not in suppliers}
        proposals = [p for p in proposals if p["supplier_id"] in suppliers]
        proposals.sort(key=lambda p: suppliers.index(p["supplier_id"]))
        eligible = [proposal for proposal in proposals if proposal["complete"]]
        recommended = min(eligible, key=proposal_key)["supplier_id"] if eligible else None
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

        update_quotes(
            ctx,
            order_units,
            rate_index,
            comparisons[-1],
            market=market,
            automatic=True,
            cache=cache,
        )
        if progress and monotonic() - last >= 1:
            progress(f"已完成 {len(comparisons)} / {len(by_order)} 票比价")
            last = monotonic()
    dispatch: list[dict[str, Any]] = []
    for comparison in comparisons:
        _confirm_order(comparison, by_order[comparison["order_id"]], selections)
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
        "strategy": "cost",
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
        "rejects": [],
        "crosscheck": crosscheck,
        "product_volume_ref": sorted(pv.keys()),
        "box_geo_ref": sorted(f"{supplier}|{box}" for (supplier, box) in geo),
    }
