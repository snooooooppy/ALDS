# -*- coding: utf-8 -*-
"""工作台 v5 适配层（纯函数）：把 v5 对外数据/参数整形为领域层期望形态。

只接受已解析的 dict / list；只**读取**领域层纯函数（``volume_sim`` / ``boxrec``），
不修改领域层任何代码，也不写文件、不发网络请求、不回填被停用的报价字段。

通道 S（自检）完全不经过本模块；通道 W 的 α 注入、几何推导、单订单重算、
异常中文化全部在此隔离完成。无新增第三方依赖。
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from alds.domain import engine as B
from alds.domain import packing as V
from alds.domain import schema as SCH

# 重新导出，便于调用方从适配层一处取用（定义在 v5_schema 以保持单一真源）。
BackupSplit = SCH.BackupSplit

_Q2 = Decimal("0.01")


@dataclass(frozen=True)
class CapProjection:
    """5 列适配矩阵 → 领域层 ``cap_rows`` 的维度桥接结果。"""

    cap_rows: list
    source_map: dict
    hit_count: int
    miss_count: int
    notes: tuple = ()


@dataclass(frozen=True)
class OrderPatch:
    """单订单增量重算结果。"""

    order_id: str
    amount: str
    dispatch_rows: list
    manually_adjusted: bool
    saved_at: str
    other_orders_unchanged: bool


# ---------------------------------------------------------------------------
# 1. 报价行规范化（停用 10 字段：只保留 12 个内部字段，不补任何默认值）
# ---------------------------------------------------------------------------
def normalize_quote_rows(rows: list, headers: list = None) -> list:
    """12 中文 / 22 英文 → 12 个内部字段。

    被停用的 10 个字段在此**直接丢弃**（不是补默认值、不是回填、不是隐藏页）；
    ``_file`` / ``_row`` 是 ``load_all`` 附加的追溯元数据，予以保留。
    ``headers`` 仅作签名兼容，不参与裁剪。
    """
    mapping = SCH.mapping_for("quotes")
    allowed = set(SCH.QUOTE_12_EN) | {"_file", "_row"}
    out = []
    for r in rows or []:
        d = {}
        for k, v in r.items():
            en = mapping.get(k, k)
            if en in allowed:
                d[en] = v
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# 2. α 注入 / 有效容积只读计算
# ---------------------------------------------------------------------------
def inject_alpha(geo_rows: list, alpha) -> list:
    """逐行把批级 α 写进 ``volume_threshold_factor``（只改内存 dict，不落盘）。

    ``volume_sim.build_box_geo_index`` 从数据行读该字段，故领域层零改动；
    8 列模板不含该列，注入正好补上；``effective_volume_l`` 不注入，
    缺失时 ``build_box_geo_index`` 得 ``filled=None``，不触发冲突校验。
    """
    a = SCH.validate_alpha(alpha)
    return [dict(r, volume_threshold_factor=a) for r in (geo_rows or [])]


def compute_effective_volume(geo_rows: list, alpha) -> list:
    """按 D 项公式计算有效容积，仅供在线预览**只读**显示。

    ``usable_volume_l = (inner_l_mm × inner_w_mm × inner_h_mm) / 1_000_000 × α``；
    单位 cm 时除数为 1_000（沿用领域层既有逻辑）。结果写入附加键
    ``_effective_volume_l``，不落盘、不落档、不进报价。
    """
    a = Decimal(SCH.validate_alpha(alpha))
    out = []
    for r in geo_rows or []:
        d = dict(r)
        try:
            unit = str(d.get("dim_unit") or "mm").strip()
            div = Decimal(1_000_000) if unit == "mm" else Decimal(1_000)
            length = Decimal(str(d.get("inner_l_mm") or "0"))
            width = Decimal(str(d.get("inner_w_mm") or "0"))
            height = Decimal(str(d.get("inner_h_mm") or "0"))
            nominal = Decimal(str(d.get("nominal_volume_l") or "0"))
            if length > 0 and width > 0 and height > 0:
                usable = length * width * height / div * a
            else:
                usable = nominal * a
            d["_effective_volume_l"] = str(usable.quantize(_Q2, rounding=ROUND_HALF_UP))
        except Exception:
            d["_effective_volume_l"] = ""
        out.append(d)
    return out


# ---------------------------------------------------------------------------
# 3. 适配矩阵维度桥接 + 几何推导 fallback（G 项）
# ---------------------------------------------------------------------------
def _to_int(v):
    try:
        return int(Decimal(str(v).strip()))
    except Exception:
        return None


def _allowed_boxes(allowed_by_zone: dict) -> set:
    out = set()
    for boxes in (allowed_by_zone or {}).values():
        out.update(boxes)
    return out


def project_cap_rows(
    cap5: list,
    line_rows: list,
    geo_idx: dict,
    alpha,
    suppliers: list,
    pv_idx: dict = None,
    allowed_by_zone: dict = None,
) -> CapProjection:
    """把「供应商×箱型×SAP」5 列参考矩阵投影为领域层期望的 ``cap_rows``。

    领域层 ``capacities_for`` 要求每行含 ``project_id / box_id / max_qty``，
    产出 ``{box_id: max_qty}``；``boxrec.select_boxes`` 的 ``capacities`` 形态零改动。

    * 命中矩阵（5 列按 ``(supplier, box, sap)``；4 列旧矩阵按 ``(project, box)``）
      → 取人工 ``max_qty``，标「矩阵参考」；
    * 未命中（或整表为空）→ ``floor(usable_volume_l / 单件体积)``，
      标「体积推算」；**不阻断、不判红级、不静默代填而不标来源**；
    * ``usable=None`` 或 ``v_unit<=0`` → 不生成行并记「有效容积/单件体积不可用」
      提示，不静默当作 0。
    """
    SCH.validate_alpha(alpha)  # 仅前置校验；usable 已由 geo_idx 按 α 算好
    pv_idx = pv_idx or {}

    by_sap, by_proj = {}, {}
    for r in cap5 or []:
        qty = _to_int(r.get("max_qty"))
        if qty is None or qty <= 0:
            continue
        unit = str(r.get("unit") or "").strip()
        box = str(r.get("box_id") or "").strip()
        if "sap_code" in r:
            key = (
                str(r.get("supplier_id") or "").strip(),
                box,
                str(r.get("sap_code") or "").strip(),
            )
            by_sap[key] = (qty, unit)
        elif "project_id" in r:
            key = (str(r.get("project_id") or "").strip(), box)
            by_proj[key] = (qty, unit)

    # 订单品规行：project_id × sap_code（去重、保序）
    line_pairs = []
    for line in line_rows or []:
        pid = str(line.get("project_id") or "").strip()
        sap = str(line.get("sap_code") or "").strip()
        if pid and sap and (pid, sap) not in line_pairs:
            line_pairs.append((pid, sap))

    # 每个供应商「自己提供」的箱型（几何规格表里有行）
    boxes_by_supplier = {}
    for sid, box in (geo_idx or {}).keys():
        boxes_by_supplier.setdefault(sid, []).append(box)
    for sid in boxes_by_supplier:
        boxes_by_supplier[sid] = sorted(set(boxes_by_supplier[sid]))
    sup_set = set(str(s).strip() for s in (suppliers or [])) or set(boxes_by_supplier)
    allowed = _allowed_boxes(allowed_by_zone) if allowed_by_zone is not None else None

    cap_rows, source_map, notes = [], {}, []
    hit_count = miss_count = 0
    for pid, sap in line_pairs:
        pv = pv_idx.get(sap) or {}
        v_unit = pv.get("v")
        unit_default = str(pv.get("unit") or "").strip()
        for sid in sorted(sup_set):
            for box in boxes_by_supplier.get(sid, []):
                if allowed is not None and box not in allowed:
                    continue
                geo = (geo_idx or {}).get((sid, box)) or {}
                usable = geo.get("usable_volume_l")
                hit = by_sap.get((sid, box, sap)) or by_proj.get((pid, box))
                if hit is not None:
                    max_qty, unit = hit[0], hit[1]
                    source = SCH.SOURCE_MATRIX
                else:
                    if usable is None or v_unit is None or Decimal(str(v_unit)) <= 0:
                        notes.append(
                            f"方案编号 {pid} / 供应商 {sid} / 箱型 {box} / 药品 {sap}："
                            "有效容积或单件体积不可用，未生成容量行（不当 0）"
                        )
                        continue
                    max_qty = int(
                        (Decimal(str(usable)) / Decimal(str(v_unit))).to_integral_value(
                            rounding=ROUND_FLOOR
                        )
                    )
                    if max_qty <= 0:
                        notes.append(
                            f"方案编号 {pid} / 供应商 {sid} / 箱型 {box} / 药品 {sap}："
                            "几何推导可装数量为 0，未生成容量行"
                        )
                        continue
                    unit = unit_default
                    source = SCH.SOURCE_GEOMETRY
                if source == SCH.SOURCE_MATRIX:
                    hit_count += 1
                else:
                    miss_count += 1
                cap_rows.append(
                    {"project_id": pid, "box_id": box, "max_qty": max_qty, "unit": unit}
                )
                key = (pid, box)
                # 同一 (project, box) 被多供应商投影时，「矩阵参考」优先展示
                if key not in source_map or source == SCH.SOURCE_MATRIX:
                    source_map[key] = source
    return CapProjection(
        cap_rows=cap_rows,
        source_map=source_map,
        hit_count=hit_count,
        miss_count=miss_count,
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# 4. α 写入冻结快照的可读字段（freeze_snapshot_v2 一行不改）
# ---------------------------------------------------------------------------
def append_alpha_to_batch(batch: dict, alpha) -> dict:
    """追加 ``batch.alpha`` 可读字段；不改 ``snapshot_sha256`` 字段本体。

    α 已随 ``geo_rows`` 进入 ``inputs_sha256['box_geo']``（故快照哈希随 α 变化
    属预期），此处只补一个便于阅读/回溯的字段，不重算哈希。
    """
    out = dict(batch or {})
    out["alpha"] = SCH.validate_alpha(alpha)
    return out


# ---------------------------------------------------------------------------
# 5. 单订单增量重算（J 项：只动该订单金额与预约单对应行）
# ---------------------------------------------------------------------------
def _others_snapshot(result: dict, oid: str) -> dict:
    """采集「其他订单 + 全局标记 + 目标订单的推荐/选择标记」用于不变性校验。"""
    target = next((c for c in result.get("comparisons", []) if c.get("order_id") == oid), None)
    return {
        "comparisons": [c for c in result.get("comparisons", []) if c.get("order_id") != oid],
        "units": result.get("units", []),
        "batch": result.get("batch", {}),
        "dispatch_others": [d for d in result.get("dispatch", []) if d.get("order_id") != oid],
        "excluded": result.get("excluded", []),
        "rejects": result.get("rejects", []),
        "issues": result.get("issues", []),
        "crosscheck": result.get("crosscheck", []),
        "scope": result.get("scope", ""),
        "mode": result.get("mode", ""),
        "suppliers": result.get("suppliers", []),
        "target_flags": {
            "recommended_supplier": (target or {}).get("recommended_supplier"),
            "selected_supplier": (target or {}).get("selected_supplier"),
            "selection_source": (target or {}).get("selection_source"),
            "is_recommended": [
                p.get("is_recommended") for p in (target or {}).get("proposals", [])
            ],
            "is_selected": [p.get("is_selected") for p in (target or {}).get("proposals", [])],
        },
    }


class RecalcRejected(ValueError):
    """段级重算被拒绝：``code`` 供接口层判 HTTP 状态与前端判态。

    ``message`` 是**可直接展示给用户的中文**（不含内部代码）；
    ``detail`` 只放定位信息（订单号 / 发运单元 / 箱型 / 温区 / 成因），
    供排查与前端标红定位，不进页面正文。
    """

    def __init__(self, code: str, message: str, detail: dict = None):
        super().__init__(str(message))
        self.code = str(code or "RECALC_REJECTED")
        self.message = str(message or "重算未通过")
        self.detail = dict(detail or {})


@dataclass(frozen=True)
class SegmentSpec:
    """人工段约束（入参）：一个发运单元一个箱型 + 一个箱数。"""

    unit_id: str = ""
    box_id: str = ""
    n_boxes: int = 0


@dataclass(frozen=True)
class SegmentResult:
    """段级计算结果（出参）。

    ``box_id`` / ``n_boxes`` 是**单箱型语义**；若领域层选箱给出组合箱型
    （``allow_combo`` 下的多箱型拼装），``box_id`` 为逗号连接、``n_boxes``
    为总箱数，另在 ``boxes`` 里保留 ``[{box_id, n}]`` 原始拼装明细。
    """

    unit_id: str
    zone_id: str
    zone_label: str
    box_id: str
    n_boxes: int
    band_id: str
    rate_id: str
    unit_price: str
    amount: str
    origin_city: str
    dest_city: str
    row_start: int = 0
    row_span: int = 0
    boxes: tuple = ()


@dataclass(frozen=True)
class ProposalAmount:
    """该票某供应商在**本轮人工约束**下的整票金额与可比性。"""

    supplier_id: str
    complete: bool
    total_amount: str
    under_constraint: bool
    is_recommended: bool
    is_selected: bool
    reason_cn: str


@dataclass(frozen=True)
class OrderRecalc:
    """单票段级重算的完整结果（v6 新语义，``OrderPatch`` 保持不动）。"""

    order_id: str
    supplier_id: str
    segments: tuple
    total_amount: str
    proposals: tuple
    best: str
    worst: str
    constraint_incomplete: tuple
    dispatch_rows: list
    manually_adjusted: bool
    saved_at: str
    other_orders_unchanged: bool
    # ★ v7 追加（有默认值，v6 的构造与解包调用零影响）
    manual_quote: dict = None
    released: bool = False


def _find_comparison(result: dict, oid: str):
    """按订单号取比价块（找不到返回 None）。"""
    return next((x for x in (result.get("comparisons") or []) if x.get("order_id") == oid), None)


def _find_proposal(comparison: dict, sid: str):
    """按供应商编码取该票方案（找不到返回 None）。"""
    return next(
        (x for x in (comparison or {}).get("proposals") or [] if x.get("supplier_id") == sid), None
    )


def _zone_label(zone_id) -> str:
    """内部温区代码 → 中文温区（``Z_15_25`` → ``15~25℃``）。"""
    z = str(zone_id or "").strip()
    return SCH.ZONE_CN.get(z, z)


def _norm_n_boxes(value):
    """箱数归一为 int；非整数 / 空 / 负数返回 None（由调用方判 N_BOXES_INVALID）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        text = str(value).strip()
        if not text:
            return None
        return int(text)
    except Exception:
        return None


