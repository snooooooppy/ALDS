# -*- coding: utf-8 -*-
"""工作台 v7 三成本单一真源（纯函数、零 IO、零网络）。

页面成本汇总卡、``/api/recalc_order`` 增量刷新、导出 5 sheet 三处共用
``summarize_costs()`` 的唯一产出；导出端只调 ``summary_rows()`` 序列化，
**不在导出路径重新遍历方案或重新查价**（docs/18 §6.2 A-20 硬约束）。

金额一律 ``Decimal``，展示与导出统一 ``quantize(0.01, ROUND_HALF_UP)``；
禁止 ``float`` 参与求和（docs/19 §8-1）。

红级口径（与 ``workbench_blocks`` 共用 ``blocked_orders()``）：
``excluded`` 是**发运单元级、与供应商无关**的剔除（城市 / SAP / 温区 / 数量 /
容量键），整票算红级；``rejects`` 的 FATAL 是**按供应商**的体积不可行，
只有该票**一个完整方案都没有**时才判红级（否则别家能做，整票不该被压成红级）。

v7 增量（与 v6 逐字段向后兼容）：

* :func:`summarize_costs` 增第三参 ``universe_result``——**best/worst 取全集
  供应商比价结果**（R8：不随页面勾选变化），``current`` 仍取 ``result``；
  第三参缺省时退化为 ``result``，v6 及历史 QA 的两种调用形态金额不变。
* 人工指定票（``manual_quote.released``）**计入 current 与 covered、不计入
  best/worst**，且 ``covered + no_plan + blocked == total`` 恒等。
* ``CostSummary`` 只加 ``manual_released`` 一个字段，且**不进**
  ``SUMMARY_FIELDS``（导出与页面比对的字段集合一个不动）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

_Q2 = Decimal("0.01")
COST_TOLERANCE = Decimal("0.01")

# 一致性比对的字段集合（A-20：页面与导出必须逐字段相等）
SUMMARY_FIELDS = ("best", "current", "worst", "gap", "covered", "total", "no_plan", "blocked")


@dataclass(frozen=True)
class OrderCost:
    """单票成本明细。"""

    order_id: str
    best: str | None  # 该票完整方案最低整票金额（取全集比价）
    worst: str | None  # 该票完整方案最高整票金额（取全集比价）
    current: str | None  # 该票当前选中方案整票金额
    included: bool  # 是否计入 Best/Current/Worst 求和
    reason_cn: str  # 未计入原因（中文）
    selected_complete: bool
    n_complete: int  # 该票可计价完整方案数
    capped: bool  # 红级阻断 / 无可用方案
    manual: bool = False  # v7：人工指定票（只进 current / covered）


@dataclass(frozen=True)
class CostSummary:
    """全批三成本汇总（唯一真源）。"""

    best: str  # Σ 逐票 min
    current: str  # Σ 逐票当前
    worst: str  # Σ 逐票 max
    gap: str  # current - best（负值不裁剪）
    covered: int  # 计入成本的票数（含人工指定）
    total: int  # 订单总数
    no_plan: int  # 无可用方案票数
    blocked: int  # 红级阻断票数
    incomplete_selected: int  # 选中不完整、未计入 Current 的票数
    comparable: bool  # False = 全部票均无完整方案
    orders: tuple  # tuple[OrderCost]
    manual_released: int = 0  # v7：人工指定并已计费的票数（不进 SUMMARY_FIELDS）


def _q(value) -> Decimal:
    return Decimal(str(value)).quantize(_Q2, rounding=ROUND_HALF_UP)


def blocked_orders(result: dict) -> tuple:
    """红级口径的两个集合：``(excluded_ids, fatal_reject_ids)``。

    ``excluded_ids``：发运单元级剔除（与供应商无关）→ 整票红级；
    ``fatal_reject_ids``：按供应商的 FATAL 体积不可行 → 仅当整票无完整方案时红级。
    """
    excluded_ids, fatal_ids = set(), set()
    for x in result.get("excluded") or []:
        oid = str(x.get("order_id") or "").strip()
        if not oid:
            oid = str(x.get("unit_id") or "").split("#")[0]
        if oid:
            excluded_ids.add(oid)
    for x in result.get("rejects") or []:
        if str(x.get("severity") or "").upper() != "FATAL":
            continue
        oid = str(x.get("order_id") or "").strip()
        if not oid:
            oid = str(x.get("unit_id") or "").split("#")[0]
        if oid:
            fatal_ids.add(oid)
    return excluded_ids, fatal_ids


def _priced(proposals) -> list:
    """可计价完整方案：``complete`` 且 ``under_constraint``（缺省视为 True）。"""
    return [
        p
        for p in (proposals or [])
        if p.get("complete")
        and p.get("under_constraint", True)
        and p.get("total_amount") not in (None, "")
    ]


def manual_ok(proposal) -> bool:
    """该方案是否为「人工指定」且**已成立**（人工指定箱型箱数 / 人工填写单价）。

    成立的三条同时满足：``manual_quote.released`` 为真、金额非空、
    来源标记存在（``人工指定`` 或 ``人工填写单价``）。``complete`` **不参与**
    判定——按已拍板口径，人工放行不改领域层的 ``complete``。
    """
    p = proposal or {}
    q = p.get("manual_quote") or {}
    if not q or not q.get("released"):
        return False
    if str(q.get("source") or "").strip() not in ("人工指定", "人工填写单价"):
        return False
    return str(p.get("total_amount") or "").strip() not in ("", "None")


def released_orders(result: dict) -> set:
    """人工指定并已计费的订单号集合（只看该票**当前选中**方案）。"""
    out = set()
    for c in (result or {}).get("comparisons") or []:
        sid = c.get("selected_supplier")
        p = next((x for x in (c.get("proposals") or []) if x.get("supplier_id") == sid), None)
        if manual_ok(p):
            out.add(str(c.get("order_id") or ""))
    return out


def is_blocked(
    oid: str, excluded_ids=None, fatal_ids=None, released=None, has_priced: bool = False
) -> bool:
    """红级判定（**唯一实现**，``workbench_blocks`` 与 ``summarize_costs`` 共用）。

    人工放行票不判红级（架构裁决①：SAP 未匹配票允许人工放行计费）。
    """
    oid = str(oid or "")
    if oid and oid in (released or ()):
        return False
    if oid in (excluded_ids or ()):
        return True
    return oid in (fatal_ids or ()) and not has_priced


def _index(result):
    return {str(c.get("order_id") or ""): c for c in (result or {}).get("comparisons") or []}


def _selected(cmp_row):
    row = cmp_row or {}
    sid = row.get("selected_supplier")
    return next((p for p in (row.get("proposals") or []) if p.get("supplier_id") == sid), None)


def _selected_priced(proposal) -> bool:
    p = proposal or {}
    return bool(
        p.get("complete")
        and p.get("under_constraint", True)
        and p.get("total_amount") not in (None, "")
    )


def summarize_costs(
    result: dict, order_ids: list = None, universe_result: dict = None
) -> CostSummary:
    """三成本唯一计算入口：只读入参，不查价、不改任何 dict。

    ``order_ids``：订单文件的权威订单号列表（含因红级被整行剔除、因而
    **不会出现在 ``comparisons`` 里**的订单）。不给时退化为
    ``len(comparisons)``，与 QA 直接调用的历史形态兼容。

    ``universe_result``：全集供应商比价结果（v7 R8 口径）。**只用于 best/worst**，
    后端在施加页面勾选/人工段之前算好并随结果回传；缺省时退化为 ``result``，
    故 v6 与历史 QA 的 ``summarize_costs(result)`` / ``(result, order_ids)``
    两种调用金额逐字段不变。
    """
    cur = result or {}
    uni = universe_result if universe_result is not None else cur
    cur_by, uni_by = _index(cur), _index(uni)
    # ★ D-01 修复（v7 R8，2026-12-08）：红级资格必须拆成两套集合。
    #
    # 起因：原实现把「当前勾选结果」的红级集合**并进**了 best/worst 的资格集合。
    # 只勾 S2 时 P146/P147/P148 因 S2 体积 FATAL 被判红级 → 整票被跳过 →
    # best/worst 凭空少掉这三票（best 25143.26→14373.26、worst 30018.16→18601.96），
    # 直接违反用户第 8 点「无论用户是否选择多家供应商」。
    #
    # 口径：
    #   * 计数（``blocked``）= 当前勾选下不可行也算红级 —— 页面要能提示
    #     「只选 S2 时装不了这 3 票」，故仍用两集合的并集（v6/v7 现状不变）。
    #   * best/worst 资格 = **只用全集集合**。该票在全集里有价，就必须计入。
    uni_excluded, uni_fatal = blocked_orders(uni)
    cur_excluded, cur_fatal = blocked_orders(cur)
    cnt_excluded, cnt_fatal = uni_excluded | cur_excluded, uni_fatal | cur_fatal
    released = released_orders(cur)

    if order_ids is not None:
        known = [str(x or "") for x in order_ids]
    else:
        known = list(cur_by)
        for oid in uni_by:
            if oid not in cur_by:
                known.append(oid)

    best_sum = cur_sum = worst_sum = Decimal("0")
    covered = no_plan = blocked = incomplete_sel = manual_rel = 0
    orders, seen = [], set()

    for oid in known:
        if not oid or oid in seen:
            continue
        seen.add(oid)
        c_cur, c_uni = cur_by.get(oid), uni_by.get(oid)
        if c_cur is None and c_uni is None:
            # v6 口径保持不变：整行被剔除 / 单行多温区，因而根本没进 comparisons
            blocked += 1
            orders.append(OrderCost(oid, None, None, None, False, "红级阻断", False, 0, True))
            continue
        p_sel = _selected(c_cur)
        sel_ok = _selected_priced(p_sel)
        rel = manual_ok(p_sel)
        uni_priced = _priced((c_uni or {}).get("proposals"))
        cur_has_priced = bool(_priced((c_cur or {}).get("proposals")))
        uni_has_priced = bool(uni_priced)

        # 红级判定分两级（D-01）：全集判红 → 该票对 best/worst 没份额；
        # 仅当前勾选判红 → 仍算红级阻断，但全集有价，必须继续计入 best/worst。
        blk_uni = is_blocked(oid, uni_excluded, uni_fatal, released, uni_has_priced)
        blk_cnt = is_blocked(oid, cnt_excluded, cnt_fatal, released, cur_has_priced)
        if blk_uni:
            blocked += 1
            orders.append(OrderCost(oid, None, None, None, False, "红级阻断", False, 0, True))
            continue

        if blk_cnt:
            blocked += 1
            lo = hi = None
            n_complete = 0
            if uni_priced:
                amounts = [_q(p["total_amount"]) for p in uni_priced]
                lo, hi = min(amounts), max(amounts)
                best_sum += lo
                worst_sum += hi
                n_complete = len(uni_priced)
            orders.append(
                OrderCost(
                    oid,
                    None if lo is None else str(lo),
                    None if hi is None else str(hi),
                    None,
                    False,
                    "当前勾选下不可行（红级阻断）",
                    False,
                    n_complete,
                    True,
                )
            )
            continue

        if rel:
            # 人工指定票（已拍板⑥）：**人工金额**只进 current / covered，
            # 不进 best / worst。但该票在全集里的「最低/最高可选价」仍然属于
            # 报价事实，必须继续计入 best / worst —— 否则一旦把某票改成人工，
            # best 会凭空少掉该票的份额（A-45「人工改箱型后 best/worst 不动」必红）。
            # B 档（缺报价）没有全集金额，自然只进 current。
            manual_rel += 1
            covered += 1
            cur_val = _q(p_sel.get("total_amount"))
            cur_sum += cur_val
            lo = hi = None
            n_complete = 0
            if uni_priced:
                amounts = [_q(p["total_amount"]) for p in uni_priced]
                lo, hi = min(amounts), max(amounts)
                best_sum += lo
                worst_sum += hi
                n_complete = len(uni_priced)
            orders.append(
                OrderCost(
                    oid,
                    None if lo is None else str(lo),
                    None if hi is None else str(hi),
                    str(cur_val),
                    True,
                    "人工指定，金额不计入最优/最差",
                    True,
                    n_complete,
                    False,
                    True,
                )
            )
            continue

        if not uni_priced and not cur_has_priced:
            no_plan += 1
            orders.append(OrderCost(oid, None, None, None, False, "无可用方案", sel_ok, 0, True))
            continue

        if uni_priced:
            amounts = [_q(p["total_amount"]) for p in uni_priced]
            lo, hi = min(amounts), max(amounts)
            best_sum += lo
            worst_sum += hi
            n_complete = len(uni_priced)
        else:
            lo = hi = None
            n_complete = 0
        covered += 1
        cur_val = None
        if sel_ok:
            cur_val = _q(p_sel["total_amount"])
            cur_sum += cur_val
        else:
            incomplete_sel += 1
        orders.append(
            OrderCost(
                oid,
                None if lo is None else str(lo),
                None if hi is None else str(hi),
                None if cur_val is None else str(cur_val),
                True,
                "" if sel_ok else "选中方案不完整，未计入成本",
                sel_ok,
                n_complete,
                False,
            )
        )

    total = len(known)
    comparable = covered > 0
    best = str(best_sum.quantize(_Q2, rounding=ROUND_HALF_UP))
    current = str(cur_sum.quantize(_Q2, rounding=ROUND_HALF_UP))
    worst = str(worst_sum.quantize(_Q2, rounding=ROUND_HALF_UP))
    gap = str((cur_sum - best_sum).quantize(_Q2, rounding=ROUND_HALF_UP))
    return CostSummary(
        best=best,
        current=current,
        worst=worst,
        gap=gap,
        covered=covered,
        total=total,
        no_plan=no_plan,
        blocked=blocked,
        incomplete_selected=incomplete_sel,
        comparable=comparable,
        orders=tuple(orders),
        manual_released=manual_rel,
    )


def summary_field(summary, key):
    """读取 ``CostSummary`` 或同构 dict 的字段（导出端两种形态都能吃）。

    单一定义：``summary_rows`` / 导出合计行 / ``summary_diff`` 都走这里，
    避免「同一份汇总两种访问方式」导致的 ``'dict' object has no attribute``。
    """
    return _get(summary, key)


def best_scope(summary) -> int:
    """计入最优/最差求和的票数（= 有 ``best`` 值的票数）。

    D-01 连带修正的判据：best/worst 改为按全集算之后，只勾部分供应商时
    「当前覆盖票数」可能少于「最优基准票数」，此时 ``gap = current - best``
    不是同一票集上的差额，直接展示会得到一个吓人的负数并误标「人工指定更省」。
    """
    return sum(
        1 for o in (summary_field(summary, "orders") or ()) if _get(o, "best") not in (None, "")
    )


def summary_rows(summary) -> list:
    """成本汇总 sheet 的 7 行（1 表头 + 6 指标），页面汇总条一一对应。

    第 2 列表头为「金额（元）／票数」：第 5/6 行放「覆盖 N/M 票」「X 票」，
    避免文字值落在「金额（元）」列下产生误解（docs/18 裁决②）。

    v7 只改第 5 行**说明列**文案（架构裁决②：改为「计入成本的票数（含人工
    指定）」），7 行结构、表头、第 2 列文案一律不动——A-58 导出硬边界。

    入参同时接受 :class:`CostSummary` 与 ``asdict()`` 后的同构 dict。
    """
    comparable = summary_field(summary, "comparable")
    covered = summary_field(summary, "covered")
    total = summary_field(summary, "total")
    no_plan = summary_field(summary, "no_plan")
    scope = best_scope(summary)
    # D-01 连带修正：差额只在「当前覆盖票数 == 最优基准票数」时才可比。
    # 否则（如只勾 S2，有 3 票只在别家有价）拿 current - best 会得到负值，
    # 被第 5 行原说明误读成「异常」、被页面误标「人工指定更省」。
    # 判据用 `>=` 而非 `==`：人工指定票会进 covered 但不一定有全集价（如 SAP 未匹配），
    # covered 可能大于 best_scope，那不是「覆盖不足」，差额仍有意义。
    scope_ok = covered >= scope
    if not comparable:
        best = current = worst = "无可比方案"
        gap_text, gap_note = "无可比方案", "负值表示当前低于最优（异常）"
    else:
        best = summary_field(summary, "best")
        current = summary_field(summary, "current")
        worst = summary_field(summary, "worst")
        gap = summary_field(summary, "gap")
        if scope_ok:
            gap_text = gap + ("（异常）" if Decimal(gap) < 0 else "")
            gap_note = "负值表示当前低于最优（异常）"
        else:
            gap_text = f"不可比（当前覆盖 {covered} 票，最优基准 {scope} 票）"
            gap_note = "当前方案覆盖票数少于最优基准，差额不可直接比较"
    return [
        ["指标", "金额（元）／票数", "说明"],
        ["最优选择成本", best, "逐票完整方案最低价求和"],
        ["当前方案成本", current, "逐票当前选中方案求和"],
        ["最差选择成本", worst, "逐票完整方案最高价求和"],
        ["当前与最优差额", gap_text, gap_note],
        ["覆盖票数", f"覆盖 {covered}/{total} 票", "计入成本的票数（含人工指定）"],
        ["无可用方案票数", f"{no_plan} 票", "不计入三成本求和"],
    ]


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def summary_diff(a, b, tol: Decimal = COST_TOLERANCE) -> dict:
    """逐字段比对两份 ``cost_summary``，返回 ``{字段: [a值, b值]}``（无差异为空）。"""
    mism = {}
    for k in SUMMARY_FIELDS:
        va, vb = _get(a, k), _get(b, k)
        if k in ("covered", "total", "no_plan", "blocked"):
            if int(va or 0) != int(vb or 0):
                mism[k] = [va, vb]
            continue
        try:
            da = Decimal(str(va if va is not None else "0"))
            db = Decimal(str(vb if vb is not None else "0"))
        except Exception:
            if str(va) != str(vb):
                mism[k] = [va, vb]
            continue
        if abs(da - db) > tol:
            mism[k] = [va, vb]
    return mism


def assert_close(a, b, tol: Decimal = COST_TOLERANCE) -> bool:
    """两份 ``cost_summary`` 是否逐字段相等（容差 0.01 元）。"""
    return not summary_diff(a, b, tol)
