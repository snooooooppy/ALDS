"""模拟用例与共享结果辅助：选箱、人工段、放行、三成本、订单块。"""
from __future__ import annotations

import copy
import json
from dataclasses import asdict

from alds.domain.engine import B, R, V
from alds.domain import schema as SCH
from alds.domain import costs as CC
from alds.adapters import channel_w as ADP
from alds.application import order_blocks as BL
from alds.application.catalog import list_uploads
from alds.application.context import build_ctx
from alds.application.datasets import DATASETS
from alds.application.session import EXAMPLE_QUOTES, LOCK

def _enrich_packing(result, ctx):
    caps = {(r["project_id"], r["box_id"]): int(r["max_qty"]) for r in ctx["cap_rows"]}
    unit_proj = {u["unit_id"]: u.get("project_id", "") for u in result.get("units", [])}
    for c in result["comparisons"]:
        for p in c["proposals"]:
            for line in p["lines"]:
                line["box_capacity"] = {
                    b["box_id"]: caps.get((unit_proj.get(line["unit_id"], ""),
                                          b["box_id"]), 0)
                    for b in line["boxes"]}
    return result


def _apply_selection(result, selections):
    for c in result["comparisons"]:
        sid = selections.get(c["order_id"], c.get("selected_supplier"))
        p = next((p for p in c["proposals"] if p["supplier_id"] == sid), None)
        c["selected_supplier"] = sid
        c["selection_source"] = "manual" if selections else c.get("selection_source", "recommended_auto")
        c["selected_complete"] = bool(p and p["complete"])
        for x in c["proposals"]:
            x["is_selected"] = x["supplier_id"] == c.get("selected_supplier")
    result["dispatch"] = []
    for c in result["comparisons"]:
        result["dispatch"].extend(R.B.build_dispatch(c, ctx_cfg(result)))
    return result


def ctx_cfg(result):
    # build_dispatch 仅使用 max_boxes_per_order / rule_version 等默认值。
    return R.B.RuleConfig()


def _names_from_ctx(ctx):
    names = {}
    for r in ctx["rates"]:
        sid = r.get("supplier_id", "")
        if sid:
            names.setdefault(sid, r.get("supplier_name") or sid)
    return names


# v6 错误码单一真源：code → HTTP 状态 / 可直接展示的中文
RECALC_HTTP = {
    "ORDER_NOT_FOUND": 400, "PROPOSAL_NOT_FOUND": 400, "N_BOXES_INVALID": 400,
    "UNIT_NOT_FOUND": 400, "MULTI_UNIT_IN_ZONE": 400,
    "NO_RATE_FOR_BOX": 422, "COST_SUMMARY_MISMATCH": 409, "SIMULATE_FAILED": 500,
    # ★ v7 新增（人工指定 / 人工填写单价 / 城市）
    "MANUAL_ZONE_UNKNOWN": 422, "MANUAL_SEGMENT_INCOMPLETE": 400,
    "MANUAL_UNIT_PRICE_REQUIRED": 400, "MANUAL_UNIT_PRICE_INVALID": 400,
    "MANUAL_BOX_REQUIRED": 400, "MANUAL_DUPLICATE_ZONE": 400,
    "CITY_INVALID": 422,
}
RECALC_ERRORS = {
    "ORDER_NOT_FOUND": "未找到该订单，请重新模拟",
    "PROPOSAL_NOT_FOUND": "该供应商在本票没有方案",
    "N_BOXES_INVALID": "箱数必须是正整数",
    "UNIT_NOT_FOUND": "未找到该温区段，请重新模拟",
    "MULTI_UNIT_IN_ZONE": "该温区存在多个发运段，请按段分别调整",
    "NO_RATE_FOR_BOX": "该箱型在所选温区无报价",
    "COST_SUMMARY_MISMATCH": "金额校验不一致，请联系维护",
    "SIMULATE_FAILED": "重新计算失败",
    # ★ v7：文案一律取 v5_adapter.manual_need_text（前端不另造）
    "MANUAL_ZONE_UNKNOWN": ADP.manual_need_text("MANUAL_ZONE_UNKNOWN"),
    "MANUAL_SEGMENT_INCOMPLETE": ADP.manual_need_text("MANUAL_SEGMENT_INCOMPLETE"),
    "MANUAL_UNIT_PRICE_REQUIRED": ADP.manual_need_text("MANUAL_UNIT_PRICE_REQUIRED"),
    "MANUAL_UNIT_PRICE_INVALID": ADP.manual_need_text("MANUAL_UNIT_PRICE_INVALID"),
    "MANUAL_BOX_REQUIRED": ADP.manual_need_text("MANUAL_BOX_REQUIRED"),
    "MANUAL_DUPLICATE_ZONE": ADP.manual_need_text("MANUAL_DUPLICATE_ZONE"),
    "CITY_INVALID": ADP.manual_need_text("CITY_INVALID"),
}