def _resolve_segment_specs(lines: list, segments: list, oid: str):
    """B1：把人工段约束归一为 ``{unit_id: (box_id, n_boxes)}`` 并保留顺序。

    ``unit_id`` 是发运单元的唯一身份（单温区 = ``order_id``，多温区 =
    ``order_id#zone_id``，见 ``volume_sim.build_ship_units_v2`` L360/L375）；
    只给 ``zone_id`` 时用「该票 lines 的 zone_id → unit_id」**映射反查**，
    命中 0 个抛 ``UNIT_NOT_FOUND``、命中 >1 个抛 ``MULTI_UNIT_IN_ZONE``。
    这里**只用映射反查**，绝不用顺序下标或字符串排序配对。
    """
    by_unit, by_zone = {}, {}
    for ln in lines or []:
        uid = str(ln.get("unit_id") or "").strip()
        zid = str(ln.get("zone_id") or "").strip()
        if uid:
            by_unit[uid] = ln
        if zid:
            by_zone.setdefault(zid, []).append(uid)

    out, order = {}, []
    for spec in segments or []:
        if isinstance(spec, SegmentSpec):
            uid_raw, box_raw, n_raw = spec.unit_id, spec.box_id, spec.n_boxes
            zid_raw = ""
        elif isinstance(spec, dict):
            uid_raw = spec.get("unit_id")
            box_raw = spec.get("box_id")
            n_raw = spec.get("n_boxes")
            zid_raw = spec.get("zone_id")
        else:
            raise RecalcRejected("UNIT_NOT_FOUND", "未找到该温区段，请重新模拟", {"order_id": oid})

        uid = str(uid_raw or "").strip()
        zid = str(zid_raw or "").strip()
        if not uid and zid:
            hits = by_zone.get(zid) or []
            if not hits:
                raise RecalcRejected(
                    "UNIT_NOT_FOUND",
                    "未找到该温区段，请重新模拟",
                    {"order_id": oid, "zone_id": zid, "zone_label": _zone_label(zid)},
                )
            if len(hits) > 1:
                raise RecalcRejected(
                    "MULTI_UNIT_IN_ZONE",
                    "该温区存在多个发运段，请按段分别调整",
                    {"order_id": oid, "zone_id": zid, "zone_label": _zone_label(zid)},
                )
            uid = hits[0]
        if not uid or uid not in by_unit:
            raise RecalcRejected(
                "UNIT_NOT_FOUND",
                "未找到该温区段，请重新模拟",
                {"order_id": oid, "unit_id": uid, "zone_label": _zone_label(zid)},
            )

        n = _norm_n_boxes(n_raw)
        if n is None or n <= 0:
            # B2 第②项：箱数必须是正整数（不校验体积、不校验 max_qty）
            raise RecalcRejected(
                "N_BOXES_INVALID",
                "箱数必须是正整数",
                {"order_id": oid, "unit_id": uid, "box_id": str(box_raw or ""), "n_boxes": n_raw},
            )
        box = str(box_raw or "").strip()
        out[uid] = (box, n)
        if uid not in order:
            order.append(uid)
    return out, order


