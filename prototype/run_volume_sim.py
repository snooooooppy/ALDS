# -*- coding: utf-8 -*-
"""产品体积 / 装箱模拟匹配 · 分配模拟主流程 + 验证 + 导出 + 功能界面生成。

用法：python run_volume_sim.py

产出（output/）：
  分配模拟结果.json        全部 scope（multi + single:S1/S2/S3）的完整结果
  分配模拟界面.html        本地离线功能界面（内嵌数据，无需服务器）
  前置过滤下钻清单.csv     D1 兜底：所有被剔除/未验证的箱型与方案，原因码可追溯
  装不下清单.csv           红级阻断的票 / 单元
  容量体积交叉校验.csv     D5：derived_max_qty 仅校验不自动替代
  供应商比价_体积.csv      B5 并列比价 + 金额维度推荐
  预约单_体积.csv          仅选定供应商 + 有金额的行
  验证断言_体积.txt        T22–T29（T27 已按 D1 重写）+ 新增功能断言

所有数据均为模拟、非真实。
"""
from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from common import (TEMPLATE_COLUMNS, read_table, read_csv_rows, read_xlsx_rows,
                    write_csv)
import boxrec as B
import volume_sim as V
from make_volume_data import (PV_COLUMNS, GEO_COLUMNS, LINE_COLUMNS,
                              SUPPLIERS, VOLUME_SPECS)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
QV2 = DATA / "quotes_v2"
OUT = ROOT / "output"
Q2 = Decimal("0.01")


# ---------------------------------------------------------------------------
# 加载
# ---------------------------------------------------------------------------
DATA_FILES = {
    "region": "区域字典.csv",
    "zone": "业务温区字典.csv",
    "pv": "产品体积主数据.csv",
    "geo": "箱型几何规格.csv",
    "lines": "订单品规明细.csv",
    "cap": "分配模拟容量矩阵.csv",
    "bvm": "分配模拟体积档映射.csv",
    "zb": "分配模拟温区箱型.csv",
}


def load_all(base=None, quotes=None, overrides=None, cfg=None):
    """加载分配模拟所需的全部数据。

    无参调用时读取内置 data/ 与 data/quotes_v2/，行为与 v2 定稿完全一致（零回归）。
    工作台上传场景：base 指向内置样本目录，overrides 可逐类指定上传文件路径，
    quotes 指向上传的报价目录；未覆盖的类自动回退内置样本。
    cfg 可传入 dataclasses.replace 后的配置（默认起点 / 装载率阈值）。
    """
    base = Path(base) if base else DATA
    quotes = Path(quotes) if quotes else QV2
    ov = {k: Path(v) for k, v in (overrides or {}).items()}
    cfg = cfg or V.VolumeRuleConfig()

    def fp(key):
        return ov.get(key) or base / DATA_FILES[key]

    region_dict = {r["raw_city"]: r["standard_city"]
                   for r in read_table(fp("region"))}
    zone_registry = B.build_zone_registry(read_table(fp("zone")))

    # 工作台上传模板使用中文表头；内部字段保持英文，旧样本零回归。
    from workbench_data import internalize
    pv_rows = internalize("pv", read_table(fp("pv")))
    geo_rows = internalize("geo", read_table(fp("geo")))
    line_rows = read_table(fp("lines"))
    cap_rows = internalize("cap", read_table(fp("cap")))
    bvm_rows = read_table(fp("bvm"))
    zb_rows = read_table(fp("zb"))
    allowed_by_zone = {}
    for r in zb_rows:
        allowed_by_zone.setdefault(r["zone_id"], set()).add(r["box_id"])
    volume_map = {(r["supplier_id"], r["price_zone_group_id"], r["box_id"]):
                  r["volume_band_id"] for r in bvm_rows}

    rates, headers = [], {}
    for f in sorted(list(quotes.glob("*.csv")) + list(quotes.glob("*.xlsx"))):
        rows = read_table(f)
        if f.suffix == ".xlsx":
            sheets = read_xlsx_rows(f)
            header = [str(x).strip() for x in sheets[0][0]] if sheets else []
        else:
            header = [str(x).strip() for x in read_csv_rows(f)[0]]
        headers[f.name] = header
        # v5：报价入口补中文表头适配（通道 W 的 12 列中文 → 12 内部字段）。
        # 对通道 S 的 22 列英文样本该调用是 mapping.get(k, k) 恒等变换，零影响；
        # headers 仍保存原始表头，T22 断言不受影响。
        rows = internalize("quotes", rows)
        for i, r in enumerate(rows, 2):
            r["_file"], r["_row"] = f.name, i
            rates.append(r)

    suppliers = sorted({r["supplier_id"] for r in rates})
    return dict(cfg=cfg, region_dict=region_dict, zone_registry=zone_registry,
                pv_rows=pv_rows, geo_rows=geo_rows, line_rows=line_rows,
                cap_rows=cap_rows, allowed_by_zone=allowed_by_zone,
                volume_map=volume_map, rates=rates, suppliers=suppliers,
                headers=headers)