class CostSummaryMismatch(ValueError):
    """页面三成本与服务端重算不一致 → 阻断导出（docs/19 §11-③ 已拍板 409）。"""

    def __init__(self, mismatch: dict):
        super().__init__(RECALC_ERRORS["COST_SUMMARY_MISMATCH"])
        self.code = "COST_SUMMARY_MISMATCH"
        self.detail = {"mismatch": mismatch}


def _others_fingerprint(result, oid):
    """除该票以外的比价块 + 预约单行的逐字节指纹（``other_orders_unchanged`` 用）。"""
    comps = [x for x in (result.get("comparisons") or [])
             if x.get("order_id") != oid]
    disp = [x for x in (result.get("dispatch") or []) if x.get("order_id") != oid]
    return V.canonical_json({"comparisons": comps, "dispatch": disp})


def _slim_universe(result):
    """``_universe``：全集供应商比价结果的最小投影（v7 R8 三成本口径）。

    只保留 ``summarize_costs`` 需要的三件东西：逐票逐供应商的
    ``complete / under_constraint / total_amount``、``excluded``、``rejects``；
    **不含 lines / dispatch / units**，响应体不会因多跑一次 run_scope 而膨胀。
    这里绝不写入任何人工单价或人工指定结果（⑤：不污染 best/worst）。
    """
    comps = []
    for c in (result or {}).get("comparisons") or []:
        comps.append({
            "order_id": c.get("order_id"),
            "selected_supplier": c.get("selected_supplier"),
            "proposals": [{
                "supplier_id": p.get("supplier_id"),
                "complete": bool(p.get("complete")),
                "under_constraint": bool(p.get("under_constraint", True)),
                "total_amount": p.get("total_amount"),
            } for p in (c.get("proposals") or [])],
        })
    return {"comparisons": comps,
            "excluded": (result or {}).get("excluded") or [],
            "rejects": (result or {}).get("rejects") or []}


def _cost_summary(result, order_ids=None):
    """三成本汇总（dict 形态，供 JSON 响应与导出共用同一个真源）。

    v7：best/worst 取 ``result["_universe"]``（全集），current 取 ``result``
    （当前勾选 + 人工赋值）；``_universe`` 缺失时自动退化为 ``result``。
    """
    return asdict(CC.summarize_costs(result, order_ids, (result or {}).get("_universe")))


def _order_ids(raw_orders):
    """订单文件的权威订单号列表（保序、去重）。"""
    out = []
    for r in raw_orders or []:
        oid = SCH.order_key(r)
        if oid not in out:
            out.append(oid)
    return out