def reprice_order_segments(
    result: dict,
    oid: str,
    segments: list,
    rate_index: dict,
    volume_map: dict,
    cfg,
    supplier_id: str = None,
    allowed_by_zone: dict = None,
) -> OrderRecalc:
    """按「箱型段」重算一票：逐段校验 → 逐段查价 → 段金额求和 → 全方案重算。

    只修改 ``result`` 中该票的 ``lines`` / ``total_amount`` / 约束标记与该票的
    dispatch 行；其余订单、``recommended_supplier``、``is_recommended`` 一律不动
    （v5 硬口径延续）。校验失败抛 ``RecalcRejected``，**不产生任何写入**
    （先把整个 ``OrderRecalc`` 算完，成功后一次性写回，见 docs/19 §8-9）。

    六条行为条款：
      B1 段定位用 ``unit_id``（或 ``zone_id`` 反查），命中数异常即拒绝；
      B2 校验只有两项：①该供应商该温区该箱型有报价（``volume_map`` + ``rate_index``
         双查）②箱数为正整数；**不校验体积 / 不校验 max_qty**，允许人工超配；
      B3 任一校验不过即拒绝且零写入；
      B4 落档一律 ``volume_map[(sid, group, box)]``（按标称容积），不用 α/有效容积；
      B5 未被 ``segments`` 覆盖的段沿用原值，只参与求和；
      B6 每段 ``(price × n).quantize(0.01, ROUND_HALF_UP)`` 后再累加。

    ``allowed_by_zone`` 仅为签名对齐保留：按 Q2 已拍板口径，箱型白名单**不参与**
    校验（用户可人工超配、可选白名单外的箱型，此时按无报价拒绝）。
    """
    del allowed_by_zone  # Q2：不做第三项校验，保留形参仅为接口稳定
    oid = str(oid or "").strip()
    c = _find_comparison(result, oid)
    if c is None:
        raise RecalcRejected("ORDER_NOT_FOUND", "未找到该订单，请重新模拟", {"order_id": oid})
    sid = str(supplier_id or c.get("selected_supplier") or "").strip()
    p_sel = _find_proposal(c, sid)
    if p_sel is None:
        raise RecalcRejected(
            "PROPOSAL_NOT_FOUND", "该供应商在本票没有方案", {"order_id": oid, "supplier_id": sid}
        )

    seg_map, _seg_order = _resolve_segment_specs(p_sel.get("lines") or [], segments, oid)
    before = _others_snapshot(result, oid)

    def compute(proposal, sid):
        """按本轮约束逐段重算一个方案，**不写任何字段**。

        返回 ``(details, total, ok, spec_fail)``：
        ``details`` 与 ``proposal["lines"]`` 等长，``value`` 为 None 表示该段不写；
        ``spec_fail`` 只在**被约束覆盖的段**查不到报价时非空。
        """
        details, total, spec_fail = [], Decimal("0"), None
        ok = True
        for ln in proposal.get("lines") or []:
            uid = str(ln.get("unit_id") or "").strip()
            spec = seg_map.get(uid)
            if spec is None:
                # B5：未被约束覆盖的段沿用原值，只参与求和
                amt = ln.get("amount")
                if amt in (None, ""):
                    ok = False
                else:
                    total += Decimal(str(amt))
                details.append({"line": ln, "value": None, "kept": True})
                continue
            box, n = spec
            group = ln.get("group_id")
            # B4：落档查价按标称容积映射，不用有效容积 / α
            band = volume_map.get((sid, group, box))
            if not band:
                ok = False
                spec_fail = spec_fail or {
                    "order_id": oid,
                    "unit_id": uid,
                    "box_id": box,
                    "zone_label": _zone_label(ln.get("zone_id")),
                    "price_zone_group_id": group,
                    "cause": "NO_BAND_MAPPING",
                    "origin_city": ln.get("origin_city") or "",
                    "dest_city": ln.get("dest_city") or "",
                    "band_id": "",
                }
                details.append({"line": ln, "value": None, "kept": False})
                continue
            key = (sid, group, band, ln.get("origin_city"), ln.get("dest_city"))
            rate = rate_index.get(key)
            if rate is None:
                ok = False
                spec_fail = spec_fail or {
                    "order_id": oid,
                    "unit_id": uid,
                    "box_id": box,
                    "zone_label": _zone_label(ln.get("zone_id")),
                    "price_zone_group_id": group,
                    "cause": "NO_RAIL_PRICE",
                    "origin_city": ln.get("origin_city") or "",
                    "dest_city": ln.get("dest_city") or "",
                    "band_id": band,
                }
                details.append({"line": ln, "value": None, "kept": False})
                continue
            amount = (Decimal(str(rate["price"])) * n).quantize(_Q2, rounding=ROUND_HALF_UP)
            total += amount
            details.append(
                {
                    "line": ln,
                    "kept": False,
                    "value": {
                        "box_id": box,
                        "n": n,
                        "band_id": band,
                        "rate_id": rate["rate_id"],
                        "unit_price": str(rate["price"]),
                        "amount": str(amount),
                        "rate_source": rate.get("rate_source", ""),
                    },
                }
            )
        total_q = total.quantize(_Q2, rounding=ROUND_HALF_UP) if ok else None
        return details, total_q, ok, spec_fail

    # ---- 第 1 步：先算（此时 result 一个字段都没动） ----
    det_sel, total_sel, ok_sel, fail_sel = compute(p_sel, sid)
    if fail_sel:
        # B3：失败即拒绝，零写入；对外统一一句用户能懂的话，成因进 data.cause
        raise RecalcRejected(
            "NO_RATE_FOR_BOX", f"该箱型在 {fail_sel['zone_label']} 无报价", dict(fail_sel)
        )

    det_by_sid, prop_amounts = {}, []
    for p in c.get("proposals") or []:
        p_sid = str(p.get("supplier_id") or "")
        if p_sid == sid:
            det, total, ok, fail = det_sel, total_sel, ok_sel, None
        else:
            det, total, ok, fail = compute(p, p_sid)
        det_by_sid[p_sid] = det
        # §8-5：complete 判定属领域层，v6 任何路径不得改写；
        # 人工约束能否计价只用 under_constraint 表达
        under = bool(ok and p.get("complete"))
        reason_cn = ""
        if not under:
            if fail:
                reason_cn = f"该供应商在 {fail['zone_label']} 无该箱型报价"
            elif not p.get("complete"):
                reason_cn = (
                    "；".join(
                        SCH.scrub_internal_codes(x) for x in (p.get("incomplete_reasons") or [])
                    )
                    or "该供应商本票方案不完整"
                )
            else:
                reason_cn = "该供应商本票存在无法计价的温区段"
        prop_amounts.append(
            ProposalAmount(
                supplier_id=p_sid,
                complete=bool(p.get("complete")),
                total_amount=str(total) if total is not None else None,
                under_constraint=under,
                is_recommended=bool(p.get("is_recommended")),
                is_selected=bool(p.get("is_selected")),
                reason_cn=reason_cn,
            )
        )

    # ---- 第 2 步：一次性写回 ----
    for p in c.get("proposals") or []:
        for item in det_by_sid.get(str(p.get("supplier_id") or "")) or []:
            v = item["value"]
            if not v:
                continue
            ln = item["line"]
            ln["boxes"] = [{"box_id": v["box_id"], "n": v["n"]}]
            ln["n_boxes"] = v["n"]
            ln["band_id"] = v["band_id"]
            ln["rate_id"] = v["rate_id"]
            ln["amount"] = v["amount"]
            ln["amount_status"] = "OK"
            ln["reason"] = ""
            ln["parts"] = [
                {
                    "box_id": v["box_id"],
                    "n": v["n"],
                    "band_id": v["band_id"],
                    "rate_id": v["rate_id"],
                    "unit_price": v["unit_price"],
                    "amount": v["amount"],
                    "rate_source": v["rate_source"],
                }
            ]
    for pa in prop_amounts:
        p = _find_proposal(c, pa.supplier_id)
        if p is None:
            continue
        p["under_constraint"] = pa.under_constraint
        p["constraint_reason_cn"] = pa.reason_cn
        # 不可按本轮约束计价的方案不得保留一个「根本做不到」的旧金额
        p["total_amount"] = pa.total_amount if pa.under_constraint else None
        if pa.supplier_id == sid:
            p["manually_adjusted"] = True

    # 只重建该订单的预约单行，其他订单 dispatch 行按原相对顺序字节不变
    new_rows = B.build_dispatch(c, cfg)
    rebuilt, inserted = [], False
    for d in result.get("dispatch", []):
        if d.get("order_id") == oid:
            if not inserted:
                rebuilt.extend(new_rows)
                inserted = True
        else:
            rebuilt.append(d)
    if not inserted:
        rebuilt.extend(new_rows)
    result["dispatch"] = rebuilt

    after = _others_snapshot(result, oid)
    unchanged = V.canonical_json(before) == V.canonical_json(after)

    # ---- 段级结果（出参，供 14 列块与接口响应使用） ----
    seg_results = []
    for item in det_sel:
        ln = item["line"]
        zid = str(ln.get("zone_id") or "")
        v = item["value"]
        if v:
            seg_results.append(
                SegmentResult(
                    unit_id=str(ln.get("unit_id") or ""),
                    zone_id=zid,
                    zone_label=_zone_label(zid),
                    box_id=v["box_id"],
                    n_boxes=v["n"],
                    band_id=v["band_id"],
                    rate_id=v["rate_id"],
                    unit_price=v["unit_price"],
                    amount=v["amount"],
                    origin_city=str(ln.get("origin_city") or ""),
                    dest_city=str(ln.get("dest_city") or ""),
                    boxes=((v["box_id"], v["n"]),),
                )
            )
            continue
        boxes = ln.get("boxes") or []
        box_ids = [str(b.get("box_id") or "") for b in boxes]
        n_tot = int(ln.get("n_boxes") or 0)
        parts = ln.get("parts") or []
        unit_price = ""
        if len(parts) == 1:
            unit_price = str(parts[0].get("unit_price") or "")
        elif n_tot > 0 and ln.get("amount") not in (None, ""):
            unit_price = str(
                (Decimal(str(ln["amount"])) / n_tot).quantize(_Q2, rounding=ROUND_HALF_UP)
            )
        seg_results.append(
            SegmentResult(
                unit_id=str(ln.get("unit_id") or ""),
                zone_id=zid,
                zone_label=_zone_label(zid),
                box_id=",".join([b for b in box_ids if b]),
                n_boxes=n_tot,
                band_id=str(ln.get("band_id") or ""),
                rate_id=str(ln.get("rate_id") or ""),
                unit_price=unit_price,
                amount=str(ln.get("amount") or ""),
                origin_city=str(ln.get("origin_city") or ""),
                dest_city=str(ln.get("dest_city") or ""),
                boxes=tuple((str(b.get("box_id") or ""), int(b.get("n") or 0)) for b in boxes),
            )
        )

    amounts = [
        Decimal(pa.total_amount)
        for pa in prop_amounts
        if pa.under_constraint and pa.total_amount not in (None, "")
    ]
    best = str(min(amounts).quantize(_Q2, rounding=ROUND_HALF_UP)) if amounts else ""
    worst = str(max(amounts).quantize(_Q2, rounding=ROUND_HALF_UP)) if amounts else ""
    sel_pa = next(pa for pa in prop_amounts if pa.supplier_id == sid)

    return OrderRecalc(
        order_id=oid,
        supplier_id=sid,
        segments=tuple(seg_results),
        total_amount=sel_pa.total_amount,
        proposals=tuple(prop_amounts),
        best=best,
        worst=worst,
        constraint_incomplete=tuple(
            pa.supplier_id for pa in prop_amounts if not pa.under_constraint
        ),
        dispatch_rows=new_rows,
        manually_adjusted=True,
        saved_at=_dt.datetime.now().replace(microsecond=0).isoformat(),
        other_orders_unchanged=unchanged,
    )