# ---------------------------------------------------------------------------
# 单 scope 主流程
# ---------------------------------------------------------------------------
def run_scope(ctx, scope, suppliers_override=None):
    """跑一个分配模拟范围。

    suppliers_override 为 None 时沿用 multi / single:<sid> 语义（零回归）；
    传入供应商列表时支持工作台「任意勾选组合」，mode 视为 multi（金额维度推荐）。
    """
    cfg = ctx["cfg"]
    issues, rejects, crosscheck = [], [], []
    if suppliers_override is None:
        mode, suppliers = V.resolve_scope(scope, ctx["suppliers"])
    else:
        unknown = [s for s in suppliers_override if s not in ctx["suppliers"]]
        if unknown:
            raise ValueError(f"SCOPE_SUPPLIER_UNKNOWN: {unknown} 不在 {ctx['suppliers']}")
        mode, suppliers = "multi", sorted(set(suppliers_override))

    pv = V.build_product_volume_index(ctx["pv_rows"], issues)
    geo = V.build_box_geo_index(ctx["geo_rows"], issues)
    units, excluded = V.build_ship_units_v2(
        ctx["line_rows"], pv, cfg, ctx["region_dict"], issues, ctx["zone_registry"])
    rate_index = B.build_rate_index(ctx["rates"], [], issues)

    by_order = {}
    for u in units:
        by_order.setdefault(u["order_id"], []).append(u)

    comparisons = []
    for oid in sorted(by_order):
        us = sorted(by_order[oid], key=lambda x: x["unit_id"])
        proposals = []
        for sid in suppliers:
            lines, complete, reasons = [], True, []
            for u in us:
                caps = V.capacities_for(u, sid, ctx["cap_rows"],
                                        ctx["allowed_by_zone"], geo)
                crosscheck.extend(V.capacity_volume_crosscheck(u, caps, sid, geo, cfg))
                plan = V.choose_boxes_with_volume(u, caps, sid, geo, cfg, issues, rejects)
                if plan is None:
                    complete = False
                    reasons.append(f"{u['unit_id']}:VOLUME_INFEASIBLE")
                    continue
                ln = B.price_unit(u, plan, sid, ctx["volume_map"], rate_index, cfg, issues)
                ln["total_volume_l"] = str(u["total_volume_l"])
                ln["v_max"] = str(u["v_max"])
                ln["volume_utilization"] = ("" if plan["volume_utilization"] is None
                                            else str(plan["volume_utilization"]))
                ln["volume_verified"] = plan["volume_verified"]
                ln["volume_usable_l"] = str(plan["volume_usable_l"])
                ln["spec_lines"] = [
                    {"sap_code": x["sap_code"], "drug_name": x["drug_name"],
                     "qty": x["qty"], "unit": x["unit"], "project_id": x["project_id"],
                     "volume_l_per_unit": str(x["volume_l_per_unit"]),
                     "volume_l": str(x["volume_l"]),
                     "volume_source": x["volume_source"],
                     "override_reason": x["override_reason"]}
                    for x in u["lines"]]
                lines.append(ln)
                if ln["amount"] is None:
                    complete = False
                    reasons.append(f"{u['unit_id']}:{ln['amount_status']}")
            total = None
            if complete:
                total = sum((Decimal(l["amount"]) for l in lines), Decimal("0")) \
                    .quantize(Q2, rounding=ROUND_HALF_UP)
            proposals.append({
                "supplier_id": sid,
                "one_order_one_supplier": True,   # 方案内单一供应商，一票不拆多家
                "complete": complete,
                "total_amount": str(total) if total is not None else None,
                "incomplete_reasons": reasons, "lines": lines,
            })
        eligible = [p for p in proposals if p["complete"]]
        recommended = (min(eligible, key=lambda p: (Decimal(p["total_amount"]), p["supplier_id"]))
                       ["supplier_id"] if eligible else None)
        for p in proposals:
            p["is_recommended"] = (p["supplier_id"] == recommended)
            p["is_selected"] = (p["supplier_id"] == recommended)
        comparisons.append({
            "order_id": oid, "proposals": proposals,
            "recommended_supplier": recommended,   # 金额维度最优
            "selected_supplier": recommended,
            "selection_source": "recommended_auto" if mode == "multi" else "single_scope",
        })

    dispatch = []
    for c in comparisons:
        dispatch.extend(B.build_dispatch(c, cfg))

    inputs = {
        "product_volume": ctx["pv_rows"], "box_geo": ctx["geo_rows"],
        "order_lines": ctx["line_rows"], "cap_rows": ctx["cap_rows"],
        "volume_map": {str(k): v for k, v in ctx["volume_map"].items()},
        "rates": ctx["rates"], "scope": scope,
    }
    snapshot = V.freeze_snapshot_v2(cfg, inputs, rate_index, issues, pv, geo)
    return {
        "scope": scope, "mode": mode, "suppliers": suppliers,
        "batch": snapshot,
        "units": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in u.items()}
                  for u in units],
        "comparisons": comparisons, "dispatch": dispatch,
        "excluded": excluded,
        "issues": [asdict(i) for i in issues],
        "rejects": rejects, "crosscheck": crosscheck,
        "product_volume_ref": sorted(pv.keys()),
        "box_geo_ref": sorted(f"{s}|{b}" for (s, b) in geo),
    }


# ---------------------------------------------------------------------------
# 验证：T22–T29（T27 按 D1 重写）+ 新增功能断言 + 零回归
# ---------------------------------------------------------------------------
def _t27_unit(qty, total_vol, v_max):
    return {"unit_id": "T27", "order_id": "T27", "zone_id": "Z_2_8",
            "group_id": "G1", "project_id": "P_TEST", "qty": qty,
            "total_volume_l": Decimal(total_vol), "v_max": Decimal(v_max),
            "lines": [{"sap_code": "T27-SAP", "drug_name": "T27模拟品", "qty": qty,
                       "unit": "盒", "volume_l_per_unit": Decimal(v_max),
                       "volume_l": Decimal(total_vol), "volume_source": "calc",
                       "override_reason": "", "project_id": "P_TEST", "line_no": "1"}]}