def _sync_universe(result, oid):
    """把**该票**的全集比价条目刷新为当前结果（逐票重算后 best/worst 必须跟着变）。

    R8 的「全集」只解决**供应商范围**（不随页面勾选变化）；一旦用户对这一票改了
    箱型/箱数，该票的全集条目必须换成同一约束下的全部供应商金额，否则该票的
    best/worst 会停留在模拟时刻的旧值（A-06 会红）。
    人工放行票不同步：``summarize_costs`` 已把人工票整票排除在 best/worst 之外，
    同步反而会把人工单价混进全集（⑤ 不污染）。
    """
    uni = (result or {}).get("_universe")
    if not uni:
        return
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    if c is None:
        return
    entry = {
        "order_id": oid,
        "selected_supplier": c.get("selected_supplier"),
        "proposals": [{
            "supplier_id": p.get("supplier_id"),
            "complete": bool(p.get("complete")),
            "under_constraint": bool(p.get("under_constraint", True)),
            "total_amount": p.get("total_amount"),
        } for p in c.get("proposals") or []],
    }
    uni["comparisons"] = [x for x in (uni.get("comparisons") or [])
                          if x.get("order_id") != oid] + [entry]


def _apply_order_segments(result, order_segments, rate_index, ctx, cfg):
    """逐票施加人工段约束（与 ``/api/recalc_order`` **同一个函数**）。

    返回「被跳过」的订单号：约束在当前参数下已不可计价（改了 α / 换了报价），
    该票回退到推荐值而**不阻断整批模拟**；失败零写入由
    :func:`v5_adapter.reprice_order_segments` 保证。
    """
    skipped = []
    for oid in sorted(order_segments or {}):
        segs = order_segments.get(oid) or []
        if not segs:
            continue
        try:
            ADP.reprice_order_segments(result, str(oid), segs, rate_index,
                                       ctx["volume_map"], cfg)
            _sync_universe(result, str(oid))
        except ADP.RecalcRejected:
            skipped.append(str(oid))
    return skipped


def _blocks(result, ctx, names, rate_index):
    """十二列块装配（后端算好 row_start / row_span / box_options，前端零推导）。"""
    return BL.build_order_blocks(
        result, ctx["raw_orders"], names, ctx["zone_registry"],
        ctx.get("geo_index") or V.build_box_geo_index(ctx["geo_rows"], []),
        ctx["volume_map"], rate_index, ctx["allowed_by_zone"],
        ctx["capacity_source_map"], ctx.get("region_dict") or {},
        ctx.get("default_origin") or "苏州",
        CC.released_orders(result), ctx["suppliers"])


def _one_block(oid, result, ctx, names, rate_index):
    return BL.build_one_block(
        oid, result, ctx["raw_orders"], names, ctx["zone_registry"],
        ctx.get("geo_index") or V.build_box_geo_index(ctx["geo_rows"], []),
        ctx["volume_map"], rate_index, ctx["allowed_by_zone"],
        ctx["capacity_source_map"], None, ctx.get("region_dict") or {},
        ctx.get("default_origin") or "苏州",
        CC.released_orders(result), ctx["suppliers"])


# ---------------------------------------------------------------------------
# v7：人工指定 / 人工填写单价（接口层只做「数据解析」，计价与写回全在适配层）
# ---------------------------------------------------------------------------
def _zone_group_map(ctx):
    out = {}
    for _k, hit in (ctx.get("zone_registry") or {}).items():
        if hit and hit[0] and hit[0] not in out:
            out[hit[0]] = hit[1]
    return out