def _v5_reject_text(exc: "RecalcRejected", box: str, sid: str) -> str:
    """把 v6 的拒绝异常还原成 v5 的两段中文提示（v5 QA 文案零变化）。"""
    d = exc.detail or {}
    cause = str(d.get("cause") or "")
    if cause == "NO_BAND_MAPPING":
        return (
            f"箱型 {box} 在供应商 {sid} / 温区组 {d.get('price_zone_group_id', '')} "
            f"缺体积档映射，无法重算金额"
        )
    if cause == "NO_RAIL_PRICE":
        return (
            f"线路 {d.get('origin_city', '')}→{d.get('dest_city', '')} / "
            f"档位 {d.get('band_id', '')} 缺有效报价，无法按箱型 {box} 重算金额"
        )
    return exc.message


def reprice_single_order(
    result: dict, oid: str, box_id: str, n_boxes: int, rate_index: dict, volume_map: dict, cfg
) -> OrderPatch:
    """v5 兼容包装（语义与 v5 逐字段一致：整票每段都用同一 box_id / n_boxes）。

    原实现把 ``(box_id, n_boxes)`` 打到该票所有温区段上，对多温区票必然算错
    （两段单价被强制相等）；v6 改为把「同一箱型同箱数」**显式展开**成逐段列表，
    交给 :func:`reprice_order_segments` 走同一条逐段查价路径，因此
    **多温区票的金额变成正确值**，而单温区票与 v5 逐字段一致。

    硬口径不破：一票不拆多家（方案内仍单一供应商）；成本最优标记、
    整票推荐供应商、其他订单结果一律不变；不整票重跑 ``R.run_scope``；
    落档查价仍按**标称容积**的 ``volume_map`` band，不用有效容积、不用 α。
    """
    n = int(n_boxes)
    if n <= 0:
        raise ValueError("箱数必须为正整数")
    box = str(box_id or "").strip()
    if not box:
        raise ValueError("请选择要调整到的箱型")
    oid = str(oid or "").strip()
    c = _find_comparison(result, oid)
    if c is None:
        raise ValueError(f"未找到订单：{oid}")
    sid = c.get("selected_supplier")
    p = _find_proposal(c, sid)
    if p is None:
        raise ValueError(f"订单 {oid} 尚未选定有效方案，无法单独保存")

    segs = [
        {"unit_id": ln.get("unit_id"), "box_id": box, "n_boxes": n} for ln in (p.get("lines") or [])
    ]
    try:
        r = reprice_order_segments(result, oid, segs, rate_index, volume_map, cfg)
    except RecalcRejected as exc:
        raise ValueError(_v5_reject_text(exc, box, sid)) from None
    return OrderPatch(
        order_id=r.order_id,
        amount=r.total_amount,
        dispatch_rows=r.dispatch_rows,
        manually_adjusted=True,
        saved_at=r.saved_at,
        other_orders_unchanged=r.other_orders_unchanged,
    )