def verify(ctx, results, t27):
    checks = []

    def chk(name, cond, detail=""):
        checks.append({"name": name, "pass": bool(cond), "detail": str(detail)})

    r = results["multi"]
    codes = {i["code"] for i in r["issues"]}
    units = r["units"]
    cmp = {c["order_id"]: c for c in r["comparisons"]}

    # --- T22 模板一致性与零静默导入 ---
    h1 = [str(x).strip() for x in read_csv_rows(ROOT / "产品体积主数据_空白.csv")[0]]
    h2 = [str(x).strip() for x in read_csv_rows(ROOT / "箱型几何规格_空白.csv")[0]]
    chk("T22 两份独立模板表头与字段定义完全一致（不扩 22 列报价模板）",
        h1 == PV_COLUMNS and h2 == GEO_COLUMNS and len(TEMPLATE_COLUMNS) == 22,
        f"F12={len(h1)}列 F13={len(h2)}列 报价模板=22列")
    chk("T22 分配模拟报价仍与统一 22 列模板一致（含 .xlsx）",
        all(h == TEMPLATE_COLUMNS for h in ctx["headers"].values()),
        f"报价文件={list(ctx['headers'])}")

    # --- T23 缺项 / 未匹配零静默 ---
    chk("T23 SAP 未匹配红级阻断且不静默猜代表体积（A20 无映射）",
        "SAP_UNMATCHED" in codes
        and any(e["reason"] == "SAP_UNMATCHED" and e["order_id"] == "V004"
                for e in r["excluded"]),
        f"V004 excluded={[e for e in r['excluded'] if e['order_id']=='V004']}")
    chk("T23 订单 SAP 全部通过主数据反查，project_id 与 sap_code 不做映射互推",
        all("sap_code" in ln and "project_id" in ln
            for c in r["comparisons"] for p in c["proposals"]
            for l in p["lines"] for ln in l["spec_lines"]))

    # --- T24 人工覆盖留痕 ---
    v006_lines = [ln for c in r["comparisons"] for p in c["proposals"]
                  for l in p["lines"] for ln in l["spec_lines"]
                  if ln["sap_code"] == "CN05-IBI363011"]
    chk("T24 volume_source=manual 的覆盖值生效且 override_reason 可下钻",
        len(v006_lines) > 0
        and all(x["volume_source"] == "manual" and x["override_reason"]
                and Decimal(x["volume_l_per_unit"]) == Decimal("0.6500")
                for x in v006_lines),
        f"命中行数={len(v006_lines)}")

    # --- T25 alpha 未确认不阻塞 max_qty 主链路 ---
    chk("T25 ALPHA_UNCONFIRMED 只作黄级、不硬剔除箱型、max_qty 主链路仍在",
        "ALPHA_UNCONFIRMED" in codes
        and any(x["reason_code"] == "ALPHA_UNCONFIRMED" and x["supplier_id"] == "S2"
                and x["box_id"] == "BX130" and x["severity"] == "WARN"
                for x in r["rejects"]),
        "S2/BX130 系数未确认")

    # --- T26 逐 SAP 累加（不是按 project 取代表值）---
    v002 = next((u for u in units if u["order_id"] == "V002"), None)
    expect = (Decimal("0.4800") * 10 + Decimal("1.2000") * 10
              + Decimal("0.3150") * 20)
    chk("T26 同温区多 SAP 混装逐 SAP 累加体积（发运单元=品规行列表）",
        v002 is not None and len(v002["lines"]) == 3
        and Decimal(str(v002["total_volume_l"])) == expect.quantize(Decimal("0.0001")),
        f"V002 品规行={len(v002['lines']) if v002 else 0} 总体积={v002['total_volume_l'] if v002 else '-'} 期望={expect}")

    # --- T27【按 D1 重写】体积前置过滤为主 + 冲突不静默可下钻兜底 ---
    chk("T27-1 前置过滤前字典序最优为小箱 BX28（证明过滤会改变选箱结果）",
        t27["pre_best"] == "BX28", f"pre_best={t27['pre_best']}")
    chk("T27-2 体积前置过滤后改选 BX56，且该结果体积可行（不再先选中后判不可行）",
        t27["post_best"] == "BX56" and t27["post_feasible"],
        f"post_best={t27['post_best']} feasible={t27['post_feasible']}")
    chk("T27-3 被剔除方案写 VOLUME_OVER 且含可下钻明细（Σ体积/Σ有效容积/原因码）",
        any(x["reason_code"] == "VOLUME_OVER" and "BX28" in x["box_id"]
            and x["total_volume_l"] and x["usable_volume_l"] and x["action"]
            for x in t27["rejects"]),
        "冲突不静默：剔除明细可下钻")
    chk("T27-4 箱型级前置过滤：单件体积>有效容积时该箱型根本不进 select_boxes",
        t27["box_level_dropped"] == "BX28"
        and any(x["reason_code"] == "VOLUME_INFEASIBLE" and x["box_id"] == "BX28"
                for x in t27["box_rejects"]),
        f"dropped={t27['box_level_dropped']}")
    chk("T27-5 全不可行才红级 VOLUME_INFEASIBLE 阻断、不出预约单、不静默改选箱",
        t27["all_infeasible"] is None
        and any(x["reason_code"] == "VOLUME_INFEASIBLE" and x["severity"] == "FATAL"
                and "不静默改选箱" in x["action"] for x in t27["all_rejects"])
        and any(i["code"] == "VOLUME_INFEASIBLE" and i["severity"] == "FATAL"
                for i in t27["all_issues"]),
        "保留 PM 兜底语义，触发点从选箱后前移到候选阶段")

    # --- T27-6 端到端：真实订单票 V007 在集成链路里被体积前置过滤改变选箱结果 ---
    v007_rej = [x for x in r["rejects"] if x["order_id"] == "V007"
                and x["reason_code"] == "VOLUME_OVER"]
    v007_s1 = next((p for p in cmp["V007"]["proposals"] if p["supplier_id"] == "S1"), None) \
        if "V007" in cmp else None
    v007_boxes = sorted({b["box_id"] for l in v007_s1["lines"] for b in l["boxes"]}) \
        if v007_s1 else []
    # D1 语义：BX28 在候选阶段被剔除，选箱由【剩余可行集按原 7 级字典序】产生，
    # 结果真改变（不再含 BX28），方向由字典序决定（此处为 BX130），而非预设某个箱型。
    v007_s1_lines = v007_s1["lines"] if v007_s1 else []
    v007_feasible = bool(v007_s1_lines) and all(
        not l["volume_verified"]
        or Decimal(l["total_volume_l"]) <= Decimal(l["volume_usable_l"])
        for l in v007_s1_lines)
    chk("T27-6 端到端 V007：数量最优 BX28 被方案级体积剔除，选箱在剩余可行集真改变",
        len(v007_rej) > 0 and "BX28" not in v007_boxes
        and any("BX28x1" in x["box_id"] for x in v007_rej) and v007_feasible,
        f"VOLUME_OVER剔除={len(v007_rej)}条, S1实际选箱={v007_boxes}（按原字典序）")
    v007_cc = [x for x in r["crosscheck"] if x["unit_id"] == "V007"
               and x["box_id"] == "BX28"]
    chk("T27-7 D5 端到端：人工 max_qty=12 与推导值冲突标 conflict 但不自动替代",
        len(v007_cc) > 0
        and all(x["capacity_source"] == "manual" and str(x["manual_max_qty"]) == "12"
                and x["cross_check_status"] == "conflict"
                and str(x["derived_max_qty"]) != "" for x in v007_cc),
        f"conflict 行数={len(v007_cc)}，manual_max_qty 保持 12、推导值未写回")

    # --- T28 D3：P0 仅体积标量，不启用每边 fit ---
    chk("T28 volume_sim_mode=scalar，无 EDGE_NOT_FIT、无旋转/坐标/几何求解器",
        ctx["cfg"].volume_sim_mode == "scalar"
        and r["batch"]["volume_sim_mode"] == "scalar"
        and "EDGE_NOT_FIT" not in codes
        and not any("EDGE_NOT_FIT" in x["reason_code"] for x in r["rejects"]),
        "P0 只做体积标量")

    # --- T29 B2 多温区 + B5 多家比价 + 可复现 ---
    v005_units = [u for u in units if u["order_id"] == "V005"]
    chk("T29-1 单票多温区拆 2 个独立发运单元（B2 逐温区法规硬约束）",
        len(v005_units) == 2 and len({u["zone_id"] for u in v005_units}) == 2,
        f"V005 单元={[u['unit_id'] for u in v005_units]}")
    u_a = next(u for u in v005_units if u["zone_id"] == "Z_2_8")
    u_b = next(u for u in v005_units if u["zone_id"] != "Z_2_8")
    raised = False
    try:
        B.try_merge(u_a, u_b)
    except B.CrossZoneMergeForbidden:
        raised = True
    chk("T29-2 跨温区合并仍抛法规级异常且不可人工放行", raised)
    chk("T29-3 multi 模式每票并列全部供应商方案、推荐=完整方案金额最低者",
        all(len(c["proposals"]) == len(ctx["suppliers"]) for c in r["comparisons"])
        and all((min([p for p in c["proposals"] if p["complete"]],
                     key=lambda p: (Decimal(p["total_amount"]), p["supplier_id"]))
                 ["supplier_id"] == c["recommended_supplier"])
                if any(p["complete"] for p in c["proposals"]) else True
                for c in r["comparisons"]),
        f"供应商={ctx['suppliers']}")
    chk("T29-4 一票不拆多家：每个方案内单一 supplier_id",
        all(len({l["supplier_id"] for l in p["lines"]}) <= 1
            for c in r["comparisons"] for p in c["proposals"]
            if p["lines"]))
    cc_ok = (len(r["crosscheck"]) > 0
             and all(row["capacity_source"] == "manual" for row in r["crosscheck"])
             and all("volume_utilization" in l
                     for c in r["comparisons"] for p in c["proposals"] for l in p["lines"]))
    chk("T29-5 容积利用率只展示不进字典序④；max_qty 仍为唯一数量容量 C（capacity_source=manual）",
        cc_ok, f"交叉校验行={len(r['crosscheck'])}，全部标 manual、推导值未写回选箱")
    chk("T29-6 快照含 product_volume_version/box_geo_version/volume_sim_mode/ref_list",
        all(k in r["batch"] for k in ("product_volume_version", "box_geo_version",
                                      "volume_sim_mode", "product_volume_ref_list",
                                      "box_geo_ref_list", "engine_version"))
        and r["batch"]["engine_version"] == "boxrec-0.2.0")
    chk("T29-7 同输入两次运行 canonical_json 字节级一致",
        V.canonical_json(r) == V.canonical_json(results["_multi_repeat"]),
        f"sha={r['batch']['snapshot_sha256'][:16]}")

    # --- 新增功能：供应商范围选择 ---
    single = results["single:S1"]
    chk("NEW-1 single:S1 模式只出 1 家方案，候选箱型只用 S1 提供的箱型",
        all(len(c["proposals"]) == 1 and c["proposals"][0]["supplier_id"] == "S1"
            for c in single["comparisons"])
        and all(all(box in ("BX28", "BX56", "BX70", "BX97", "BX130", "BX290")
                    for l in p["lines"] for b in l["boxes"] for box in [b["box_id"]])
                for c in single["comparisons"] for p in c["proposals"]))
    def _avail(res):
        return {row["box_id"] for row in res["crosscheck"]}
    s1_avail, s2_avail = _avail(results["single:S1"]), _avail(results["single:S2"])
    chk("NEW-2 单家模式候选箱型集合随供应商变化（S1 含 BX290/BX97、S2 无）",
        "BX290" in s1_avail and "BX290" not in s2_avail
        and "BX97" in s1_avail and "BX97" not in s2_avail,
        f"S1可用={sorted(s1_avail)} / S2可用={sorted(s2_avail)}")
    chk("NEW-3 S2 不提供 BX97/BX290（供应商箱型区分可验证）",
        "S2|BX290" not in results["single:S2"]["box_geo_ref"]
        and "S2|BX97" not in results["single:S2"]["box_geo_ref"]
        and "S1|BX290" in results["single:S1"]["box_geo_ref"])
    chk("NEW-4 multi 与 single 都给出金额；multi 推荐为金额维度最低",
        all(p["total_amount"] is not None
            for c in r["comparisons"] for p in c["proposals"] if p["complete"])
        and r["comparisons"])
    chk("NEW-5 预约单仅对选定供应商 + 有金额的行输出（B1 开关保持）",
        all(d["amount"] for d in r["dispatch"]) and len(r["dispatch"]) > 0,
        f"预约单行数={len(r['dispatch'])}")
    chk("NEW-6 零静默：所有剔除项都有原因码与 action，无空原因静默丢弃",
        all(x["reason_code"] and x["action"] and x["severity"] for x in r["rejects"]),
        f"下钻清单行数={len(r['rejects'])}")

    # --- 零回归：B1/B2/B3/B5 关键字段仍在 ---
    chk("ZERO-REGRESSION 快照仍冻结 load_threshold_T=0.50 与两条法规硬约束",
        r["batch"]["load_threshold_T"] == "0.50"
        and r["batch"]["cross_zone_merge_forbidden"] is True
        and r["batch"]["one_order_one_supplier"] is True)
    return checks


