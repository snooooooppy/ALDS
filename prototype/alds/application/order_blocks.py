# -*- coding: utf-8 -*-
"""工作台 v7 十二列订单块装配（纯函数、零 IO）。

前端只用「段游标」渲染、**零推导**；跨行合并的 ``row_start / row_span`` 与
箱型下拉选项全部由后端算好（前端没有 ``volume_map`` / ``rate_index``，Q1 已
禁止前端查价）。

决定性的实现纪律（docs/19 §3.5.3 / §8-4）：
``unit_id`` 由 ``volume_sim.build_ship_units_v2`` 生成（单温区 = ``oid``，
多温区 = ``f"{oid}#{zone_id}"``）。字符串排序 ``oid#Z_15_25`` 在 ``oid#Z_2_8``
**之前**，与温区首现顺序相反，因此**必须**用 ``{zone_id: unit_id}`` 映射把
「订单原始行 → 温区段 → 箱型段」配对，**禁止**用 ``enumerate`` 下标或字符串
排序配对（v5 的 ``boxPlanTable()`` 就是因为没有该映射才把整票箱型串塞进每行）。

v7 相对 v6 的变化（R4 / R5 / R6 / R8）：

* 列数 14 → **12**（去掉「方案编号」「中心编号」），合并键 ``{AE,J,N}`` →
  ``{AC,H,L}``；列宽合计 1008px 由前端 ``colgroup`` 照抄 ``COLUMN_WIDTHS``。
* 每个块附 ``assign``：**所有异常票都可赋值**。A 档 ``mode='box'``（真实报价
  链路，直接指定箱型箱数）；B 档 ``mode='missing_data'``（补订单字段 +
  人工填写单价）。判据全部来自数据，不硬编码订单号。
* ``assign.box_by_zone`` 为「每个候选温区 → 该供应商箱型候选」，含 ``has_rate``；
  前端据此决定是否显示「人工填写单价」，**不需要自己查价**。
* 红级判定加 ``released``：人工放行票不再判红级（架构裁决①）。
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from alds.domain import engine as _engine
from alds.domain import schema as SCH
from alds.domain import costs as CC
from alds.adapters import channel_w as ADP

# 冻结内核别名（保持历史代码中的 B 名称不变）。
B = _engine.B

_Q2 = Decimal("0.01")

# 12 列表头（顺序即列序，前端直接照抄，不在 JS 里另写一份）
BLOCK_COLUMNS = ["选择", "供应商", "申请人", "SAP编码", "药品名称", "温区",
                 "数量", "状态", "推荐箱型", "箱数", "单箱金额", "整票金额"]

# 12 列宽度（px，合计 1008；1366 视口下不横滚——结果页硬边界）
COLUMN_WIDTHS = [44, 84, 68, 108, 152, 68, 84, 88, 84, 52, 72, 104]

# 纵向合并键（A–C 三列一组 = 选择/供应商/申请人；H = 状态；L = 整票金额）
ROWSPAN_KEYS = ("AC", "H", "L")

BLOCK_NOTE = "「数量」是订单原始数量不可改；可改的是「箱数」；同一温区的行会聚拢显示。"


def _q2(value) -> str:
    """金额统一 2 位小数（``Decimal``，禁用 float 求和）。"""
    if value in (None, ""):
        return ""
    return str(Decimal(str(value)).quantize(_Q2, rounding=ROUND_HALF_UP))


def _zone_of_row(raw_row: dict, zone_registry: dict) -> tuple:
    """订单原始行 → 首个 ``(zone_id, group_id)``（兼容旧调用；v8 内部改用 :func:`_row_zone_hits`）。

    识别失败返回 ``("", "")``（该行仍会展示，只是拿不到箱型段，由占位段承接）。
    """
    toks = B.split_zone_raw((raw_row or {}).get("运输温区", ""))
    if not toks:
        return "", ""
    hit = B.norm_zone_token(toks[0], zone_registry)
    return (hit[0], hit[1]) if hit else ("", "")


def _row_zone_hits(raw_row: dict, zone_registry: dict) -> list:
    """订单原始行 → ``[(zone_id, group_id, 原始温区写法)]``。

    v8：一行写多个温区（``2-8℃|15~25℃``）时返回多项，块里拆成多行展示；
    全都不认识时返回 ``[("", "", 原始写法)]``，仍保留一行占位，由
    「缺失数据需求」补温区。这样 P143 这类「一行两温区」也能逐温区人工指定。
    """
    toks = B.split_zone_raw((raw_row or {}).get("运输温区", ""))
    hits = []
    for t in toks:
        hit = B.norm_zone_token(t, zone_registry)
        if hit:
            hits.append((hit[0], hit[1], t))
    if not hits:
        return [("", "", (toks[0] if toks else ""))]
    return hits


def _order_dest_city(raw_rows: list, region_dict: dict) -> str:
    """订单级目的城市（首行解析；与 ``_assign_payload`` 的 dest_city 同源）。"""
    first = raw_rows[0] if raw_rows else {}
    city_raw = str(first.get("医院所在城市", "") or "").strip()
    if not city_raw:
        return ""
    dest, _issue = B.norm_city(city_raw, region_dict or {})
    return dest or ""


def _zone_group_map(zone_registry: dict) -> dict:
    """``zone_id → group_id``（由唯一 registry 反查，不另造常量表）。"""
    out = {}
    for _key, hit in (zone_registry or {}).items():
        if not hit:
            continue
        zid, gid = hit[0], hit[1]
        if zid and zid not in out:
            out[zid] = gid
    return out


def union_box_options(supplier_id: str, zone_id: str, group_id: str,
                      origin: str, dest: str, *, geo_index: dict,
                      volume_map: dict, rate_index: dict,
                      allowed_by_zone: dict) -> list:
    """箱型下拉候选 = 温区白名单 ∩ 该供应商提供的箱型，并标注有无报价。

    ``has_rate=False`` 的项**不做 disabled**：A-12 要求用户选到无报价箱型时
    能看到「该箱型在 X 无报价」的具体原因，disabled 会让提示永远出不来；
    前端用 ``title`` 预先提示「选择后将提示无报价」。
    """
    sid = str(supplier_id or "")
    allowed = set((allowed_by_zone or {}).get(zone_id) or [])
    offered = sorted({box for (s, box) in (geo_index or {}).keys() if s == sid})
    out = []
    for box in offered:
        if allowed and box not in allowed:
            continue
        band = (volume_map or {}).get((sid, group_id, box)) if group_id else None
        has_rate = bool(band) and (
            (sid, group_id, band, origin, dest) in (rate_index or {}))
        out.append({"box_id": box, "has_rate": has_rate, "label": box,
                    "reason": "" if has_rate else "无报价"})
    return out


def _offered_boxes(supplier_id: str, geo_index: dict,
                   allowed_by_zone: dict, zone_id: str) -> list:
    sid = str(supplier_id or "")
    allowed = set((allowed_by_zone or {}).get(zone_id) or [])
    boxes = sorted({box for (s, box) in (geo_index or {}).keys() if s == sid})
    return [b for b in boxes if not allowed or b in allowed]


def _has_any_rate(supplier_ids, group_id: str, origin: str, dest: str, *,
                  geo_index: dict, volume_map: dict, rate_index: dict,
                  allowed_by_zone: dict, zone_id: str) -> bool:
    """该温区组在该线路上是否**至少有一家**真实报价（决定是否需要人工填单价）。"""
    if not group_id or not dest:
        return False
    for sid in supplier_ids or []:
        for box in _offered_boxes(sid, geo_index, allowed_by_zone, zone_id):
            band = (volume_map or {}).get((sid, group_id, box))
            if band and (sid, group_id, band, origin, dest) in (rate_index or {}):
                return True
    return False


def _pack(result: dict, raw_orders: list, supplier_names: dict,
          zone_registry: dict, geo_index: dict, volume_map: dict,
          rate_index: dict, allowed_by_zone: dict,
          capacity_source_map: dict = None, region_dict: dict = None,
          default_origin: str = "", released=None,
          visible_suppliers=None) -> dict:
    """把一次装配要用的索引全部预计算一次（避免逐块重复扫描）。"""
    rows_by_order = {}
    for raw in raw_orders or []:
        oid = SCH.order_key(raw)
        rows_by_order.setdefault(oid, []).append(raw)
    cmp_by_order = {c.get("order_id"): c for c in (result.get("comparisons") or [])}
    unit_by_order = {}
    for u in result.get("units") or []:
        unit_by_order.setdefault(u.get("order_id"), []).append(u)
    excluded_ids, fatal_ids = CC.blocked_orders(result)
    # 逐票红级集合（前端按票定位用；与 summarize_costs 同一个 blocked_orders）
    excluded_by_order, fatal_by_order = {}, {}
    for x in result.get("excluded") or []:
        oid = str(x.get("order_id") or "").strip() or \
            str(x.get("unit_id") or "").split("#")[0]
        if oid:
            excluded_by_order[oid] = str(x.get("reason") or "")
    for x in result.get("rejects") or []:
        if str(x.get("severity") or "").upper() != "FATAL":
            continue
        oid = str(x.get("order_id") or "").strip() or \
            str(x.get("unit_id") or "").split("#")[0]
        if oid:
            fatal_by_order.setdefault(oid, []).append(str(x.get("reason_code") or ""))
    # v8 W-2：整票被领域层跳过（如一行两温区 MULTI_ZONE_IN_LINE）时
    # comparisons 里根本没有该票，成本汇总按「红级阻断」计；块状态必须同源。
    no_cmp_ids = set(rows_by_order) - set(cmp_by_order)
    return {
        "rows_by_order": rows_by_order,
        "cmp_by_order": cmp_by_order,
        "unit_by_order": unit_by_order,
        "no_cmp_ids": no_cmp_ids,
        "supplier_names": supplier_names or {},
        "zone_registry": zone_registry or {},
        "zone_group": _zone_group_map(zone_registry),
        "geo_index": geo_index or {},
        "volume_map": volume_map or {},
        "rate_index": rate_index or {},
        "allowed_by_zone": allowed_by_zone or {},
        "capacity_source_map": capacity_source_map or {},
        "region_dict": region_dict or {},
        "default_origin": str(default_origin or "").strip() or "苏州",
        "excluded_ids": excluded_ids,
        "fatal_ids": fatal_ids,
        "excluded_by_order": excluded_by_order,
        "fatal_by_order": fatal_by_order,
        "released": set(released or ()),
        "visible_suppliers": list(visible_suppliers or []),
    }


def _is_blocked(oid: str, pack: dict, has_priced: bool) -> bool:
    """红级判定与 ``workbench_cost.summarize_costs`` 完全同源（含人工放行豁免）。

    v8 W-2：整票没有进入 ``comparisons``（领域层直接跳过，如一行两温区）
    与成本汇总一样判红级，不再显示成「无可用方案」。
    """
    if oid in (pack.get("no_cmp_ids") or ()):
        return True
    return CC.is_blocked(oid, pack["excluded_ids"], pack["fatal_ids"],
                         pack.get("released"), has_priced)


def _seg_amount(line: dict) -> str:
    return _q2(line.get("amount"))


def _seg_unit_price(line: dict) -> str:
    """段单箱金额：单箱型取报价单价；组合箱型按 金额/箱数 折算（仅供展示）。"""
    parts = line.get("parts") or []
    if len(parts) == 1:
        return _q2(parts[0].get("unit_price"))
    n = int(line.get("n_boxes") or 0)
    if n > 0 and line.get("amount") not in (None, ""):
        return _q2(Decimal(str(line["amount"])) / n)
    return ""


def _anomaly_text(oid: str, pack: dict, cmp_row: dict, p_sel: dict) -> tuple:
    """异常说明 + 修改意见（中文、零内部代码）。"""
    codes = []
    for x in (pack["excluded_by_order"].get(oid) and
              [pack["excluded_by_order"][oid]] or []):
        codes.append(str(x))
    codes.extend(pack["fatal_by_order"].get(oid) or [])
    for p in (cmp_row or {}).get("proposals") or []:
        if p.get("complete"):
            continue
        codes.extend(str(r) for r in (p.get("incomplete_reasons") or []))
    if p_sel and p_sel.get("constraint_reason_cn") and not p_sel.get("under_constraint", True):
        codes.append("本轮人工约束下不可计价")
    cleaned = [SCH.scrub_internal_codes(c).strip() for c in codes if str(c).strip()]
    seen, text = set(), []
    for c in cleaned:
        if c and c not in seen:
            seen.add(c)
            text.append(c)
    text_cn = "；".join(text) or "该订单当前没有可执行方案"
    need = ADP.need_change("；".join(seen) or "INCOMPLETE", "", oid)
    suggestion = f"字段：{need['field']}；建议：{need['suggested_action']}"
    return text_cn, suggestion


def _assign_payload(oid: str, pack: dict, supplier_id: str, segments: list,
                    dest_city: str = "") -> dict:
    """``assign``：**所有异常票都可赋值**（A 档 box / B 档 missing_data）。

    判据全部来自数据：温区能否归一、城市能否归一、该温区组在该线路是否有
    真实报价。任一不成立即进「缺失数据需求」，并给出 ``missing_fields``
    （字段名 / 当前值 / 可选项 / 是否必填）——前端不自造文案。

    v8 增量（问题 1/2 的直接修复）：

    * 候选箱型按**供应商**下发（``box_by_supplier``），弹窗切供应商不再拿错候选；
    * 候选一律用**订单级目的城市**计算，不会因为「该温区没有发运单元」而把
      全部箱型标成「无报价」；
    * 下发 ``current``（当前箱型/箱数/单价），「修改已处理票」可直接预填；
    * ``requires_price_by_supplier`` 按**当前供应商**判定，不再「别家有价就算有价」。
    """
    raw_rows = pack["rows_by_order"].get(oid) or []
    first = raw_rows[0] if raw_rows else {}
    if not dest_city:
        dest_city = _order_dest_city(raw_rows, pack["region_dict"])
    dest = dest_city
    city_raw = str(first.get("医院所在城市", "") or "").strip()
    city_ok = bool(dest)
    zone_ids = list(dict.fromkeys(
        str(s.get("zone_id") or "") for s in segments or []
        if str(s.get("zone_id") or "")))
    zone_ok = bool(zone_ids)
    origin = pack["default_origin"]
    zone_group = pack["zone_group"]

    zone_options = [{"zone_id": zid, "label": SCH.ZONE_CN.get(zid, zid),
                     "group_id": zone_group.get(zid, "")}
                    for zid in sorted(zone_group)]
    suppliers = pack["visible_suppliers"] or sorted(
        {s for (s, _b) in (pack["geo_index"] or {})})
    sid0 = supplier_id or (suppliers[0] if suppliers else "")
    zones_for_opts = list(zone_ids) or [z["zone_id"] for z in zone_options]

    def _opts(sid: str, zid: str) -> list:
        return union_box_options(
            sid, zid, zone_group.get(zid, ""), origin, dest,
            geo_index=pack["geo_index"], volume_map=pack["volume_map"],
            rate_index=pack["rate_index"], allowed_by_zone=pack["allowed_by_zone"])

    # 每个候选温区 → 默认供应商候选（兼容旧字段）；每个供应商 → 各温区候选（v8）
    box_by_zone = {z["zone_id"]: _opts(sid0, z["zone_id"]) for z in zone_options}
    box_by_supplier = {
        sid: {zid: _opts(sid, zid) for zid in zones_for_opts}
        for sid in suppliers
    }

    def _needs_price(sid: str) -> bool:
        if not city_ok or not zone_ok:
            return True
        for zid in zones_for_opts:
            gid = zone_group.get(zid, "")
            if _has_any_rate([sid], gid, origin, dest,
                             geo_index=pack["geo_index"],
                             volume_map=pack["volume_map"],
                             rate_index=pack["rate_index"],
                             allowed_by_zone=pack["allowed_by_zone"],
                             zone_id=zid):
                return False
        return True

    requires_by_sup = {sid: _needs_price(sid) for sid in suppliers}
    requires_price = bool(requires_by_sup.get(sid0, True))

    missing = []
    if not city_ok:
        missing.append({
            "field": "医院所在城市", "label": "医院所在城市",
            "current_value": city_raw, "kind": "text", "required": True,
            "options": [], "hint": "请填写标准地级市名称（如「苏州市」），勿填省级",
        })
    if not zone_ok:
        missing.append({
            "field": "运输温区", "label": "运输温区",
            "current_value": str(first.get("运输温区", "") or ""),
            "kind": "select", "required": True,
            "options": [{"value": z["zone_id"], "label": z["label"]} for z in zone_options],
            "hint": "原订单温区无法识别，请选择本票温区",
        })
    if requires_price:
        missing.append({
            "field": "单价（元/箱）", "label": "人工填写单价（元/箱）",
            "current_value": "", "kind": "money", "required": True,
            "options": [], "hint": "系统不推断单价、不填 0、不拿别家报价顶替；留空无法保存",
        })

    reason_cn = ""
    if not city_ok:
        reason_cn = "医院所在城市无法归一，缺少目的城市，无法确定线路报价"
    elif not zone_ok:
        reason_cn = "运输温区无法归一，缺少温区组，无法确定报价档位"
    elif requires_price:
        reason_cn = "当前供应商在该温区/线路没有报价，请人工填写单价或换一家供应商"

    # 一行写多个温区：弹窗里给明确提示（P143 类）
    split_rows = []
    for r in raw_rows:
        toks = B.split_zone_raw(r.get("运输温区", ""))
        if len(toks) > 1:
            split_rows.append({"raw": str(r.get("运输温区", "") or ""), "zones": toks})

    current = [{
        "zone_id": str(s.get("zone_id") or ""),
        "box_id": str(s.get("box_id") or ""),
        "n_boxes": int(s.get("n_boxes") or 0),
        "unit_price": str(s.get("unit_price") or ""),
        "amount": str(s.get("amount") or ""),
    } for s in (segments or [])]

    return {
        "assignable": True,
        "mode": "missing_data" if missing else "box",
        "code": ("CITY_INVALID" if not city_ok else
                 ("MANUAL_ZONE_UNKNOWN" if not zone_ok else
                  ("NO_RATE_FOR_BOX" if requires_price else "MANUAL_REQUIRED"))),
        "reason_cn": reason_cn,
        "advice_cn": ("按「缺失数据需求」补齐字段并填写人工单价后保存"
                      if missing else "直接选择箱型与箱数后保存，金额按供应商真实报价计算"),
        "requires_price": bool(requires_price),
        "requires_price_by_supplier": requires_by_sup,
        "missing_fields": missing,
        "zone_options": zone_options,
        "box_by_zone": box_by_zone,
        "box_by_supplier": box_by_supplier,
        "current": current,
        "split_rows": split_rows,
        "suppliers": suppliers,
        "default_supplier": sid0,
        "default_origin": origin,
        "dest_city": dest,
    }


def _one_block(oid: str, pack: dict) -> dict:
    """装配单票 12 列块（A–C 三列一组 / H 状态 / L 整票金额 各 1 个合并单元格）。

    v8 关键修正：
    * **一行多温区**（``2-8℃|15~25℃``）拆成多个展示行与段，逐温区可指定；
    * 段取行时同时按 ``unit_id`` 与 ``zone_id`` 反查，**人工合成行**（没有发运
      单元的温区）也能被块读回，不会出现「保存成功但段是空的」；
    * 占位段的箱型候选用**订单级目的城市**计算，不再全部「无报价」。
    """
    raw_rows = pack["rows_by_order"].get(oid) or []
    c = pack["cmp_by_order"].get(oid) or {}
    sid = str(c.get("selected_supplier") or "")
    p_sel = next((x for x in (c.get("proposals") or [])
                  if x.get("supplier_id") == sid), None)
    dest_city = _order_dest_city(raw_rows, pack["region_dict"])
    # 已补齐过城市的票（B 档）：块候选与人工弹窗应继续用补齐后的城市算价，
    # 否则「重新打开修改」会看到全部「无报价」，与保存时用的城市不一致。
    corrected_city = str((((p_sel or {}).get("manual_quote") or {})
                          .get("order_fields") or {}).get("医院所在城市") or "").strip()
    if corrected_city:
        dest_city = _order_dest_city([{"医院所在城市": corrected_city}],
                                     pack["region_dict"]) or dest_city

    # ---- 1. 行 → 温区；一行多温区拆成多条 entry；按温区首现顺序聚拢 ----
    entries, split_rows = [], []
    for r in raw_rows:
        hits = _row_zone_hits(r, pack["zone_registry"])
        if len(hits) > 1:
            split_rows.append(str(r.get("运输温区", "") or ""))
        for idx, (zid, gid, token) in enumerate(hits):
            entries.append({"zid": zid, "gid": gid, "token": token, "raw": r,
                            "split_idx": idx, "split_count": len(hits)})

    # 已指定/已放行的人工行可能修正了「温区无法识别」的行：先映射再建展示行
    lines_by_unit, lines_by_zone = {}, {}
    for ln in (p_sel or {}).get("lines") or []:
        uid = str(ln.get("unit_id") or "")
        zid = str(ln.get("zone_id") or "")
        if uid:
            lines_by_unit[uid] = ln
        if zid and zid not in lines_by_zone:
            lines_by_zone[zid] = ln
    manual_zone = next((str(ln.get("zone_id") or "") for ln in
                        ((p_sel or {}).get("lines") or []) if ln.get("zone_id")), "")
    if manual_zone:
        for e in entries:
            if not e["zid"] and e["split_count"] == 1:
                e["zid"] = manual_zone
                e["gid"] = pack["zone_group"].get(manual_zone, "")
                e["token"] = SCH.ZONE_CN.get(manual_zone, manual_zone)

    zone_order = []
    for e in entries:
        if e["zid"] not in zone_order:
            zone_order.append(e["zid"])
    ordered = [e for zid in zone_order for e in entries if e["zid"] == zid]

    rows = []
    for e in ordered:
        r = e["raw"]
        qty = str(r.get("数量（不拆盒发货，单只产品请注意数量）", "") or "").strip()
        unit = str(r.get("最小包装单位", "") or "").strip()
        dup = e["split_count"] > 1 and e["split_idx"] > 0
        split_title = ""
        if e["split_count"] > 1:
            split_title = (f"该订单行原始运输温区为「{r.get('运输温区', '')}」，"
                           f"已拆成 {e['split_count']} 个温区行；数量为订单原始总数")
        rows.append({
            "sap_code": str(r.get("药物SAP编码", "") or "").strip(),
            "drug_name": str(r.get("药物名称", "") or "").strip(),
            "zone_label": e["token"],   # F 列：拆分后该行的温区写法
            "qty_text": "" if dup else (qty + (" " + unit if unit else "")).strip(),
            "unit": unit,
            "split": e["split_count"] > 1,
            "split_index": e["split_idx"],
            "row_title": split_title,
        })

    # ---- 2. 段：按 {zone_id: unit_id} + {zone_id: line} 双索引配对 ----
    unit_by_zone = {}
    for u in pack["unit_by_order"].get(oid) or []:
        unit_by_zone[str(u.get("zone_id") or "")] = u

    zone_rows, zone_group_of = {}, {}
    for e in entries:
        zid = e["zid"]
        zone_rows[zid] = zone_rows.get(zid, 0) + 1
        if e["gid"] and zid not in zone_group_of:
            zone_group_of[zid] = e["gid"]

    # 可编辑段的兜底供应商：选中 → 推荐 → 第一家可见（v6 的 B3 缺陷源）
    edit_sid = sid or str(c.get("recommended_supplier") or "") or (
        (pack["visible_suppliers"] or [""])[0])
    single_zone = len([z for z in zone_order if z]) <= 1

    segments, cursor = [], 1
    for zid in zone_order:
        span = int(zone_rows.get(zid) or 0)
        u = unit_by_zone.get(zid)
        ln = lines_by_unit.get(str((u or {}).get("unit_id") or "")) if u else None
        if ln is None:
            # v8：没有发运单元时也要按温区反查人工合成行（问题 2 的根因之一）
            ln = lines_by_zone.get(zid)
        label = SCH.ZONE_CN.get(zid, zid or "")
        gid = (zone_group_of.get(zid) or str((ln or {}).get("group_id") or "")
               or str((u or {}).get("group_id") or ""))
        if ln is None:
            # 该温区未生成可执行方案（红级阻断 / 无可用箱型）：占位段保证列不错位；
            # 候选按订单级目的城市算，人工赋值才有落点（R5 / v8）
            options = union_box_options(
                edit_sid, zid, gid,
                str((u or {}).get("origin_city") or pack["default_origin"]),
                str((u or {}).get("dest_city") or dest_city),
                geo_index=pack["geo_index"], volume_map=pack["volume_map"],
                rate_index=pack["rate_index"],
                allowed_by_zone=pack["allowed_by_zone"])
            segments.append({
                "unit_id": str((u or {}).get("unit_id") or "") or (
                    oid if single_zone or not zid else f"{oid}#{zid}"),
                "zone_id": zid, "zone_label": label, "group_id": gid,
                "box_id": "", "n_boxes": 0,
                "unit_price": "", "amount": "",
                "row_start": cursor, "row_span": span,
                "box_options": options, "editable": bool(zid),
                "edit_sid": edit_sid,
                "note": "该温区未生成可执行方案，可人工指定",
            })
            cursor += span
            continue
        boxes = ln.get("boxes") or []
        box_ids = [str(b.get("box_id") or "") for b in boxes if b.get("box_id")]
        options = union_box_options(
            (sid or edit_sid), zid, str(ln.get("group_id") or gid),
            str(ln.get("origin_city") or pack["default_origin"]),
            str(ln.get("dest_city") or dest_city),
            geo_index=pack["geo_index"], volume_map=pack["volume_map"],
            rate_index=pack["rate_index"],
            allowed_by_zone=pack["allowed_by_zone"])
        segments.append({
            "unit_id": str(ln.get("unit_id") or ""),
            "zone_id": zid, "zone_label": label, "group_id": gid,
            "box_id": ",".join(box_ids),
            "n_boxes": int(ln.get("n_boxes") or 0),
            "unit_price": _seg_unit_price(ln), "amount": _seg_amount(ln),
            "row_start": cursor, "row_span": span,
            "box_options": options,
            "editable": bool(box_ids),
            "edit_sid": sid or edit_sid,
            "note": "" if len(box_ids) <= 1 else "组合箱型（多箱型拼装），改箱型将改为单箱型",
        })
        cursor += span

    # ---- 3. 跨度自校验（失败即抛，属缺陷） ----
    covered = sum(s["row_span"] for s in segments)
    if covered != len(rows):
        raise ValueError(f"订单 {oid} 段跨度合计 {covered} ≠ 行数 {len(rows)}")

    # ---- 4. 状态（六态：完整 / 异常·未计入成本 / 无可用方案 / 红级阻断 / 人工指定·已计入） ----
    props = c.get("proposals") or []
    has_priced = bool(CC.priced(props))
    complete = bool((p_sel or {}).get("complete"))
    under = bool((p_sel or {}).get("under_constraint", True))
    manual = bool((p_sel or {}).get("manually_adjusted"))
    released = CC.manual_ok(p_sel)
    if released:
        status = {"text": "人工指定·已计入", "kind": "blue", "complete": False,
                  "state": "saved", "manual_adjusted": True, "saved_at": "",
                  "manual_released": True}
    elif _is_blocked(oid, pack, has_priced):
        status = {"text": "红级阻断", "kind": "bad", "complete": False,
                  "state": "clean", "manual_adjusted": False, "saved_at": "",
                  "manual_released": False}
    elif not has_priced:
        status = {"text": "无可用方案", "kind": "warn", "complete": False,
                  "state": "clean", "manual_adjusted": manual, "saved_at": "",
                  "manual_released": False}
    elif not complete or not under:
        status = {"text": "异常·未计入成本", "kind": "warn", "complete": False,
                  "state": "clean", "manual_adjusted": manual, "saved_at": "",
                  "manual_released": False}
    else:
        status = {"text": "完整", "kind": "ok", "complete": True,
                  "state": "saved" if manual else "clean",
                  "manual_adjusted": manual, "saved_at": "",
                  "manual_released": False}

    text_cn, suggestion_cn = _anomaly_text(oid, pack, c, p_sel)
    if split_rows:
        raw_zones = "；".join(x for x in split_rows if x)
        text_cn = (f"该订单有 {len(split_rows)} 行写了多个温区（{raw_zones}），"
                   f"已按温区拆成多行；请分别指定各温区的箱型与箱数。"
                   + ("" if text_cn in ("", "该订单当前没有可执行方案")
                      else "；" + text_cn))
        suggestion_cn = ("在「人工指定」弹窗中逐温区选择箱型与箱数；"
                         "如需修改订单原始数据，请把该行拆成两行后重新载入。")
    supplier_options = [{
        "supplier_id": str(p.get("supplier_id") or ""),
        "label": ADP.supplier_label(str(p.get("supplier_id") or ""),
                                     pack["supplier_names"]),
        "complete": bool(p.get("complete")),
        "total_amount": _q2(p.get("total_amount")),
    } for p in props]

    first = raw_rows[0] if raw_rows else {}
    return {
        "order_id": oid,
        "supplier_id": sid,
        "supplier_label": ADP.supplier_label(sid, pack["supplier_names"]),
        "applicant": str(first.get("提交人", "") or "").strip(),
        "plan_no": str(first.get("方案编号", "") or "").strip(),
        "center_no": str(first.get("中心编号（如：01， 02）", "") or "").strip(),
        "status": status,
        "total_amount": _q2((p_sel or {}).get("total_amount")),
        "rows": rows,
        "segments": segments,
        "rowspan": {k: len(rows) for k in ROWSPAN_KEYS},
        "note": BLOCK_NOTE,
        "supplier_options": supplier_options,
        "anomaly": {"show": not (status["complete"] or status["manual_released"]),
                    "text": text_cn, "suggestion": suggestion_cn},
        "assign": _assign_payload(oid, pack, edit_sid, segments, dest_city),
        "box_catalog": {s["zone_id"]: s["box_options"] for s in segments},
        "default_origin": pack["default_origin"],
        "manual": dict((p_sel or {}).get("manual_quote") or {}),
    }


def build_order_blocks(result: dict, raw_orders: list, supplier_names: dict,
                       zone_registry: dict, geo_index: dict, volume_map: dict,
                       rate_index: dict, allowed_by_zone: dict,
                       capacity_source_map: dict = None,
                       region_dict: dict = None, default_origin: str = "",
                       released=None, visible_suppliers=None) -> list:
    """按订单文件顺序装配全部 12 列块。"""
    pack = _pack(result, raw_orders, supplier_names, zone_registry, geo_index,
                 volume_map, rate_index, allowed_by_zone, capacity_source_map,
                 region_dict, default_origin, released, visible_suppliers)
    order = []
    for raw in raw_orders or []:
        oid = SCH.order_key(raw)
        if oid not in order:
            order.append(oid)
    for oid in (result.get("comparisons") or []):
        if oid.get("order_id") not in order:
            order.append(oid["order_id"])
    return [_one_block(oid, pack) for oid in order]


def build_one_block(order_id: str, result: dict, raw_orders: list = None,
                    supplier_names: dict = None, zone_registry: dict = None,
                    geo_index: dict = None, volume_map: dict = None,
                    rate_index: dict = None, allowed_by_zone: dict = None,
                    capacity_source_map: dict = None, pack: dict = None,
                    region_dict: dict = None, default_origin: str = "",
                    released=None, visible_suppliers=None) -> dict:
    """只装配一块（``/api/recalc_order`` 快路径用，避免重复扫全部订单）。

    ``pack`` 可由调用方预先算好复用；不给则用其余参数现算。
    """
    if pack is None:
        pack = _pack(result, raw_orders or [], supplier_names or {},
                     zone_registry or {}, geo_index or {}, volume_map or {},
                     rate_index or {}, allowed_by_zone or {},
                     capacity_source_map, region_dict, default_origin,
                     released, visible_suppliers)
    return _one_block(str(order_id or "").strip(), pack)


def make_pack(result: dict, raw_orders: list, supplier_names: dict,
              zone_registry: dict, geo_index: dict, volume_map: dict,
              rate_index: dict, allowed_by_zone: dict,
              capacity_source_map: dict = None, region_dict: dict = None,
              default_origin: str = "", released=None,
              visible_suppliers=None) -> dict:
    """对外暴露索引包构造函数（``/api/recalc_order`` 一次模拟多次重算时复用）。"""
    return _pack(result, raw_orders, supplier_names, zone_registry, geo_index,
                 volume_map, rate_index, allowed_by_zone, capacity_source_map,
                 region_dict, default_origin, released, visible_suppliers)