# ---------------------------------------------------------------------------
# 6. 异常中文化 + 「需要更改的内容」+ 展开 35 列明细（K 项）
# ---------------------------------------------------------------------------
def _supplier_label(sid: str, names: dict) -> str:
    """供应商名称（编码保留于括号），页面不出现裸 supplier_id 字段名。"""
    s = str(sid or "").strip()
    if not s:
        return ""
    cn = str((names or {}).get(s) or "").strip()
    return f"{cn}（{s}）" if cn and cn != s else s


def _box_label(box: str) -> str:
    b = str(box or "").strip()
    return f"箱型 {b}" if b else ""


def _need_change(code: str, raw: str, oid: str) -> dict:
    """「需要更改的内容」＝字段 + 当前值 + 建议动作。"""
    c = str(code or "").upper()
    raw = SCH.scrub_internal_codes(raw)
    if any(k in c for k in ("ZONE", "MULTI_ZONE")):
        return {
            "field": "运输温区",
            "current_value": raw or "（空）",
            "suggested_action": "需拆成两张订单，或统一改为同一温区后重新模拟",
        }
    if any(k in c for k in ("CITY", "PROVINCE")):
        return {
            "field": "医院所在城市",
            "current_value": raw or "（空）",
            "suggested_action": "请填写标准地级市名称（勿填省级、勿留空）后重新模拟",
        }
    if "SAP_UNMATCHED" in c:
        return {
            "field": "药物SAP编码",
            "current_value": raw or "（空）",
            "suggested_action": "请在「产品体积主数据」补该 SAP 的尺寸与单件体积后重新模拟",
        }
    if "MAPPING_MISSING" in c:
        return {
            "field": "箱型规格 / 体积档映射",
            "current_value": raw or "（缺映射）",
            "suggested_action": "补充该箱型的体积档映射后重新模拟",
        }
    if "NO_ROUTE_PRICE" in c:
        return {
            "field": "供应商报价",
            "current_value": raw or "（缺报价）",
            "suggested_action": "补充该线路报价，或改选其他供应商",
        }
    if any(
        k in c
        for k in ("VOLUME", "ALPHA_UNCONFIRMED", "BOX_INNER", "FACTOR_OUT", "EFFECTIVE_VOLUME")
    ):
        return {
            "field": "箱型规格 / 箱型容积折减系数 α",
            "current_value": raw or "（体积结论未验证）",
            "suggested_action": "核对箱内尺寸与参数页 α，或改用有效容积更大的箱型",
        }
    if "QTY" in c:
        return {
            "field": "数量（不拆盒发货，单只产品请注意数量）",
            "current_value": raw or "（空）",
            "suggested_action": "请填写正整数数量后重新模拟",
        }
    if any(k in c for k in ("CAPACITY_KEY", "INCOMPLETE", "AMOUNT_STATUS")):
        return {
            "field": "方案编号 / 方案完整性",
            "current_value": raw or "（方案不完整）",
            "suggested_action": "核对订单方案编号，并补齐缺失的报价或箱型映射后重新模拟",
        }
    return {
        "field": "订单原始数据",
        "current_value": raw or "（空）",
        "suggested_action": "请按异常说明核对并补充对应字段后重新模拟",
    }


