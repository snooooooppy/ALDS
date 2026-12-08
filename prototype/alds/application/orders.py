"""订单保存与单票重算用例。"""
from __future__ import annotations

import json
import time
from dataclasses import asdict

from alds.domain.engine import B, R
from alds.domain import costs as CC
from alds.adapters import channel_w as ADP
from alds.application.context import build_ctx
from alds.application.errors import RECALC_ERRORS
from alds.application.simulation import (
    _cost_summary,
    _names_from_ctx,
    _one_block,
    _order_ids,
    _others_fingerprint,
    _resolve_manual_specs,
    _sync_universe,
    simulate,
)

def _selected_proposal(result, oid):
    """取该票当前选中方案（v8 已放行票再次修改共用）。"""
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    if c is None:
        return None, None
    sid = str(c.get("selected_supplier") or "")
    p = next((x for x in (c.get("proposals") or [])
              if x.get("supplier_id") == sid), None)
    return c, p


def _released_merge_segments(p_sel, incoming):
    """已放行票再次改箱型/箱数：把新段合并进 ``manual_quote``，保留其他温区。

    A 档（``source=人工指定``）旧段里的 ``unit_price`` 是**当时查到的真实报价**，
    不是人工单价；合并时必须丢弃，否则 ``reprice_manual_order`` 会把它当成
    「人工填写单价」，换箱型后不再重新查价。B 档（``source=人工填写单价``）
    才保留旧单价；若本次显式填了新单价，则以新值为准。
    """
    q = (p_sel or {}).get("manual_quote") or {}
    existing = q.get("segments") or []
    keep_price = str(q.get("source") or "") == "人工填写单价"
    unit_zone = {str(ln.get("unit_id") or ""): str(ln.get("zone_id") or "")
                 for ln in (p_sel or {}).get("lines") or []}
    merged, order = {}, []
    for s in existing:
        zid = str(s.get("zone_id") or "").strip()
        if not zid:
            continue
        merged[zid] = {
            "zone_id": zid,
            "box_id": str(s.get("box_id") or ""),
            "n_boxes": s.get("n_boxes"),
            "unit_price": str(s.get("unit_price") or "") if keep_price else "",
        }
        if zid not in order:
            order.append(zid)
    for s in incoming or []:
        zid = str(s.get("zone_id") or "").strip() or unit_zone.get(
            str(s.get("unit_id") or ""), "")
        if not zid:
            continue
        base = merged.get(zid) or {}
        if zid not in order:
            order.append(zid)
        price = s.get("unit_price")
        if price in (None, ""):
            price = base.get("unit_price") or ""
        merged[zid] = {
            "zone_id": zid,
            "box_id": str(s.get("box_id") or base.get("box_id") or ""),
            "n_boxes": s.get("n_boxes", base.get("n_boxes")),
            "unit_price": str(price or ""),
        }
    return [merged[z] for z in order if z in merged]