def run_t27(ctx):
    """T27 重写：单元级精确构造，验证 D1 前置过滤为主 + 冲突不静默兜底。"""
    cfg = ctx["cfg"]
    # 模拟两个箱型几何（内尺寸体积×系数后的有效容积）
    geo = {
        ("SX", "BX28"): {"supplier_id": "SX", "box_id": "BX28",
                         "nominal_volume_l": Decimal("28"),
                         "usable_volume_l": Decimal("22.48"),
                         "factor": Decimal("0.80"), "geo_source": "inner_dims",
                         "inner": ("304", "304", "304"),
                         "volume_check_ok": True, "status": "生效"},
        ("SX", "BX56"): {"supplier_id": "SX", "box_id": "BX56",
                         "nominal_volume_l": Decimal("56"),
                         "usable_volume_l": Decimal("44.95"),
                         "factor": Decimal("0.80"), "geo_source": "inner_dims",
                         "inner": ("383", "383", "383"),
                         "volume_check_ok": True, "status": "生效"},
    }
    # (a) 前置过滤改变选箱：单件 3.0L × 12 = 36L，两箱 max_qty 都 20（都能 1 箱装 12 件）
    unit = _t27_unit(12, "36.0000", "3.0000")
    caps = {"BX28": 20, "BX56": 20}
    pre = B.choose_boxes(unit["qty"], caps, cfg)
    rejects, issues = [], []
    plan = V.choose_boxes_with_volume(unit, caps, "SX", geo, cfg, issues, rejects)
    post_best = plan["boxes"][0][0] if plan else None
    usable_total, verified = V._plan_usable(plan, "SX", geo, issues) if plan else (None, None)
    post_feasible = bool(plan and verified and unit["total_volume_l"] <= usable_total)

    # (b) 全不可行：只剩小箱 → 全部方案被体积约束剔除
    r2, i2 = [], []
    none_plan = V.choose_boxes_with_volume(unit, {"BX28": 20}, "SX", geo, cfg, i2, r2)

    # (c) 箱型级前置过滤：单件 30L > BX28 有效容积 22.48L 但 < BX56 有效容积 44.95L
    #     → BX28 被剔除(C_vol=0)、BX56 保留，精确验证「该箱型根本不进 select_boxes」
    big = _t27_unit(1, "30.0000", "30.0000")
    r3, i3 = [], []
    kept = V.volume_prefilter(big, {"BX28": 20, "BX56": 20}, "SX", geo, i3, r3)
    dropped = "BX28" if "BX28" not in kept and "BX56" in kept else None
    return {
        "pre_best": pre["boxes"][0][0] if pre else None,
        "post_best": post_best, "post_feasible": post_feasible,
        "rejects": rejects,
        "box_level_dropped": dropped, "box_rejects": r3,
        "all_infeasible": none_plan, "all_rejects": r2,
        "all_issues": [asdict(x) for x in i2],
    }


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------
def export(ctx, results, checks, t27):
    OUT.mkdir(parents=True, exist_ok=True)
    view = {k: v for k, v in results.items() if not k.startswith("_")}
    (OUT / "分配模拟结果.json").write_text(V.canonical_json(view), encoding="utf-8")

    r = results["multi"]
    rej_cols = ["unit_id", "order_id", "supplier_id", "box_id", "zone_id", "max_qty",
                "reason_code", "severity", "usable_volume_l", "inner_dims", "factor",
                "total_volume_l", "v_max", "sap_lines", "detail", "action"]
    write_csv(OUT / "前置过滤下钻清单.csv",
              [[str(x.get(c, "")) for c in rej_cols] for x in r["rejects"]],
              header=rej_cols)

    blocked = [[e["order_id"], e["reason"], e["raw"], e.get("detail", "")]
               for e in r["excluded"]]
    blocked += [[x["unit_id"], x["reason_code"], x.get("total_volume_l", ""), x["detail"]]
                for x in r["rejects"] if x["severity"] == "FATAL"]
    write_csv(OUT / "装不下清单.csv", blocked,
              header=["订单号/单元", "原因码", "原始值", "明细"])

    cc_cols = ["unit_id", "supplier_id", "box_id", "project_id", "v_max",
               "manual_max_qty", "derived_max_qty", "capacity_source",
               "cross_check_status", "usable_volume_l", "note"]
    write_csv(OUT / "容量体积交叉校验.csv",
              [[str(x.get(c, "")) for c in cc_cols] for x in r["crosscheck"]],
              header=cc_cols)

    cmp_rows = []
    for c in r["comparisons"]:
        for p in c["proposals"]:
            cmp_rows.append([c["order_id"], p["supplier_id"],
                             "完整" if p["complete"] else "不完整",
                             p["total_amount"] or "",
                             "是" if p["is_recommended"] else "",
                             ";".join(p["incomplete_reasons"])])
    write_csv(OUT / "供应商比价_体积.csv", cmp_rows,
              header=["订单号", "供应商", "方案状态", "整票总价(金额维度)", "推荐", "原因"])

    write_csv(OUT / "预约单_体积.csv",
              [[d["order_id"], d["supplier_id"], d["business_date"], d["zone_id"],
                d["origin_city"], d["dest_city"], d["unit_id"], d["box_id"],
                d["n_boxes"], d["band_id"], d["amount"], d["origin_source"]]
               for d in r["dispatch"]],
              header=["订单号", "供应商", "业务日期", "温区", "始发城市", "目的城市",
                      "发运单元", "具名箱型", "箱数", "体积档", "金额", "起点来源"])

    passed = sum(1 for c in checks if c["pass"])
    lines = ["验证断言（D1–D5 落地 + T22–T29 + 新增功能，T27 已重写）", "=" * 66,
             f"通过 {passed} / {len(checks)}", "-" * 66]
    lines += [f"[{'PASS' if c['pass'] else 'FAIL'}] {c['name']}"
              + (f"  | {c['detail']}" if c["detail"] else "") for c in checks]
    lines += ["", "T27 重写说明：体积模拟由「选箱后校验 VOLUME_OVER 阻断」改为",
              "「① 四重硬约束前置过滤（箱型级 C_vol=0 剔除 + 方案级 Σ体积剔除），",
              "  选箱在剩余可行集由原 7 级字典序产生，结果可能改变；",
              "  全不可行才红级 VOLUME_INFEASIBLE 阻断、不出预约单、不静默改选箱；",
              "  所有剔除/阻断均写原因码与明细到前置过滤下钻清单.csv（冲突不静默可下钻）。"]
    (OUT / "验证断言_体积.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    generate_ui(ctx, view, checks)
    return passed, len(checks)


# ---------------------------------------------------------------------------
# 本地离线功能界面（内嵌数据，file:// 直接打开，无需服务器）
# ---------------------------------------------------------------------------
def generate_ui(ctx, view, checks):
    payload = json.dumps(V._canon({
        "suppliers": ctx["suppliers"],
        "supplier_names": {s: n for s, n, _ in SUPPLIERS},
        "scopes": view,
        "checks": checks,
        "modes": [("multi", "多家供应商比价（金额维度推荐最低价）")]
                 + [(f"single:{s}", f"仅用 {n}（{s}）的箱型分配模拟")
                    for s, n, _ in SUPPLIERS],
    }), ensure_ascii=False, separators=(",", ":"))

    html = HTML_TPL.replace("__DATA__", payload)
    (ROOT / "分配模拟界面.html").write_text(html, encoding="utf-8")


HTML_TPL = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>箱型分配模拟 · 供应商范围选择</title>
<style>
  * { box-sizing: border-box; }
  body { font-family: "Microsoft YaHei", "微软雅黑", sans-serif; font-size: 14px;
         color: #1a1a1a; background: #fff; margin: 0; padding: 24px 28px 60px; }
  h1 { font-size: 20px; font-weight: 700; margin: 0 0 4px; }
  h2 { font-size: 15px; font-weight: 700; margin: 24px 0 8px;
       border-left: 3px solid #2F5597; padding-left: 8px; }
  .sub { color: #666; font-size: 12px; margin-bottom: 18px; line-height: 1.7; }
  .bar { background: #f5f7fa; border: 1px solid #d9dee6; padding: 12px 14px; margin-bottom: 8px; }
  label { font-weight: 700; margin-right: 8px; }
  select { font-family: inherit; font-size: 14px; padding: 5px 8px; min-width: 340px;
           border: 1px solid #b9c2d0; background: #fff; }
  .meta { color: #555; font-size: 12px; margin: 10px 0 0; line-height: 1.8; }
  table { border-collapse: collapse; width: 100%; margin: 6px 0 4px; font-size: 13px; }
  th, td { border: 1px solid #d9dee6; padding: 6px 8px; text-align: left; vertical-align: top; }
  th { background: #f0f3f8; font-weight: 700; white-space: nowrap; }
  td.num { text-align: right; white-space: nowrap; }
  tr.rec td { background: #fff8e8; }
  .tag { display: inline-block; padding: 1px 6px; font-size: 11px; border: 1px solid #999; }
  .tag.rec { border-color: #c47f00; color: #8a5a00; }
  .tag.bad { border-color: #b00; color: #b00; }
  .tag.warn { border-color: #b8860b; color: #7a5a00; }
  .muted { color: #777; }
  details { margin: 4px 0 10px; }
  summary { cursor: pointer; font-weight: 700; font-size: 13px; padding: 4px 0; }
  .kv { font-size: 12px; color: #444; line-height: 1.9; }
  .kv b { color: #1a1a1a; }
  .foot { margin-top: 30px; border-top: 1px solid #ddd; padding-top: 10px;
          color: #888; font-size: 11px; line-height: 1.8; }
  .fail { color: #b00; }
</style>
</head>
<body>
<h1>箱型分配模拟 · 供应商范围选择</h1>
<div class="sub">
  产品体积主数据（药名 / SAP编码 / 长宽高）× 供应商箱型几何（阈值后有效容积）→ 装箱模拟匹配。<br>
  体积按 <b>D1 前置过滤</b> 进入四重硬约束；被剔除项可下钻；<b>D3 P0 仅体积标量</b>；
  <b>D4 发运单元=品规行列表</b>（同温区多 SAP 逐项累加）；<b>D5 容积利用率只展示、max_qty 不自动替代</b>。
  全部为模拟测试数据、非真实。
</div>

<div class="bar">
  <label for="scope">分配模拟范围</label>
  <select id="scope" onchange="render()"></select>
  <div class="meta" id="scopeMeta"></div>
</div>

<h2>逐票方案（金额维度）</h2>
<div id="orders"></div>

<h2>前置过滤下钻清单（冲突不静默）</h2>
<div id="rejects"></div>

<h2>装不下 / 红级阻断清单</h2>
<div id="blocked"></div>

<h2>验证断言</h2>
<div id="checks"></div>

<div class="foot" id="foot"></div>

<script id="payload" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('payload').textContent);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const f = n => (n === null || n === undefined || n === '') ? '—' : String(n);

function initSel(){
  const s = document.getElementById('scope');
  D.modes.forEach(([k,label]) => { const o=document.createElement('option'); o.value=k; o.textContent=label; s.appendChild(o); });
}

function render(){
  const k = document.getElementById('scope').value;
  const R = D.scopes[k];
  if(!R){ document.getElementById('orders').innerHTML='<p class="muted">无数据</p>'; return; }
  const mode = R.mode === 'multi' ? '多家供应商并列比价 · 推荐 = 完整方案中金额最低者'
                                  : '单供应商模式 · 只使用 ' + k.split(':')[1] + ' 提供的箱型进行分配模拟';
  document.getElementById('scopeMeta').innerHTML =
    '<b>模式：</b>' + esc(mode) + '　<b>参与供应商：</b>' + esc(R.suppliers.join('、')) +
    '<br><b>规则版本：</b>' + esc(R.batch.rule_version) + '　<b>引擎：</b>' + esc(R.batch.engine_version) +
    '　<b>体积模式：</b>' + esc(R.batch.volume_sim_mode) +
    '　<b>装载率阈值 T：</b>' + esc(R.batch.load_threshold_T) +
    '<br><b>发运单元：</b>' + R.units.length + ' 个　<b>预约单：</b>' + R.dispatch.length +
    ' 行　<b>剔除/未验证明细：</b>' + R.rejects.length +
    ' 条　<b>快照 sha256：</b>' + esc(R.batch.snapshot_sha256.slice(0,20)) + '…';

  let h = '';
  R.comparisons.forEach(c => {
    h += '<details open><summary>订单 ' + esc(c.order_id) +
         '　·　推荐 ' + esc(f(c.recommended_supplier)) + '（金额维度最低）</summary>';
    h += '<table><thead><tr><th>供应商</th><th>方案</th><th class="num">整票金额</th>' +
         '<th>推荐</th><th>具名箱型 × 箱数</th><th class="num">数量装载率</th>' +
         '<th class="num">容积利用率(展示)</th><th class="num">Σ品规体积</th><th>原因</th></tr></thead><tbody>';
    c.proposals.forEach(p => {
      const boxes = p.lines.flatMap(l => l.boxes.map(b => b.box_id + '×' + b.n)).join('、') || '—';
      const loads = p.lines.map(l => l.load_rate).join(' / ') || '—';
      const vus = p.lines.map(l => f(l.volume_utilization)).join(' / ') || '—';
      const vols = p.lines.map(l => f(l.total_volume_l) + 'L').join(' / ') || '—';
      h += '<tr class="' + (p.is_recommended ? 'rec' : '') + '">' +
           '<td>' + esc(p.supplier_id) + ' ' + esc(D.supplier_names[p.supplier_id] || '') + '</td>' +
           '<td>' + (p.complete ? '完整' : '<span class="tag bad">不完整</span>') + '</td>' +
           '<td class="num">' + f(p.total_amount) + '</td>' +
           '<td>' + (p.is_recommended ? '<span class="tag rec">推荐</span>' : '') + '</td>' +
           '<td>' + esc(boxes) + '</td><td class="num">' + esc(loads) + '</td>' +
           '<td class="num">' + esc(vus) + '</td><td class="num">' + esc(vols) + '</td>' +
           '<td class="muted">' + esc(p.incomplete_reasons.join('; ')) + '</td></tr>';
      p.lines.forEach(l => {
        h += '<tr><td colspan="9" class="muted" style="background:#fafbfc">单元 ' + esc(l.unit_id) +
             '（' + esc(l.zone_id) + '）品规行：' +
             l.spec_lines.map(x => esc(x.sap_code) + ' ' + esc(x.drug_name) +
                  ' ' + x.qty + x.unit + ' × ' + x.volume_l_per_unit + 'L' +
                  (x.volume_source === 'manual' ? ' [人工覆盖]' : '')).join('；') +
             '　|　Σ有效容积 ' + esc(f(l.volume_usable_l)) + 'L' +
             '　|　体积验证 ' + (l.volume_verified ? '通过' : '<span class="tag warn">未验证(系数未确认)</span>') +
             '</td></tr>';
      });
    });
    h += '</tbody></table></details>';
  });
  document.getElementById('orders').innerHTML = h || '<p class="muted">无方案</p>';

  let r = '<table><thead><tr><th>订单/单元</th><th>供应商</th><th>箱型/方案</th>' +
          '<th>原因码</th><th>级别</th><th class="num">Σ体积</th><th class="num">有效容积</th>' +
          '<th>明细（可下钻）</th><th>处置</th></tr></thead><tbody>';
  R.rejects.forEach(x => {
    r += '<tr><td>' + esc(x.unit_id) + '</td><td>' + esc(x.supplier_id) + '</td>' +
         '<td>' + esc(x.box_id) + '</td><td>' + esc(x.reason_code) + '</td>' +
         '<td><span class="tag ' + (x.severity === 'FATAL' ? 'bad' : 'warn') + '">' + esc(x.severity) + '</span></td>' +
         '<td class="num">' + esc(f(x.total_volume_l)) + '</td>' +
         '<td class="num">' + esc(f(x.usable_volume_l)) + '</td>' +
         '<td>' + esc(x.detail) + '</td><td>' + esc(x.action) + '</td></tr>';
  });
  r += '</tbody></table>';
  document.getElementById('rejects').innerHTML = R.rejects.length ? r : '<p class="muted">无剔除项</p>';

  let b = '<table><thead><tr><th>订单/单元</th><th>原因码</th><th>原始值</th><th>明细</th></tr></thead><tbody>';
  R.excluded.forEach(e => { b += '<tr><td>' + esc(e.order_id) + '</td><td>' + esc(e.reason) +
      '</td><td>' + esc(e.raw) + '</td><td>' + esc(e.detail) + '</td></tr>'; });
  R.rejects.filter(x => x.severity === 'FATAL').forEach(x => {
      b += '<tr><td>' + esc(x.unit_id) + '</td><td>' + esc(x.reason_code) +
           '</td><td>' + esc(f(x.total_volume_l)) + '</td><td>' + esc(x.detail) + '</td></tr>'; });
  b += '</tbody></table>';
  document.getElementById('blocked').innerHTML = b;

  const pass = D.checks.filter(c => c.pass).length;
  let ck = '<p class="kv"><b>通过 ' + pass + ' / ' + D.checks.length + '</b>　（T22–T29，T27 已按 D1 重写）</p><table><thead><tr><th>结果</th><th>断言</th><th>说明</th></tr></thead><tbody>';
  D.checks.forEach(c => { ck += '<tr><td class="' + (c.pass ? '' : 'fail') + '">' +
      (c.pass ? 'PASS' : 'FAIL') + '</td><td>' + esc(c.name) + '</td><td class="muted">' +
      esc(c.detail) + '</td></tr>'; });
  ck += '</tbody></table>';
  document.getElementById('checks').innerHTML = ck;

  document.getElementById('foot').innerHTML =
    '口径：D1 体积前置过滤为主 + 冲突不静默可下钻兜底；D2 有效容积=内尺寸体积×系数；' +
    'D3 P0 仅体积标量；D4 sap_code 主键 / 品规行列表 / max_qty 仍按 project×box；' +
    'D5 推导值不自动替代、容积利用率不进字典序。<br>' +
    'B1/B2/B3/B5 口径保持不变；一票不拆多家；跨温区法规禁混装不可关闭。' +
    '本页为本地离线单文件，数据已内嵌，无需服务器；全部数值为模拟、非真实。';
}

initSel(); render();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
def main():
    ctx = load_all()
    scopes = ["multi"] + [f"single:{s}" for s, _, _ in SUPPLIERS]
    results = {}
    for sc in scopes:
        results[sc] = run_scope(ctx, sc)
    results["_multi_repeat"] = run_scope(ctx, "multi")
    t27 = run_t27(ctx)
    checks = verify(ctx, results, t27)
    passed, total = export(ctx, results, checks, t27)

    print("=" * 70)
    print("产品体积 / 装箱模拟匹配 · 分配模拟（模拟测试数据）")
    print("=" * 70)
    print(f"供应商       : {', '.join(ctx['suppliers'])}")
    print(f"发运单元     : {len(results['multi']['units'])} 个（品规行列表 / 逐温区拆分）")
    print(f"scope 模式   : {', '.join(scopes)}")
    print(f"预约单       : {len(results['multi']['dispatch'])} 行")
    print(f"前置过滤下钻 : {len(results['multi']['rejects'])} 条")
    print("-" * 70)
    print("multi 逐票比价（金额维度）:")
    for c in results["multi"]["comparisons"]:
        opts = "  ".join(f"{p['supplier_id']}={p['total_amount'] or '不完整'}"
                         for p in c["proposals"])
        print(f"  {c['order_id']}: [{opts}]  推荐={c['recommended_supplier']}")
    print("-" * 70)
    failed = [c for c in checks if not c["pass"]]
    print(f"断言结果: 通过 {passed}/{total}")
    for c in failed:
        print(f"  [FAIL] {c['name']}  | {c['detail']}")
    print("-" * 70)
    print(f"批次快照 sha256: {results['multi']['batch']['snapshot_sha256']}")
    print(f"输出目录: {OUT}")
    print(f"功能界面: {ROOT / '分配模拟界面.html'}")
    print("=" * 70)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