def _resolve_manual_specs(segments, ctx, result, oid, order_fields=None):
    """把前端的人工段归一为 ``ManualSpec``（温区组 / 线路 / 发运单元全部后端解析）。

    三条纪律：
    * 温区**只**由前端给 ``zone_id``（下拉选项来自后端 ``assign.zone_options``），
      后端再反查 ``group_id``，不让前端猜温区组；
    * 目的城市取「补齐的订单字段 → 订单原始行」，统一走 ``boxrec.norm_city``；
    * 起始城市取参数页「默认起始城市」，运单日期取该票已有发运单元，缺失留空。
    """
    fields = order_fields or {}
    raw = next((r for r in (ctx.get("raw_orders") or [])
                if SCH.order_key(r) == oid), {}) or {}
    city = str(fields.get("医院所在城市") or raw.get("医院所在城市") or "").strip()
    dest, _issue = B.norm_city(city, ctx.get("region_dict") or {}) if city else (None, None)
    origin = str(ctx.get("default_origin") or "苏州")
    zone_group = _zone_group_map(ctx)
    units = {str(u.get("zone_id") or ""): u for u in (result.get("units") or [])
             if u.get("order_id") == oid}
    zone_ids = {str(s.get("zone_id") or "") for s in segments or []
                if str(s.get("zone_id") or "")}
    single = len({z for z in zone_ids if z}) == 1

    out = []
    for s in segments or []:
        if not isinstance(s, dict):
            continue
        zid = str(s.get("zone_id") or "").strip()
        u = units.get(zid) or {}
        out.append(ADP.ManualSpec(
            zone_id=zid,
            group_id=zone_group.get(zid) or str(u.get("group_id") or ""),
            box_id=str(s.get("box_id") or "").strip(),
            n_boxes=s.get("n_boxes"),
            unit_id=str(s.get("unit_id") or u.get("unit_id")
                        or (oid if single or not zid else f"{oid}#{zid}")),
            unit_price=s.get("unit_price"),
            origin_city=str(u.get("origin_city") or origin),
            dest_city=str(u.get("dest_city") or dest or ""),
            business_date=str(u.get("business_date") or ""),
            origin_source=str(u.get("origin_source") or "参数默认"),
        ))
    return out


def _apply_order_releases(result, order_releases, rate_index, ctx, cfg):
    """逐票施加「人工指定 / 人工填写单价」（与 ``/api/recalc_order`` 同一函数）。

    返回 ``(applied, skipped)``：``skipped`` 是当前参数下已不可计价的票
    （改了 α / 换了报价），该票回退推荐值而**不阻断整批模拟**。
    """
    applied, skipped = [], []
    order_ids = _order_ids(ctx.get("raw_orders"))
    for oid in sorted(order_releases or {}):
        rel = order_releases.get(oid) or {}
        segs = rel.get("segments") or []
        if not segs:
            skipped.append(str(oid))
            continue
        specs = _resolve_manual_specs(segs, ctx, result, str(oid),
                                      rel.get("order_fields"))
        try:
            ADP.reprice_manual_order(
                result, str(oid), specs, rate_index, ctx["volume_map"], cfg,
                supplier_id=rel.get("supplier_id"), order_ids=order_ids,
                missing_fields=rel.get("missing_fields") or [],
                order_fields=rel.get("order_fields") or {})
            applied.append(str(oid))
        except ADP.RecalcRejected:
            skipped.append(str(oid))
    return applied, skipped



