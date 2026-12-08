# -*- coding: utf-8 -*-
"""工作台结果与预约单导出（v5）。

* 结果 4 sheet、预约单 3 sheet 的**名称与数量不变**；
* 预约单「原订单推荐信息」用 35 列两列表头（Backup 为两个独立列）；
* 合并范围 / 文本列号一律由 ``v5_schema`` 按列数自动推导，
  不含写死的列号区间常量；
* 文本列强制文本，防中心编号 / SAP / 电话 / 唯一值等前导零丢失。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

from alds.infra.tables import write_xlsx
from alds.adapters.order_data import ORDER_COLUMNS, order_key
from alds.domain import schema as SCH
from alds.domain import costs as CC

# 预约单扩展列（5 列，数量与文案不变）
EXTRA_COLS = ["推荐供应商", "推荐箱型信息", "发运温区", "方案金额（元）", "方案状态"]


def _derive_text_columns() -> list:
    """1-based 文本列号，由订单列定义自动推导（无写死列号）。"""
    return SCH.derive_text_columns(ORDER_COLUMNS)


def _derive_merge_cols() -> list:
    """1-based 纵向合并列号，随 35+5=40 列自动推导。"""
    return SCH.derive_merge_cols(len(ORDER_COLUMNS), len(EXTRA_COLS))


def _capacity_label(sim: dict) -> str:
    """容量来源中文标注（G 项：结果页与导出均可见）。"""
    m = sim.get("capacity_source_map") or {}
    if not m:
        return ""
    vals = sorted({str(v) for v in m.values()})
    return "、".join(f"容量来源：{v}" for v in vals)


def _anomaly_edits_text(sim: dict, row_id: str) -> str:
    """前端就地编辑的「处理说明」（不改变领域层判定级别）。"""
    edits = sim.get("anomaly_edits") or {}
    e = edits.get(row_id) or {}
    parts = []
    if e.get("status"):
        parts.append(str(e["status"]))
    if e.get("note"):
        parts.append(str(e["note"]))
    if e.get("supplement"):
        parts.append(str(e["supplement"]))
    return "；".join(parts)


def _cost_source(sim: dict, universe: dict = None) -> list:
    """成本最优/最差的逐票候选来源（v7 R8）。

    R8 口径：三成本的最优/最差按**全部可见供应商整票取 min/max**，不随页面勾选
    变化，因此 sheet3/sheet4 的明细必须与 ``summarize_costs(universe)`` 同源：
    优先用 ``/api/export`` 传入的 ``_universe``（全集比价），缺省退化为当前结果
    （v5/v6 形态调用逐格不变）。人工指定票不在全集里 → 天然不进最优/最差。
    """
    if universe and universe.get("comparisons") is not None:
        return [{"order_id": c.get("order_id"),
                 "selected_supplier": c.get("selected_supplier"),
                 "proposals": c.get("proposals") or []}
                for c in universe["comparisons"]]
    return sim["result"]["comparisons"]


def result_workbook(path: Path, sim: dict, universe: dict = None):
    """导出模拟结果：5 sheet（异常内容 / 比价情况 / 成本最优 / 成本最差 / 成本汇总）。

    sheet 1「异常内容」与 sheet 2「比价情况」的生成代码**零改动**（页面删比价表
    不等于导出删比价明细）；sheet 3/4 只在逐票明细后追加 1 行合计，明细来源由
    ``universe`` 决定（缺省 = 当前结果，与 v5/v6 逐格相同）。
    """
    r = sim["result"]
    abnormal, compare, best, worst = [], [], [], []
    cap_label = _capacity_label(sim)
    # 11 列：原 8 列 + 需要更改的内容 / 处理说明 / 容量来源
    common = ["订单号", "供应商", "方案状态/异常类型", "整票金额（元）", "是否推荐",
              "是否人工选择", "推荐箱型信息", "异常说明", "需要更改的内容",
              "处理说明", "容量来源"]

    # 中文异常行（后端 build_anomaly_rows 产出，无内部代码）
    anomaly_rows = sim.get("anomaly_rows") or []
    for a in anomaly_rows:
        nc = a.get("need_change") or {}
        need_text = (f"字段：{nc.get('field', '')}；当前值：{nc.get('current_value', '')}；"
                     f"建议：{nc.get('suggested_action', '')}")
        abnormal.append([
            a.get("order_id", ""), a.get("supplier", ""),
            a.get("level", "警告"), "", "", "", "", a.get("reason", ""),
            need_text, _anomaly_edits_text(sim, a.get("id", "")),
            a.get("capacity_source", "") or cap_label,
        ])

    for c in r["comparisons"]:
        for p in c["proposals"]:
            compare.append([
                c["order_id"], p["supplier_id"], "完整" if p["complete"] else "异常",
                p["total_amount"] or "", "是" if p["is_recommended"] else "",
                "是" if p.get("is_selected") else "",
                "；".join(f"{l['unit_id']}:" + ",".join(
                    f"{b['box_id']}×{b['n']}" for b in l["boxes"]) for l in p["lines"]),
                "；".join(SCH.scrub_internal_codes(x) for x in p["incomplete_reasons"]),
                "", "", cap_label,
            ])
        # v6：本轮人工约束下不可计价的方案不参与「成本最优/最差」明细
        # （v5 形态的 sim 无 under_constraint 键、complete 方案金额恒非空 → 输出逐格不变）
        eligible = [p for p in c["proposals"]
                    if p["complete"] and p.get("under_constraint", True)
                    and p["total_amount"] not in (None, "")]
        if not eligible:
            abnormal.append([
                c["order_id"], "", "无完整方案", "", "", "", "",
                "该订单没有完整方案，需补齐报价或箱型映射后重新模拟",
                "字段：供应商报价 / 箱型规格；当前值：方案不完整；建议：补齐缺失数据后重新模拟",
                "", cap_label,
            ])
    # sheet 3/4 逐票明细：来源是**全集比价**（R8），与三成本 best/worst 同源；
    # 人工指定票不在全集里，故天然不进最优/最差（已拍板⑥）。
    for c in _cost_source(sim, universe):
        eligible = [p for p in c["proposals"]
                    if p["complete"] and p.get("under_constraint", True)
                    and p["total_amount"] not in (None, "")]
        if not eligible:
            continue
        lo = min(Decimal(str(p["total_amount"])) for p in eligible)
        hi = max(Decimal(str(p["total_amount"])) for p in eligible)
        for p in eligible:
            if Decimal(str(p["total_amount"])) == lo:
                best.append([c["order_id"], p["supplier_id"], p["total_amount"], "成本最优"])
            if Decimal(str(p["total_amount"])) == hi and hi != lo:
                worst.append([c["order_id"], p["supplier_id"], p["total_amount"], "成本最高"])
    if not anomaly_rows:
        # 兜底：未携带中文异常行时仍产出中文列，不出现内部代码
        for x in r.get("excluded", []):
            abnormal.append([
                x.get("order_id", ""), "", "红级阻断", "", "", "", "",
                SCH.scrub_internal_codes(x.get("reason", "")),
                "字段：订单原始数据；当前值：" + str(x.get("raw", "")) + "；建议：核对后重新模拟",
                "", cap_label,
            ])
        for x in r.get("rejects", []):
            if x.get("severity") == "FATAL":
                abnormal.append([
                    x.get("unit_id", ""), x.get("supplier_id", ""), "红级阻断", "", "", "",
                    SCH.scrub_internal_codes(x.get("box_id", "")),
                    SCH.scrub_internal_codes(x.get("reason_code", "")),
                    "字段：箱型规格 / 体积；当前值：体积结论未验证；建议：核对箱内尺寸与 α",
                    "", cap_label,
                ])
    # sheet 5：成本汇总——只由 summarize_costs 的真源序列化，导出端不重算
    # 入参可能是 CostSummary（v5 形态）或 asdict 后的同构 dict（v6 /api/export），
    # 两种形态统一走 CC.summary_field 取值，绝不在这里重算金额。
    summary = sim.get("cost_summary") or CC.summarize_costs(
        r, sim.get("order_ids"))
    # 合计行**取 summary.best/worst**，绝不对明细行求和：并列最低时明细会
    # 重复列出同一票，按行求和会把同一票的最低金额算两次（docs/19 §3.8.3）
    comparable = CC.summary_field(summary, "comparable")
    best.append(["合计", "",
                 CC.summary_field(summary, "best") if comparable else "无可比方案",
                 "最优选择成本合计"])
    worst.append(["合计", "",
                  CC.summary_field(summary, "worst") if comparable else "无可比方案",
                  "最差选择成本合计"])

    write_xlsx(path, [
        ("异常内容", [common] + abnormal),
        ("比价情况", [common] + compare),
        ("成本最优", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + best),
        ("成本最差", [["订单号", "供应商编码", "整票金额（元）", "结论"]] + worst),
        ("成本汇总", CC.summary_rows(summary)),
    ], text_columns={"异常内容": [1, 2], "比价情况": [1, 2],
                     "成本最优": [1, 2], "成本最差": [1, 2]})


def appointment_workbook(path: Path, sim: dict, raw_orders: list):
    """导出预约单：3 sheet（原订单推荐信息 / 供应商预约信息 / 箱型数量汇总）。

    35 列两列表头 + 5 扩展列 = 40 列；合并范围与文本列号全部自动推导。
    **本函数零改动**：金额与箱型随 ``/api/export`` 已施加的 ``order_segments``
    变化（v5「界面已改、导出也改」不得回退）。
    """
    r = sim["result"]
    selected = {c["order_id"]: c.get("selected_supplier") for c in r["comparisons"]}
    amounts = {c["order_id"]: next((p["total_amount"] for p in c["proposals"]
                                   if p["supplier_id"] == c.get("selected_supplier")), "")
               for c in r["comparisons"]}
    dispatch_by_order = defaultdict(list)
    for d in r["dispatch"]:
        dispatch_by_order[d["order_id"]].append(d)
    status = {c["order_id"]: ("已选方案" if c.get("selected_complete", True)
                              and dispatch_by_order.get(c["order_id"]) else "方案异常")
              for c in r["comparisons"]}
    rows = []
    for raw in raw_orders:
        oid = order_key(raw)
        ds = dispatch_by_order.get(oid, [])
        box_text = "；".join(f"{d['zone_id']}:{d['box_id']}（{d['n_boxes']}箱）" for d in ds)
        zone_text = "；".join(dict.fromkeys(d["zone_id"] for d in ds))
        rows.append([raw.get(c, "") for c in ORDER_COLUMNS] +
                    [selected.get(oid) or "", box_text, zone_text,
                     amounts.get(oid) or "", status.get(oid, "未生成方案")])
    detail = [["订单号", "供应商编码", "业务日期", "温区", "始发城市", "目的城市", "发运单元",
               "预约箱型", "箱型数量", "体积档", "金额（元）", "起点来源"]]
    for d in r["dispatch"]:
        detail.append([d["order_id"], d["supplier_id"], d["business_date"], d["zone_id"],
                       d["origin_city"], d["dest_city"], d["unit_id"], d["box_id"],
                       d["n_boxes"], d["band_id"], d["amount"], d["origin_source"]])
    summary_counter = Counter()
    for c in r["comparisons"]:
        p = next((p for p in c["proposals"]
                  if p["supplier_id"] == c.get("selected_supplier")), None)
        if not p:
            continue
        for line in p["lines"]:
            for part in line.get("parts", []):
                summary_counter[(p["supplier_id"], part["box_id"])] += int(part["n"])
    summary = [["供应商编码", "箱型编码", "预约箱数"]]
    for (sid, box), n in sorted(summary_counter.items()):
        summary.append([sid, box, n])

    text_cols = _derive_text_columns()
    merge_cols = _derive_merge_cols()
    write_xlsx(path, [
        ("原订单推荐信息", [ORDER_COLUMNS + EXTRA_COLS] + rows),
        ("供应商预约信息", detail),
        ("箱型数量汇总", summary),
    ], text_columns={"原订单推荐信息": text_cols,
                     "供应商预约信息": [1, 2, 8, 10], "箱型数量汇总": [1, 2]},
       merge_cols={"原订单推荐信息": merge_cols})