def build_anomaly_rows(
    result: dict, raw_orders: list, supplier_names: dict = None, capacity_source_map: dict = None
) -> list:
    """生成中文异常行：无内部代码 + 「需要更改的内容」+ 可展开 35 列原始明细。

    领域层 ``excluded / rejects / severity / incomplete_reasons`` **只读保留**；
    红级异常 ``locked=True``，不因前端就地编辑而消除或变为可执行。
    ``capacity_source_map`` 附在每行，供结果页/导出标注「容量来源」。
    """
    names = supplier_names or {}
    src_map = capacity_source_map or {}
    # 订单号 → 35 列中文表头 + 原始文本
    order_map = {}
    for r in raw_orders or []:
        oid = SCH.order_key(r)
        if oid not in order_map:
            order_map[oid] = {c: str(r.get(c, "") or "") for c in SCH.ORDER_COLUMNS}

    rows = []

    def add(
        order_id,
        unit_label,
        level,
        reason_code,
        detail,
        supplier,
        extra_current="",
        need_override=None,
    ):
        level_text = SCH.level_cn(level)
        reason = SCH.scrub_internal_codes(reason_code) or "方案存在异常，需人工核对"
        detail_cn = SCH.scrub_internal_codes(detail)
        need = need_override or _need_change(str(reason_code), extra_current, str(order_id))
        idx = len(rows)
        rows.append(
            {
                "id": f"V{idx}",
                "order_id": SCH.scrub_internal_codes(order_id),
                "unit_label": SCH.scrub_internal_codes(unit_label),
                "level": level_text,
                "locked": level_text == "红级阻断",
                "reason": reason,
                "need_change": {
                    "field": need["field"],
                    "current_value": SCH.scrub_internal_codes(need["current_value"]),
                    "suggested_action": need["suggested_action"],
                },
                "supplier": _supplier_label(supplier, names),
                "detail": detail_cn,
                "capacity_source": "；".join(sorted({str(v) for v in src_map.values()})) or "",
                "raw_order_35": order_map.get(str(order_id), {}),
            }
        )

    for x in result.get("excluded", []):
        oid = str(x.get("order_id") or "")
        code = str(x.get("reason") or "INCOMPLETE")
        add(oid, f"发运单元 {oid}", "FATAL", code, x.get("detail") or "", "", x.get("raw") or "")
    for x in result.get("rejects", []):
        unit = str(x.get("unit_id") or "") or str(x.get("order_id") or "")
        oid = str(x.get("order_id") or unit)
        level = str(x.get("severity") or "WARN").upper()
        add(
            oid,
            f"发运单元 {unit}",
            level,
            x.get("reason_code") or "INCOMPLETE",
            x.get("detail") or "",
            x.get("supplier_id") or "",
            x.get("raw") or _box_label(x.get("box_id") or ""),
        )
    for c in result.get("comparisons", []):
        for p in c.get("proposals", []):
            if p.get("complete"):
                continue
            reasons = p.get("incomplete_reasons") or []
            code = "；".join(str(r) for r in reasons) or "INCOMPLETE"
            add(
                str(c.get("order_id") or ""),
                f"订单 {c.get('order_id') or ''}",
                "FATAL",
                code,
                "该供应商方案不完整，需按下列缺失项补充后重新模拟",
                p.get("supplier_id") or "",
                "",
            )
    return rows


# ---------------------------------------------------------------------------
# 7. v7 人工指定 / 人工填写单价（A 档 / B 档统一入口）
# ---------------------------------------------------------------------------
MANUAL_SOURCE_BOX = "人工指定"
MANUAL_SOURCE_PRICE = "人工填写单价"

# 人工链路的错误码 → 可直接展示的中文（接口层按 MANUAL_HTTP 判状态码）
MANUAL_HTTP = {
    "MANUAL_ZONE_UNKNOWN": 422,
    "MANUAL_SEGMENT_INCOMPLETE": 400,
    "MANUAL_UNIT_PRICE_REQUIRED": 400,
    "MANUAL_UNIT_PRICE_INVALID": 400,
    "MANUAL_BOX_REQUIRED": 400,
    "MANUAL_DUPLICATE_ZONE": 400,
    "CITY_INVALID": 422,
    "NO_RATE_FOR_BOX": 422,
}


def manual_need_text(code: str) -> str:
    """人工链路错误码 → 中文提示（前端不另造文案，一律取这里）。"""
    return {
        "MANUAL_ZONE_UNKNOWN": "无法识别该订单的运输温区，请先在「缺失数据需求」里选择温区",
        "MANUAL_SEGMENT_INCOMPLETE": "请为每个温区都选择箱型与正整数箱数",
        "MANUAL_UNIT_PRICE_REQUIRED": "请填写人工单价（元/箱）后再保存",
        "MANUAL_UNIT_PRICE_INVALID": "人工单价必须是大于 0 的数字",
        "MANUAL_BOX_REQUIRED": "请选择要指定的箱型",
        "MANUAL_DUPLICATE_ZONE": "同一温区只能赋值一次，请合并后重试",
        "CITY_INVALID": "医院所在城市不是有效城市，请补充标准地级市名称",
        "NO_RATE_FOR_BOX": "该箱型在该温区无报价，请改选箱型或填写人工单价",
    }.get(str(code or ""), "人工指定未通过，请核对后重试")


@dataclass(frozen=True)
class ManualSpec:
    """人工指定的**一段**（一个温区一个箱型一个箱数）。

    ``unit_price`` 非空 = 人工填写单价（元/箱，B 档）；为空 = 走真实报价链路
    （A 档，单价由 ``rate_index`` 查得，**不推断、不填 0、不拿别家顶替**）。
    ``unit_id`` / ``group_id`` / ``origin_city`` / ``dest_city`` 由接口层按
    订单原始行 + 温区字典 + 城市字典解析后传入，适配层只做纯计价与写回。
    """

    zone_id: str = ""
    group_id: str = ""
    box_id: str = ""
    n_boxes: int = 0
    unit_id: str = ""
    unit_price: str = ""
    origin_city: str = ""
    dest_city: str = ""
    business_date: str = ""
    origin_source: str = ""


def _manual_spec_get(spec, name, default=""):
    if isinstance(spec, ManualSpec):
        return getattr(spec, name, default)
    if isinstance(spec, dict):
        return spec.get(name, default)
    return default


def _synthetic_line(
    oid: str,
    spec,
    *,
    box_id: str,
    n_boxes: int,
    unit_price: str,
    amount: str,
    band_id: str,
    rate_id: str,
    rate_source: str,
) -> dict:
    """构造一条与领域层 line 同构的**人工**行（只进内存结果，不落盘、不进报价）。

    字段集与 ``volume_sim`` 产出的 line 对齐（``build_dispatch`` / 14 列块 /
    导出三处都要能读），因此这里逐键写全，不留任何缺口。
    """
    zid = str(_manual_spec_get(spec, "zone_id") or "").strip()
    return {
        "order_id": oid,
        "unit_id": str(_manual_spec_get(spec, "unit_id") or "")
        or (oid if not zid else f"{oid}#{zid}"),
        "zone_id": zid,
        "group_id": str(_manual_spec_get(spec, "group_id") or "").strip(),
        "business_date": str(_manual_spec_get(spec, "business_date") or ""),
        "origin_city": str(_manual_spec_get(spec, "origin_city") or ""),
        "dest_city": str(_manual_spec_get(spec, "dest_city") or ""),
        "origin_source": str(_manual_spec_get(spec, "origin_source") or ""),
        "boxes": [{"box_id": box_id, "n": int(n_boxes)}],
        "n_boxes": int(n_boxes),
        "band_id": band_id,
        "rate_id": rate_id,
        "amount": amount,
        "amount_status": "OK",
        "reason": "",
        "parts": [
            {
                "box_id": box_id,
                "n": int(n_boxes),
                "band_id": band_id,
                "rate_id": rate_id,
                "unit_price": unit_price,
                "amount": amount,
                "rate_source": rate_source,
            }
        ],
        "manual": True,
    }


def _rebuild_dispatch(result: dict, comparison: dict, cfg) -> list:
    """只重建该票的预约单行，其它订单的行按原相对顺序逐字节保留。"""
    oid = str((comparison or {}).get("order_id") or "")
    new_rows = B.build_dispatch(comparison, cfg)
    rebuilt, inserted = [], False
    for d in result.get("dispatch") or []:
        if d.get("order_id") == oid:
            if not inserted:
                rebuilt.extend(new_rows)
                inserted = True
        else:
            rebuilt.append(d)
    if not inserted:
        rebuilt.extend(new_rows)
    result["dispatch"] = rebuilt
    return new_rows