def save_order(body):
    """POST /api/save_order：只保存该订单，只重算该订单金额与预约单对应行。

    v6 形态入参 ``segments``（逐段）；v5 旧形态 ``box_id`` / ``n_boxes`` 仍接受，
    自动转成「每段同一箱型同箱数」（内部同一个 ``reprice_order_segments``）。
    """
    oid = str(body.get("order_id") or "").strip()
    if not oid:
        raise ValueError("请提供订单号")
    params = body.get("params") or {}
    base = body.get("base_result")
    if isinstance(base, dict) and base.get("comparisons"):
        result = json.loads(json.dumps(base, ensure_ascii=False))
    else:
        result = simulate(params)["result"]
    ctx, _cfg = build_ctx(params)
    rate_index = B.build_rate_index(ctx["rates"], [], [])
    before = _others_fingerprint(result, oid)
    c_sel, p_sel = _selected_proposal(result, oid)

    segs = body.get("segments")
    manual = body.get("manual") or body.get("release")
    manual_quote = None
    if manual and (manual.get("segments") or []):
        # v7：人工指定 / 人工填写单价（A 档 / B 档统一入口，与 /api/recalc_order 同函数）
        specs = _resolve_manual_specs(manual["segments"], ctx, result, oid,
                                      manual.get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=manual.get("supplier_id"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=manual.get("missing_fields") or [],
            order_fields=manual.get("order_fields") or {})
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
        manual_quote = rec.manual_quote
    elif segs and CC.manual_ok(p_sel):
        # v8：已放行票再次改箱型/箱数 —— 合并进 manual_quote，保留其他温区
        q = p_sel.get("manual_quote") or {}
        merged = _released_merge_segments(p_sel, segs)
        specs = _resolve_manual_specs(merged, ctx, result, oid,
                                      q.get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=(c_sel or {}).get("selected_supplier"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=q.get("missing_fields") or [],
            order_fields=q.get("order_fields") or {})
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
        manual_quote = rec.manual_quote
    elif segs:
        rec = ADP.reprice_order_segments(
            result, oid, segs, rate_index, ctx["volume_map"], R.B.RuleConfig())
        _sync_universe(result, oid)
        amount, dispatch_rows = rec.total_amount, rec.dispatch_rows
        saved_at, manually = rec.saved_at, True
    else:
        box_id = str(body.get("box_id") or "").strip()
        try:
            n_boxes = int(body.get("n_boxes") or 0)
        except (TypeError, ValueError):
            raise ADP.RecalcRejected("N_BOXES_INVALID", RECALC_ERRORS["N_BOXES_INVALID"],
                                     {"order_id": oid})
        if not box_id or n_boxes <= 0:
            raise ValueError("请提供订单号、箱型与正整数箱数")
        patch = ADP.reprice_single_order(
            result, oid, box_id, n_boxes, rate_index, ctx["volume_map"],
            R.B.RuleConfig())
        amount, dispatch_rows = patch.amount, patch.dispatch_rows
        saved_at, manually = patch.saved_at, patch.manually_adjusted

    names = _names_from_ctx(ctx)
    return {
        "order_id": oid, "amount": amount,
        "dispatch_rows": dispatch_rows,
        "manually_adjusted": manually,
        "saved_at": saved_at,
        "other_orders_unchanged": _others_fingerprint(result, oid) == before,
        "result": result,
        # ★ v6 新增
        "block": _one_block(oid, result, ctx, names, rate_index),
        "cost_summary": _cost_summary(result, _order_ids(ctx["raw_orders"])),
        # ★ v7 新增：人工放行留痕（前端据此把该票切到「人工指定·已计入」）
        "manual_quote": manual_quote,
        "released": bool(manual_quote and manual_quote.get("released")),
    }


def recalc_order(body):
    """POST /api/recalc_order：只重算一票（不跑 run_scope，其他订单零触碰）。

    请求 ``{order_id, supplier_id?, segments?, params?, base_result}``；
    带 ``base_result`` 走快路径（不再模拟全批），缺失才 ``simulate()`` 兜底并标
    ``slow_path``。校验失败抛 :class:`v5_adapter.RecalcRejected`（**零写入**）。
    """
    t0 = time.perf_counter()
    oid = str(body.get("order_id") or "").strip()
    if not oid:
        raise ADP.RecalcRejected("ORDER_NOT_FOUND", RECALC_ERRORS["ORDER_NOT_FOUND"],
                                 {"order_id": oid})
    params = body.get("params") or {}
    base = body.get("base_result")
    slow = False
    if isinstance(base, dict) and base.get("comparisons"):
        result = json.loads(json.dumps(base, ensure_ascii=False))
    else:
        result = simulate(params)["result"]
        slow = True
    ctx, _cfg = build_ctx(params)
    rate_index = B.build_rate_index(ctx["rates"], [], [])
    names = _names_from_ctx(ctx)
    c = next((x for x in (result.get("comparisons") or [])
              if x.get("order_id") == oid), None)
    manual = body.get("manual") or body.get("release")
    manual_segs = (manual or {}).get("segments") or []
    if c is None and not manual_segs:
        raise ADP.RecalcRejected("ORDER_NOT_FOUND", RECALC_ERRORS["ORDER_NOT_FOUND"],
                                 {"order_id": oid})

    before = _others_fingerprint(result, oid)
    manual_quote = None
    if manual_segs:
        # ★ v7 人工指定 / 人工填写单价：所有异常票都可赋值（A 档 box / B 档 missing_data）。
        # 红级被整行剔除的票在 comparisons 里没有块，由适配层补最小壳后计价。
        specs = _resolve_manual_specs(manual_segs, ctx, result, oid,
                                      (manual or {}).get("order_fields"))
        rec = ADP.reprice_manual_order(
            result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
            supplier_id=(manual or {}).get("supplier_id"),
            order_ids=_order_ids(ctx["raw_orders"]),
            missing_fields=(manual or {}).get("missing_fields") or [],
            order_fields=(manual or {}).get("order_fields") or {})
        manual_quote = rec.manual_quote
        switched = False
        c = next((x for x in (result.get("comparisons") or [])
                  if x.get("order_id") == oid), None)
    else:
        p_sel = next((x for x in c.get("proposals") or []
                      if x.get("supplier_id") == c.get("selected_supplier")), None)
        new_sid = str(body.get("supplier_id") or "").strip()
        switched = bool(new_sid and new_sid != c.get("selected_supplier"))
        if switched:
            p_new = next((x for x in c.get("proposals") or []
                          if x.get("supplier_id") == new_sid), None)
            if p_new is None:
                raise ADP.RecalcRejected("PROPOSAL_NOT_FOUND",
                                         RECALC_ERRORS["PROPOSAL_NOT_FOUND"],
                                         {"order_id": oid, "supplier_id": new_sid})
            c["selected_supplier"] = new_sid
            c["selection_source"] = "manual"
            c["selected_complete"] = bool(p_new.get("complete"))
            for x in c.get("proposals") or []:
                x["is_selected"] = (x.get("supplier_id") == new_sid)

        if CC.manual_ok(p_sel) and not switched:
            # v8：已放行票的内联改箱型/箱数 —— 合并进人工段后重算，
            # **不能**回落 reprice_order_segments（那会把 complete=false 的
            # 人工票判成 under_constraint=false，整票金额置空/倒退红级）。
            q = p_sel.get("manual_quote") or {}
            merged = _released_merge_segments(p_sel, body.get("segments") or [])
            specs = _resolve_manual_specs(merged, ctx, result, oid,
                                          q.get("order_fields"))
            rec = ADP.reprice_manual_order(
                result, oid, specs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
                supplier_id=c.get("selected_supplier"),
                order_ids=_order_ids(ctx["raw_orders"]),
                missing_fields=q.get("missing_fields") or [],
                order_fields=q.get("order_fields") or {})
            manual_quote = rec.manual_quote
        else:
            # Q4：切供应商一律用新供应商的推荐段（唯一清空 savedSegments 的路径）
            segs = [] if switched else (body.get("segments") or [])
            rec = ADP.reprice_order_segments(
                result, oid, segs, rate_index, ctx["volume_map"], R.B.RuleConfig(),
                supplier_id=c.get("selected_supplier"))
            if switched:
                result["dispatch"] = []
                for x in result.get("comparisons") or []:
                    result["dispatch"].extend(B.build_dispatch(x, R.B.RuleConfig()))
            _sync_universe(result, oid)

    block = _one_block(oid, result, ctx, names, rate_index)
    if switched:
        block["status"]["state"] = "clean"
        block["status"]["manual_adjusted"] = False
        block["status"]["saved_at"] = ""
    data = {
        "order_id": oid,
        "supplier_id": (c or {}).get("selected_supplier") or rec.supplier_id,
        "block": block,
        "segments": block["segments"],
        "proposals": [asdict(x) for x in rec.proposals],
        "total_amount": block["total_amount"],
        "best": rec.best,
        "worst": rec.worst,
        "cost_summary": _cost_summary(result, _order_ids(ctx["raw_orders"])),
        "manually_adjusted": True,
        "saved_at": rec.saved_at,
        "other_orders_unchanged": _others_fingerprint(result, oid) == before,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "switched": switched,
        # ★ v7 新增
        "manual_quote": manual_quote,
        "released": bool(manual_quote and manual_quote.get("released")),
        "result_comparisons": result.get("comparisons") or [],
    }
    if slow:
        data["slow_path"] = True
    return data