def simulate(params):
    """通道 W 全流程：α 注入 → run_scope → batch.alpha → 中文异常 → 单订单人工值。"""
    ctx, cfg = build_ctx(params)
    all_sup = ctx["suppliers"]
    if not all_sup:
        raise ValueError("当前没有可用报价：请点「载入示例」载入三家示例报价，"
                         "或上传自有报价后再运行")
    sel = sorted(set(str(s).strip() for s in (params.get("suppliers") or all_sup)))
    if not sel:
        raise ValueError("请至少勾选一家供应商")
    unknown = [s for s in sel if s not in all_sup]
    if unknown:
        raise ValueError(f"供应商不在报价清单中：{unknown}")
    scope = "multi" if sel == sorted(all_sup) else "custom:" + ",".join(sel)
    result = R.run_scope(ctx, scope, suppliers_override=sel)
    result = json.loads(V.canonical_json(result))
    # ★ v7 R8：三成本 best/worst 必须按**全集供应商**算（不随页面勾选变化）。
    # 关键：必须在 _apply_selection / _apply_order_segments / 人工赋值**之前**算好。
    if len(sel) == len(sorted(all_sup)):
        universe = copy.deepcopy(result)
    else:
        universe = json.loads(V.canonical_json(
            R.run_scope(ctx, "multi", suppliers_override=sorted(all_sup))))
    result["_universe"] = _slim_universe(universe)
    alpha = ctx["alpha"]
    # 跳 8：batch.alpha 可读留痕（freeze_snapshot_v2 一行不改）
    result["batch"] = ADP.append_alpha_to_batch(result["batch"], alpha)
    result["capacity_source_map"] = ctx["capacity_source_map"]
    _enrich_packing(result, ctx)
    result = _apply_selection(result, params.get("selections") or {})

    rate_index = B.build_rate_index(ctx["rates"], [], [])
    # J 项 / P1-3：人工单订单值同步进结果，保证「界面已改、导出也改」
    order_overrides = params.get("order_overrides") or {}
    for oid in sorted(order_overrides):
        adj = order_overrides[oid] or {}
        try:
            ADP.reprice_single_order(
                result, str(oid), str(adj.get("box_id") or ""),
                int(adj.get("n_boxes") or adj.get("n") or 0),
                rate_index, ctx["volume_map"], R.B.RuleConfig())
        except ValueError:
            # 约束在当前参数下不可计价 → 该票回推荐值，不阻断整批
            pass

    # v6：段级人工约束（前端只透传已保存的 savedSegments，见 docs/19 §3.6.2 I3）
    order_segments = params.get("order_segments") or {}
    segments_skipped = _apply_order_segments(
        result, order_segments, rate_index, ctx, R.B.RuleConfig())

    # v7：人工指定 / 人工填写单价（只取前端已保存的 order_releases，见 I5）
    order_releases = params.get("order_releases") or {}
    releases_applied, releases_skipped = _apply_order_releases(
        result, order_releases, rate_index, ctx, R.B.RuleConfig())

    # K 项：结果页「逐票方案选择」的异常说明列必须为中文。领域层
    # run_volume_sim.py / boxrec.py 一字不动，只在通道 W 的结果副本上补一个
    # 展示字段；复用 v5_schema 的 ANOMALY_CN / ZONE_CN 单一真源，不另造中文表。
    # 领域层原因串形如 "<unit_id>:<原因码>"（run_volume_sim.py L175），unit_id
    # 内部还可能含 "#Z_15_25" 之类的温区码；整串 scrub 会残留 unit_id 与 "#"。
    # 这里只取冒号后的原因码段交给单一真源，保证渲染文本零内部码，且与
    # workbench_export.py 已中文化的「异常说明」口径一致。
    for c in result["comparisons"]:
        for p in c["proposals"]:
            codes = [str(x).rsplit(":", 1)[-1]
                     for x in (p.get("incomplete_reasons") or [])]
            p["incomplete_reasons_cn"] = SCH.scrub_internal_codes("；".join(codes))

    names = _names_from_ctx(ctx)
    anomaly_rows = ADP.build_anomaly_rows(
        result, ctx["raw_orders"], names, ctx["capacity_source_map"])
    order_ids = _order_ids(ctx["raw_orders"])
    with LOCK:
        example_loaded = bool(EXAMPLE_QUOTES["loaded"])
        example_excluded = sorted(EXAMPLE_QUOTES["excluded"])
    return {
        "scope": scope, "suppliers": sel, "all_suppliers": all_sup,
        "supplier_names": names, "result": result,
        "params": {"default_origin_city": cfg.default_origin_city,
                   "alpha": alpha,
                   "load_threshold_T": cfg.load_threshold_T},  # 留痕，非输入
        "data_sources": {k: ("uploaded" if list_uploads(k) else "sample") for k in DATASETS},
        "raw_orders": ctx["raw_orders"],
        "anomaly_rows": anomaly_rows,
        "capacity_source_map": ctx["capacity_source_map"],
        "capacity_notes": ctx["capacity_notes"],
        # ★ v6 新增（v5 全部字段一个不动）
        "order_blocks": _blocks(result, ctx, names, rate_index),
        "cost_summary": _cost_summary(result, order_ids),
        "order_ids": order_ids,
        "order_segments_skipped": segments_skipped,
        # ★ v7 新增（v6 字段一个不动）
        "order_releases_applied": releases_applied,
        "order_releases_skipped": releases_skipped,
        "visible_suppliers": sorted(all_sup),
        "example": {"loaded": example_loaded,
                    "excluded": example_excluded,
                    "source": "uploaded" if list_uploads("quotes")
                              else ("example" if example_loaded else "none")},
    }