def _ensure_comparison(result: dict, oid: str, sid: str, order_ids=None) -> dict:
    """取该票比价块；没有则补一个**最小壳**并按 ``order_ids`` 保序插入。

    红级被整行剔除的票（缺城市 / 缺温区 / 无线路报价）在 ``comparisons`` 里
    **根本不存在**，人工放行必须先补壳；壳里 ``complete`` 恒 False、
    ``proposals`` 为空，绝不伪造任何领域层结论。
    """
    c = _find_comparison(result, oid)
    if c is not None:
        return c
    c = {
        "order_id": oid,
        "selected_supplier": sid,
        "recommended_supplier": "",
        "selection_source": "manual",
        "selected_complete": False,
        "proposals": [],
    }
    comps = result.setdefault("comparisons", [])
    pos = len(comps)
    if order_ids:
        try:
            want = list(order_ids).index(oid)
        except ValueError:
            want = None
        if want is not None:
            for i, x in enumerate(comps):
                try:
                    if list(order_ids).index(str(x.get("order_id") or "")) > want:
                        pos = i
                        break
                except ValueError:
                    continue
    comps.insert(pos, c)
    return c


def _ensure_proposal(comparison: dict, sid: str) -> dict:
    """取该票该供应商方案；没有则补一个未完成的最小方案（``complete`` False）。"""
    p = _find_proposal(comparison, sid)
    if p is not None:
        return p
    p = {
        "supplier_id": sid,
        "complete": False,
        "total_amount": None,
        "under_constraint": True,
        "is_recommended": False,
        "is_selected": True,
        "manually_adjusted": False,
        "incomplete_reasons": [],
        "lines": [],
        "manual_quote": None,
    }
    comparison.setdefault("proposals", []).append(p)
    return p


def _parse_price(raw):
    """人工单价归一为 Decimal；空返回 None，非法返回 ``False``。"""
    text = str(raw if raw is not None else "").strip()
    if not text:
        return None
    try:
        d = Decimal(text)
    except Exception:
        return False
    if d <= 0:
        return False
    return d.quantize(_Q2, rounding=ROUND_HALF_UP)


def reprice_manual_order(
    result: dict,
    oid: str,
    specs: list,
    rate_index: dict,
    volume_map: dict,
    cfg,
    supplier_id: str = None,
    order_ids: list = None,
    missing_fields: list = None,
    order_fields: dict = None,
) -> OrderRecalc:
    """人工指定一票（A 档「指定箱型箱数」/ B 档「补齐数据 + 人工填写单价」）。

    七步算法（docs/22 §5.1，与页面、导出三处同源）：

      ① 取票；``comparisons`` 里没有则补最小壳并按 ``order_ids`` 保序插入；
      ② 供应商编码归一（两者皆空 → ``PROPOSAL_NOT_FOUND``）；
      ③ 逐段解析：箱型必填、箱数正整数、温区必填；有 ``unit_price`` 走
         「人工填写单价」（金额 = 单价 × 箱数），无则走真实报价链路
         （``volume_map`` 落档 → ``rate_index`` 查价，缺一即拒绝）；
      ④ **全段成功才写**：合成 line + ``manual_quote`` + ``under_constraint=True``，
         ``complete`` 按已拍板口径**保持原值不改**；
      ⑤ 其它供应商同 specs 逐家按真实报价试算（不拿人工单价顶替别家）；
      ⑥ 只重建该票的预约单行；
      ⑦ 返回 :class:`OrderRecalc`。

    任何一步失败抛 :class:`RecalcRejected` 且**零写入**（先算后写）。
    ``missing_fields`` 只用于在 ``manual_quote`` 里留痕「补齐了哪些字段」，
    不参与计价（计价只认人填的单价）。``order_fields`` 为本次补齐的订单字段
    （如修正后的城市/温区），同样只留痕，供「已处理票再次修改」时复用；不写回
    订单文件、不影响其他票。
    """
    oid = str(oid or "").strip()
    c = _find_comparison(result, oid)
    sid = str(supplier_id or (c or {}).get("selected_supplier") or "").strip()
    if c is not None and not sid:
        sid = str(c.get("selected_supplier") or "").strip()
    if not sid:
        raise RecalcRejected(
            "PROPOSAL_NOT_FOUND",
            "请先选择供应商后再人工指定",
            {"order_id": oid, "supplier_id": sid},
        )

    specs = [s for s in (specs or []) if s is not None]
    if not specs:
        raise RecalcRejected(
            "MANUAL_SEGMENT_INCOMPLETE",
            manual_need_text("MANUAL_SEGMENT_INCOMPLETE"),
            {"order_id": oid},
        )

    # ---- 第 1 步：逐段计算（此时 result 一个字段都没动） ----
    plan, seen_zones, total = [], set(), Decimal("0")
    use_price = False
    for spec in specs:
        zid = str(_manual_spec_get(spec, "zone_id") or "").strip()
        gid = str(_manual_spec_get(spec, "group_id") or "").strip()
        box = str(_manual_spec_get(spec, "box_id") or "").strip()
        n = _norm_n_boxes(_manual_spec_get(spec, "n_boxes"))
        if not zid or not gid:
            raise RecalcRejected(
                "MANUAL_ZONE_UNKNOWN",
                manual_need_text("MANUAL_ZONE_UNKNOWN"),
                {"order_id": oid, "zone_id": zid},
            )
        if zid in seen_zones:
            raise RecalcRejected(
                "MANUAL_DUPLICATE_ZONE",
                manual_need_text("MANUAL_DUPLICATE_ZONE"),
                {"order_id": oid, "zone_id": zid, "zone_label": _zone_label(zid)},
            )
        seen_zones.add(zid)
        if not box:
            raise RecalcRejected(
                "MANUAL_BOX_REQUIRED",
                manual_need_text("MANUAL_BOX_REQUIRED"),
                {"order_id": oid, "zone_id": zid},
            )
        if n is None or n <= 0:
            raise RecalcRejected(
                "N_BOXES_INVALID",
                "箱数必须是正整数",
                {
                    "order_id": oid,
                    "zone_id": zid,
                    "box_id": box,
                    "n_boxes": _manual_spec_get(spec, "n_boxes"),
                },
            )
        price = _parse_price(_manual_spec_get(spec, "unit_price"))
        if price is False:
            raise RecalcRejected(
                "MANUAL_UNIT_PRICE_INVALID",
                manual_need_text("MANUAL_UNIT_PRICE_INVALID"),
                {"order_id": oid, "zone_id": zid, "box_id": box},
            )
        origin = str(_manual_spec_get(spec, "origin_city") or "")
        dest = str(_manual_spec_get(spec, "dest_city") or "")

        if price is not None:
            # 人工填写单价：金额 = 单价 × 箱数，**严禁回退 rate_index 查价顶替**
            use_price = True
            amount = (price * n).quantize(_Q2, rounding=ROUND_HALF_UP)
            plan.append(
                {
                    "spec": spec,
                    "zone_id": zid,
                    "group_id": gid,
                    "box_id": box,
                    "n_boxes": n,
                    "unit_price": str(price),
                    "amount": str(amount),
                    "band_id": "",
                    "rate_id": "",
                    "rate_source": MANUAL_SOURCE_PRICE,
                    "source": MANUAL_SOURCE_PRICE,
                }
            )
        else:
            band = (volume_map or {}).get((sid, gid, box))
            rate = (rate_index or {}).get((sid, gid, band, origin, dest)) if band else None
            if not band or rate is None:
                cause = "NO_BAND_MAPPING" if not band else "NO_RAIL_PRICE"
                raise RecalcRejected(
                    "NO_RATE_FOR_BOX",
                    f"该箱型在 {_zone_label(zid)} 无报价，请改选箱型或填写人工单价",
                    {
                        "order_id": oid,
                        "zone_id": zid,
                        "box_id": box,
                        "zone_label": _zone_label(zid),
                        "price_zone_group_id": gid,
                        "cause": cause,
                        "origin_city": origin,
                        "dest_city": dest,
                        "band_id": band or "",
                    },
                )
            amount = (Decimal(str(rate["price"])) * n).quantize(_Q2, rounding=ROUND_HALF_UP)
            plan.append(
                {
                    "spec": spec,
                    "zone_id": zid,
                    "group_id": gid,
                    "box_id": box,
                    "n_boxes": n,
                    "unit_price": str(rate["price"]),
                    "amount": str(amount),
                    "band_id": band,
                    "rate_id": rate["rate_id"],
                    "rate_source": rate.get("rate_source", "") or "供应商报价",
                    "source": MANUAL_SOURCE_BOX,
                }
            )
        total += Decimal(plan[-1]["amount"])

    total_q = total.quantize(_Q2, rounding=ROUND_HALF_UP)
    source = MANUAL_SOURCE_PRICE if use_price else MANUAL_SOURCE_BOX

    # ---- 其它供应商同 specs 的真实报价试算（⑤，绝不代入人工单价） ----
    other_ok = {}
    for p in (c or {}).get("proposals") or []:
        p_sid = str(p.get("supplier_id") or "")
        if p_sid == sid:
            continue
        t, ok = Decimal("0"), True
        for item in plan:
            band = (volume_map or {}).get((p_sid, item["group_id"], item["box_id"]))
            rate = (
                (rate_index or {}).get(
                    (
                        p_sid,
                        item["group_id"],
                        band,
                        item["spec"].origin_city if isinstance(item["spec"], ManualSpec) else "",
                        item["spec"].dest_city if isinstance(item["spec"], ManualSpec) else "",
                    )
                )
                if band
                else None
            )
            if not band or rate is None:
                ok = False
                break
            t += (Decimal(str(rate["price"])) * item["n_boxes"]).quantize(
                _Q2, rounding=ROUND_HALF_UP
            )
        other_ok[p_sid] = (ok, None if not ok else str(t.quantize(_Q2, rounding=ROUND_HALF_UP)))

    # ---- 第 2 步：一次性写回 ----
    # 先补结构（最小 comparison 壳 / 最小方案），再取「其他订单」基线快照，
    # 这样 other_orders_unchanged 只反映**金额与 dispatch** 的变化，不被补壳影响。
    comp = _ensure_comparison(result, oid, sid, order_ids)
    comp["selected_supplier"] = sid
    comp["selection_source"] = "manual"
    p_sel = _ensure_proposal(comp, sid)
    for x in comp.get("proposals") or []:
        x["is_selected"] = x.get("supplier_id") == sid
    before = _others_snapshot(result, oid)

    p_sel["lines"] = [
        _synthetic_line(
            oid,
            item["spec"],
            box_id=item["box_id"],
            n_boxes=item["n_boxes"],
            unit_price=item["unit_price"],
            amount=item["amount"],
            band_id=item["band_id"],
            rate_id=item["rate_id"],
            rate_source=item["rate_source"],
        )
        for item in plan
    ]
    p_sel["total_amount"] = str(total_q)
    p_sel["under_constraint"] = True
    p_sel["constraint_reason_cn"] = ""
    p_sel["manually_adjusted"] = True
    # 已拍板：人工放行不改领域层 complete
    p_sel["manual_quote"] = {
        "released": True,
        "source": source,
        "unit_price": plan[0]["unit_price"] if use_price else "",
        "missing_fields": list(missing_fields or []),
        "order_fields": dict(order_fields or {}),
        "priced_at": _dt.datetime.now().replace(microsecond=0).isoformat(),
        "segments": [
            {
                "zone_id": i["zone_id"],
                "zone_label": _zone_label(i["zone_id"]),
                "box_id": i["box_id"],
                "n_boxes": i["n_boxes"],
                "unit_price": i["unit_price"],
                "amount": i["amount"],
                "source": i["source"],
            }
            for i in plan
        ],
        "total_amount": str(total_q),
        "complete_kept": bool(p_sel.get("complete")),
    }
    for p in comp.get("proposals") or []:
        p_sid = str(p.get("supplier_id") or "")
        if p_sid == sid:
            continue
        ok, amt = other_ok.get(p_sid, (False, None))
        p["under_constraint"] = bool(ok)
        p["total_amount"] = amt
        p["constraint_reason_cn"] = "" if ok else "该供应商在本轮人工箱型下无报价"

    # ---- 第 6 步：只重建该票的预约单行 ----
    dispatch_rows = _rebuild_dispatch(result, comp, cfg)
    after = _others_snapshot(result, oid)
    unchanged = V.canonical_json(before) == V.canonical_json(after)

    seg_results = tuple(
        SegmentResult(
            unit_id=str(_manual_spec_get(i["spec"], "unit_id") or "")
            or (oid if not i["zone_id"] else f"{oid}#{i['zone_id']}"),
            zone_id=i["zone_id"],
            zone_label=_zone_label(i["zone_id"]),
            box_id=i["box_id"],
            n_boxes=i["n_boxes"],
            band_id=i["band_id"],
            rate_id=i["rate_id"],
            unit_price=i["unit_price"],
            amount=i["amount"],
            origin_city=str(_manual_spec_get(i["spec"], "origin_city") or ""),
            dest_city=str(_manual_spec_get(i["spec"], "dest_city") or ""),
            boxes=((i["box_id"], i["n_boxes"]),),
        )
        for i in plan
    )

    prices = [
        Decimal(p.get("total_amount"))
        for p in comp.get("proposals") or []
        if p.get("total_amount") not in (None, "")
    ]
    best = str(min(prices).quantize(_Q2, rounding=ROUND_HALF_UP)) if prices else ""
    worst = str(max(prices).quantize(_Q2, rounding=ROUND_HALF_UP)) if prices else ""
    pa = tuple(
        ProposalAmount(
            supplier_id=str(p.get("supplier_id") or ""),
            complete=bool(p.get("complete")),
            total_amount=p.get("total_amount"),
            under_constraint=bool(p.get("under_constraint", True)),
            is_recommended=bool(p.get("is_recommended")),
            is_selected=bool(p.get("is_selected")),
            reason_cn=str(p.get("constraint_reason_cn") or ""),
        )
        for p in comp.get("proposals") or []
    )

    return OrderRecalc(
        order_id=oid,
        supplier_id=sid,
        segments=seg_results,
        total_amount=str(total_q),
        proposals=pa,
        best=best,
        worst=worst,
        constraint_incomplete=tuple(x.supplier_id for x in pa if not x.under_constraint),
        dispatch_rows=dispatch_rows,
        manually_adjusted=True,
        saved_at=_dt.datetime.now().replace(microsecond=0).isoformat(),
        other_orders_unchanged=unchanged,
        manual_quote=dict(p_sel.get("manual_quote") or {}),
        released=True,
    )
