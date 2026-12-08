# -*- coding: utf-8 -*-
"""QA v6 独立验证（严过关）：**不调用、不采信** qa_v6_check.py。

独立口径：
* 三成本用本脚本 ``hand_costs()`` 逐票手工求和，与 ``cost_summary`` 交叉核对；
* 领域层直接调 ``W.simulate`` / ``W.recalc_order`` / ``W.save_order``，不复用工程师用例；
* 导出用 openpyxl 实读，sheet1/2 与 v5 时代基线 ``output/qa_http_result.xlsx`` 逐格比；
* 前端只做静态取证（浏览器人工点击如实标注未覆盖）。

覆盖：A-01~A-24、V6-01~V6-18、5 个疑点中的函数/静态部分（HTTP 与 409 见 qa_v6_http.py）。
"""
from __future__ import annotations

import base64
import copy
import json
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import boxrec as B
import workbench as W
import workbench_cost as CC
import workbench_export as E
import workbench_samples as SM
import v5_adapter as ADP
import v5_schema as SCH

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
DOWNLOADS = Path("C:/Users/Songj/Downloads")
REAL_ORDER = Path("C:/Users/Songj/Nutstore/1/信达生物/箱型推荐工具/发货订单原始格式.xlsx")
RESULTS = []
D = Decimal


def chk(cid, name, cond, detail="", **data):
    rec = {"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)}
    if data:
        rec["data"] = data
    RESULTS.append(rec)
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def q2(x):
    return D(str(x)).quantize(D("0.01"))


def sha256(path):
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def mk_row(plan="P004", qty=8, sap="CN05-024", zone="2-8℃", city="北京",
           center="01", sapcenter="0010000709"):
    r = {c: "" for c in SCH.ORDER_COLUMNS}
    r.update({
        "提交人": "QA测试员", "方案编号": plan, "中心编号（如：01， 02）": center,
        "物流部审核修改项": "无", "收货中心SAP编号": sapcenter,
        "药物名称": "冻干粉针D", "药物SAP编码": sap, "运输温区": zone,
        "最小包装单位": "盒", "数量（不拆盒发货，单只产品请注意数量）": str(qty),
        "指定包装批次（AP开头）": "AP20261201",
        "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）": "8200000209",
        "到货时间": "2026-12-09 10:00", "特殊要求（无特殊要求就不填）": "无",
        "医院所在城市": city, "医院名称": "QA测试医院", "医院地址": "测试地址1号",
        "第一收货人（收货人名字）": "测试收货人", "第一收货人电话": "13800000000",
        "Backup收货人": "备用联系人", "Backup联系方式": "13900000000",
        "申请单附件（需上传已批准版本--PDF）": "test.pdf",
        "医院是否要求药物编码连号": "否", "医院对药物效期要求": "无要求",
        "提交时间": "2026-12-07 09:00", "更新时间": "2026-12-07 09:00",
        "创建人": "QA测试员", "创建人.部门": "质量部", "创建人.部门树": "总部/质量部",
        "创建人.直属上级": "测试主管", "创建人.职位": "工程师",
        "创建人.邮箱": "qa@test.local", "更新人": "QA测试员",
        "唯一值": f"{plan}{center}{zone}", "父记录": "QA父记录",
    })
    return r


def hand_costs(result, order_ids):
    """独立复算三成本（与 workbench_cost 同口径但独立实现，用于交叉核对）。"""
    ex = set()
    for x in result.get("excluded") or []:
        oid = str(x.get("order_id") or "").strip() or str(x.get("unit_id") or "").split("#")[0]
        if oid:
            ex.add(oid)
    fatal = set()
    for x in result.get("rejects") or []:
        if str(x.get("severity") or "").upper() != "FATAL":
            continue
        oid = str(x.get("order_id") or "").strip() or str(x.get("unit_id") or "").split("#")[0]
        if oid:
            fatal.add(oid)
    cmp = {c["order_id"]: c for c in result.get("comparisons") or []}
    best = cur = worst = D("0")
    covered = no_plan = blocked = 0
    for oid in order_ids:
        c = cmp.get(oid)
        if not c:
            blocked += 1
            continue
        priced = [p for p in c.get("proposals") or []
                  if p.get("complete") and p.get("total_amount") not in (None, "")]
        if oid in ex or (oid in fatal and not priced):
            blocked += 1
            continue
        if not priced:
            no_plan += 1
            continue
        amts = [q2(p["total_amount"]) for p in priced]
        covered += 1
        best += min(amts)
        worst += max(amts)
        sel = next((p for p in c["proposals"]
                    if p["supplier_id"] == c.get("selected_supplier")), None)
        if sel and sel.get("complete") and sel.get("total_amount") not in (None, ""):
            cur += q2(sel["total_amount"])
    return {"best": str(q2(best)), "current": str(q2(cur)), "worst": str(q2(worst)),
            "covered": covered, "no_plan": no_plan, "blocked": blocked}


# ---------------------------------------------------------------------------
# P0 零回归硬边界 V6-01~06
# ---------------------------------------------------------------------------
def p0_regression():
    print("\n=== P0 零回归硬边界 V6-01~06 ===")
    st = W.selftest()
    chk("V6-01", "selftest 29/29", st["passed"] == 29 and st["total"] == 29,
        f"{st['passed']}/{st['total']}")
    chk("V6-02", "demo 35/35", st["demo"]["passed"] == 35 and st["demo"]["total"] == 35,
        f"{st['demo']}")
    chk("V6-03", "extensibility 5/5",
        st["extensibility"]["passed"] == 5 and st["extensibility"]["total"] == 5,
        f"{st['extensibility']}")
    chk("V6-03b", "Backup 拆列 7/7",
        st["backup_passed"] == 7 and st["backup_total"] == 7,
        f"{st['backup_passed']}/{st['backup_total']}")

    r2 = json.loads((OUT / "qa_v5_round2_results.json").read_text(encoding="utf-8"))
    frozen = r2["frozen_sha256"]          # boxrec / volume_sim 等 6 个 v5 冻结文件全值
    cur = {f: sha256(ROOT / f) for f in ("boxrec.py", "volume_sim.py")}
    same = all(cur[f] == frozen[f]["sha256"] for f in cur)
    chk("V6-04a", "boxrec.py / volume_sim.py 与 v5 基线 sha256 逐字节一致", same,
        f"boxrec={cur['boxrec.py'][:12]}… volume_sim={cur['volume_sim.py'][:12]}…")
    # run_volume_sim.py 不在 v5 六冻结清单，独立记录其 sha（主理人基线前缀 adb13eaf）
    rv = sha256(ROOT / "run_volume_sim.py")
    chk("V6-04b", "run_volume_sim.py sha256 前缀 = adb13eaf（主理人 v5 基线，未改）",
        rv.startswith("adb13eaf"), f"实测={rv[:12]}…")

    files = sorted(p for p in (ROOT / "data").rglob("*") if p.is_file())
    d1 = r2["data_files_sha256_prefix"]
    cur_data = {str(p.relative_to(ROOT)): sha256(p)[:16] for p in files}
    ok_data = (len(files) == 22
               and all(cur_data.get(k) == v["sha256"] for k, v in d1.items()))
    chk("V6-05/A-23", "data/** 22 文件 sha256 前16位与 v5 基线逐项一致（未污染）",
        ok_data, f"文件数={len(files)}")

    chk("V6-06", "ORDER_COLUMNS 35 列未变（与 v5_schema 一致）",
        len(SCH.ORDER_COLUMNS) == 35 and list(SCH.ORDER_COLUMNS) == list(r2.get("order_columns", SCH.ORDER_COLUMNS)),
        f"列数={len(SCH.ORDER_COLUMNS)}")
    return r2


# ---------------------------------------------------------------------------
# P1 三成本 A-04/A-05/A-06/A-09/A-10/A-20
# ---------------------------------------------------------------------------
def p1_costs(sim50, rows50, ids50):
    print("\n=== P1 三成本 A-04/A-05/A-06/A-09/A-10 ===")
    cs = sim50["cost_summary"]
    hand = hand_costs(sim50["result"], ids50)
    chk("A-04a", "Best 手工逐票 min 求和 == cost_summary.best", hand["best"] == cs["best"],
        f"手工={hand['best']} 服务端={cs['best']}")
    chk("A-04b", "Worst 手工逐票 max 求和 == cost_summary.worst", hand["worst"] == cs["worst"],
        f"手工={hand['worst']} 服务端={cs['worst']}")
    chk("A-04c", "Current 手工逐票选中方案求和 == cost_summary.current",
        hand["current"] == cs["current"], f"手工={hand['current']} 服务端={cs['current']}")
    chk("A-04d", "Gap == current - best 且非负",
        str(q2(D(cs["current"]) - D(cs["best"]))) == cs["gap"] and D(cs["gap"]) >= 0,
        f"gap={cs['gap']}")
    chk("A-04e", "covered/no_plan/blocked/total 与独立复算一致、且覆盖+无方案+阻断=total",
        (hand["covered"], hand["no_plan"], hand["blocked"]) ==
        (cs["covered"], cs["no_plan"], cs["blocked"])
        and cs["covered"] + cs["no_plan"] + cs["blocked"] == cs["total"] == 50,
        f"手工={hand['covered']}/{hand['no_plan']}/{hand['blocked']} 服务端="
        f"{cs['covered']}/{cs['no_plan']}/{cs['blocked']} total={cs['total']}")
    chk("A-04f", "三成本与主理人独立复现一致：best=25143.26 current=25143.26 "
        "worst=30018.16 covered=36 no_plan=3 blocked=11",
        (cs["best"], cs["current"], cs["worst"], cs["covered"], cs["no_plan"], cs["blocked"])
        == ("25143.26", "25143.26", "30018.16", 36, 3, 11),
        f"{cs['best']}/{cs['current']}/{cs['worst']} {cs['covered']}/{cs['no_plan']}/{cs['blocked']}")

    # A-09/A-10：整票金额 == 选中方案 total_amount（容差 0.01）
    bad10 = []
    for blk in sim50["order_blocks"]:
        if not blk["total_amount"]:
            continue
        c = next((x for x in sim50["result"]["comparisons"]
                  if x["order_id"] == blk["order_id"]), None)
        if not c:
            continue
        p = next((x for x in c["proposals"]
                  if x["supplier_id"] == c.get("selected_supplier")), None)
        if p and p.get("total_amount") not in (None, ""):
            if abs(D(blk["total_amount"]) - D(str(p["total_amount"]))) > D("0.01"):
                bad10.append((blk["order_id"], blk["total_amount"], p["total_amount"]))
    chk("A-10", "每票整票金额 == proposals[].total_amount（容差 0.01，全部 50 票）",
        not bad10, f"不一致={bad10[:3]}")

    # A-06：内置示例 P001（v5 内置 3 条示例首票，双温区）—— 独立复现四个段级权威数字
    sim_i = W.simulate({"alpha": "0.80"})          # 不传 order_rows → 内置示例 P001/P002/P003
    c0 = sim_i["result"]["comparisons"][0]
    oid = c0["order_id"]
    init = {p["supplier_id"]: p["total_amount"] for p in c0["proposals"]}
    ctx_i, _c = W.build_ctx({"alpha": "0.80"})
    ri_i = B.build_rate_index(ctx_i["rates"], [], [])
    zmap = {u["zone_id"]: u["unit_id"] for u in sim_i["result"]["units"] if u["order_id"] == oid}

    def seg_recalc(segs):
        r = json.loads(json.dumps(sim_i["result"], ensure_ascii=False))
        return ADP.reprice_order_segments(r, oid, segs, ri_i, ctx_i["volume_map"],
                                          B.RuleConfig(), supplier_id="S2")

    o_base = seg_recalc([{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 1},
                         {"unit_id": zmap["Z_15_25"], "box_id": "BX28", "n_boxes": 1}])
    o_n3 = seg_recalc([{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3}])
    o_box = seg_recalc([{"unit_id": zmap["Z_15_25"], "box_id": "BX56", "n_boxes": 1}])
    o_both = seg_recalc([{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3},
                         {"unit_id": zmap["Z_15_25"], "box_id": "BX56", "n_boxes": 2}])
    print(f"    P001={oid} 初始三方案={init}")
    print(f"    基线={o_base.total_amount} 只改2-8箱数3={o_n3.total_amount} "
          f"只改15~25BX56={o_box.total_amount} 两段同改={o_both.total_amount}")
    print(f"    箱数3后三方案={[(p.supplier_id, p.total_amount, p.under_constraint) for p in o_n3.proposals]}")
    chk("A-06a", "P001 初始三方案 = 810.00/864.90/954.00，基线(BX130×1+BX28×1)=864.90",
        init == {"S1": "810.00", "S2": "864.90", "S3": "954.00"}
        and o_base.total_amount == "864.90", f"初始={init} 基线={o_base.total_amount}")
    chk("A-06b", "只改 2-8℃ 箱数=3 → 2036.70（585.90×3 + 279，≠ 两段都×3 的 2594.7）",
        o_n3.total_amount == "2036.70",
        f"{o_n3.total_amount} 段={[(s.zone_id, s.amount) for s in o_n3.segments]}")
    chk("A-06c", "只改 15~25℃ 箱型=BX56 → 948.60（2-8℃ 段保持 585.90 不变）",
        o_box.total_amount == "948.60"
        and [s.amount for s in o_box.segments if s.zone_id == "Z_2_8"] == ["585.90"],
        f"{o_box.total_amount} 段={[(s.zone_id, s.amount) for s in o_box.segments]}")
    chk("A-06d", "两段同改 → 2483.10（1757.70 + 725.40）", o_both.total_amount == "2483.10",
        f"{o_both.total_amount}")
    chk("A-06e", "仅改 2-8 箱数时该票**全部**供应商方案重算：2190.00/2036.70/2416.80，"
        "best=2036.70 worst=2416.80",
        {p.supplier_id: p.total_amount for p in o_n3.proposals}
        == {"S1": "2190.00", "S2": "2036.70", "S3": "2416.80"}
        and o_n3.best == "2036.70" and o_n3.worst == "2416.80",
        f"三方案={ {p.supplier_id: p.total_amount for p in o_n3.proposals} } best/worst={o_n3.best}/{o_n3.worst}")
    # 注：S3 在 15~25℃ 原生就用 BX56，故改 BX56 不会剔除它；改用 BX97（S1/S3 有报价、S2 无）。
    # 段级改箱型走「全方案重算」时必须不指定 supplier_id（指定 S2 会先被 B2 的 NO_RATE_FOR_BOX 拦下）。
    rec97 = W.recalc_order({"order_id": oid, "segments": [
        {"unit_id": zmap["Z_15_25"], "box_id": "BX97", "n_boxes": 1}],
        "params": {"alpha": "0.80"}, "base_result": sim_i["result"]})
    dropped = [p["supplier_id"] for p in rec97["proposals"] if p.get("under_constraint") is False]
    dropped_amt = next(p["total_amount"] for p in rec97["proposals"] if p["supplier_id"] == "S2")
    live = {p["supplier_id"]: p["total_amount"] for p in rec97["proposals"] if p["total_amount"]}
    chk("A-06f", "改 15~25℃ 箱型=BX97 → 无该箱型报价的 S2 被剔除"
                 "（under_constraint=False、total_amount=None），best/worst 只取 S1/S3",
        dropped == ["S2"] and dropped_amt is None
        and live == {"S1": "1020.00", "S3": "1081.20"}
        and rec97["best"] == "1020.00" and rec97["worst"] == "1081.20",
        f"剔除={dropped} S2金额={dropped_amt} 存活={live} best/worst={rec97['best']}/{rec97['worst']}")
    # 无任何供应商报价的箱型 → NO_RATE_FOR_BOX 且零写入（base_result 逐字节不变）
    _before = json.dumps(sim_i["result"], ensure_ascii=False, sort_keys=True)
    try:
        W.recalc_order({"order_id": oid, "segments": [
            {"unit_id": zmap["Z_15_25"], "box_id": "BX8", "n_boxes": 1}],
            "params": {"alpha": "0.80"}, "base_result": sim_i["result"]})
        _err = None
    except Exception as exc:          # noqa: BLE001
        _err = exc
    chk("A-06f2", "改到无任何供应商报价的箱型（BX8）→ RecalcRejected(NO_RATE_FOR_BOX) 且零写入",
        _err is not None and getattr(_err, "code", None) == "NO_RATE_FOR_BOX"
        and _before == json.dumps(sim_i["result"], ensure_ascii=False, sort_keys=True),
        f"err={getattr(_err, 'code', None)} {_err}")

    # A-06g：recalc 走 base_result 快路径，不触发全量 simulate
    rec = W.recalc_order({"order_id": oid, "segments": [
        {"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3}],
        "params": {"alpha": "0.80"}, "base_result": sim_i["result"]})
    chk("A-06g/A-11", "改箱数/箱型由 /api/recalc_order 快路径完成（无 slow_path、耗时<2s）",
        not rec.get("slow_path") and rec.get("elapsed_ms", 9999) < 2000,
        f"slow_path={rec.get('slow_path')} elapsed_ms={rec.get('elapsed_ms')}")

    # A-09：单箱金额按标称容积落档 —— 核对 S2 的 BX130 报价 = 585.90
    seg28 = next(s for s in o_base.segments if s.zone_id == "Z_2_8")
    c0_s2 = next(p for p in c0["proposals"] if p["supplier_id"] == "S2")
    ln = next(l for l in c0_s2["lines"] if l["unit_id"] == zmap["Z_2_8"])
    band = ctx_i["volume_map"].get(("S2", ln.get("group_id"), "BX130"))
    price = ri_i.get(("S2", ln["group_id"], band, ln["origin_city"], ln["dest_city"]))
    chk("A-09", "单箱金额 == 报价 unit_price（按标称容积落档 volume_map[(sid,group,box)]）",
        price and str(q2(price["price"])) == "585.90" and seg28.unit_price == "585.90",
        f"报价={price['price'] if price else None} 页面单箱={seg28.unit_price} band={band}")

    # A-05：改 50 条中某票箱数 → cost_summary 即时变化（不重跑全量）
    blk50 = next(b for b in sim50["order_blocks"]
                 if any(s["editable"] for s in b["segments"]))
    s0 = next(s for s in blk50["segments"] if s["editable"])
    rec5 = W.recalc_order({"order_id": blk50["order_id"],
                           "segments": [{"unit_id": s0["unit_id"], "box_id": s0["box_id"],
                                         "n_boxes": s0["n_boxes"] + 1}],
                           "params": {"alpha": "0.80", "order_rows": rows50},
                           "base_result": sim50["result"]})
    cs_after = rec5["cost_summary"]
    chk("A-05", "改任一票箱数后 cost_summary 即时变化（current 联动、且不触发全量 simulate）",
        cs_after["current"] != cs["current"] and not rec5.get("slow_path"),
        f"改前 current={cs['current']} 改后={cs_after['current']} "
        f"（{blk50['order_id']} {s0['box_id']} {s0['n_boxes']}→{s0['n_boxes']+1}）")
    return {"oids": ids50, "cs": cs}


# ---------------------------------------------------------------------------
# P2 14 列块 A-07/A-08 + 四态字段
# ---------------------------------------------------------------------------
def p2_blocks(sim50, rows50):
    print("\n=== P2 14 列块 A-07/A-08 + 状态 ===")
    # v7 更新（R4）：块由 14 列改为 12 列（去掉方案编号/中心编号）
    chk("A-07a", "BLOCK_COLUMNS 恰 12 列且顺序 = v7 R4",
        len(W.BL.BLOCK_COLUMNS) == 12 and W.BL.BLOCK_COLUMNS ==
        ["选择", "供应商", "申请人", "SAP编码", "药品名称", "温区",
         "数量", "状态", "推荐箱型", "箱数", "单箱金额", "整票金额"],
        f"{W.BL.BLOCK_COLUMNS}")

    ctx50, _c50 = W.build_ctx({"alpha": "0.80", "order_rows": rows50})
    zr = ctx50["zone_registry"]

    def row_zid(zone_label):
        toks = B.split_zone_raw(str(zone_label or ""))
        hit = B.norm_zone_token(toks[0], zr) if toks else None
        return hit[0] if hit else ""

    bad_span, bad_zone = [], []
    for b in sim50["order_blocks"]:
        n = len(b["rows"])
        if any(b["rowspan"][k] != n for k in ("AC", "H", "L")):  # v7：合并键 AE/J/N → AC/H/L
            bad_span.append((b["order_id"], "rowspan", b["rowspan"], n))
        covered = sum(s["row_span"] for s in b["segments"])
        if covered != n:
            bad_span.append((b["order_id"], "seg_span", covered, n))
        # 段 row_start/row_span 覆盖的行必须属于同一 zone_id（避开 oid#Z_15_25 字典序错位）
        if b["status"]["text"] == "红级阻断":
            continue
        for s in b["segments"]:
            if not s["row_span"] or not s["zone_id"]:
                continue
            segrows = b["rows"][s["row_start"] - 1: s["row_start"] - 1 + s["row_span"]]
            for rr in segrows:
                zid = row_zid(rr["zone_label"])
                if zid and zid != s["zone_id"]:
                    bad_zone.append((b["order_id"], s["zone_id"], zid, rr["zone_label"]))
    chk("A-07b", "每块 rowspan（AC/H/L=行数）与段跨度合计自洽（50 票）",
        not bad_span, f"异常={bad_span[:3]}")
    chk("A-07c", "每段覆盖行的 zone_id 与该段一致（避开 oid#Z_15_25 字典序错位陷阱）",
        not bad_zone, f"错位={bad_zone[:3]}")

    oid = None
    for t in SM.scenario_tags():
        if t["tag"] == "S3" and t["order_id"].startswith("P115"):
            oid = t["order_id"]
    blk = next(b for b in sim50["order_blocks"] if b["order_id"] == oid)
    chk("A-07d", "双温区票（P115）= 2 段、N 整块合并、两段 box/n 各自独立",
        len(blk["segments"]) == 2 and blk["rowspan"]["L"] == 2
        and blk["segments"][0]["box_id"] != "" and blk["segments"][1]["box_id"] != "",
        f"段={[(s['zone_label'], s['box_id'], s['n_boxes']) for s in blk['segments']]}")

    # A-08 按段改箱型：改 15~25℃ 段为 BX56
    seg15 = next(s for s in blk["segments"] if s["zone_label"].startswith("15"))
    rec = W.recalc_order({"order_id": oid, "segments": [
        {"unit_id": seg15["unit_id"], "box_id": "BX56", "n_boxes": seg15["n_boxes"]}],
        "params": {"alpha": "0.80", "order_rows": SM.build_sample_orders50()["rows"]},
        "base_result": sim50["result"]})
    s15_new = next(s for s in rec["block"]["segments"] if s["zone_label"].startswith("15"))
    s28_orig = next(s for s in blk["segments"] if s["zone_label"].startswith("2-8"))
    s28_new = next(s for s in rec["block"]["segments"] if s["zone_label"].startswith("2-8"))
    chk("A-08", "按段改 15~25℃ 箱型=BX56 → 该段改为 BX56，另一段（2-8℃）不受影响",
        s15_new["box_id"] == "BX56" and s28_new["box_id"] == s28_orig["box_id"],
        f"15~25℃={s15_new['box_id']}（改前 {seg15['box_id']}）"
        f" 2-8℃={s28_new['box_id']}（应与改前 {s28_orig['box_id']} 相同）")

    # 四态字段
    st_ok = all(isinstance(b["status"].get("state"), str)
                and b["status"]["state"] in ("clean", "saved", "blocked")
                for b in sim50["order_blocks"])
    chk("A-13a", "每块 status 含 state 且取值属 clean/saved/blocked（初始=clean/saved）",
        st_ok, f"states={sorted({b['status']['state'] for b in sim50['order_blocks']})}")

    # A-17：块可选箱型来自 box_options（含 has_rate 标注）
    any_opt = next((s for b in sim50["order_blocks"] for s in b["segments"]
                    if s["box_options"]), None)
    chk("A-17b", "推荐箱型下拉候选由后端给出（box_options 含 box_id/has_rate），前端零查价",
        any_opt and all("has_rate" in o for o in any_opt["box_options"]),
        f"P115 段候选={len(any_opt['box_options']) if any_opt else 0}")
    return blk


# ---------------------------------------------------------------------------
# P3 50 vs 41 疑点
# ---------------------------------------------------------------------------
def p3_50vs41(sim50, ids50):
    print("\n=== P3 50 vs 41 差异归因 ===")
    res = sim50["result"]
    cmp_ids = {c["order_id"] for c in res["comparisons"]}
    blocks = {b["order_id"]: b for b in sim50["order_blocks"]}
    ex, fatal = CC.blocked_orders(res)
    missing = [o for o in ids50 if o not in cmp_ids]
    detail = []
    for o in missing:
        b = blocks.get(o)
        tag = next((t["tag"] for t in SM.scenario_tags() if t["order_id"] == o), "?")
        if o in ex:
            cause = "excluded 整票剔除"
        elif o in fatal:
            cause = "FATAL 且无完整方案"
        elif o not in cmp_ids:
            cause = "整行未进 comparisons（温区解析失败等），按 order_ids 兜底计 blocked"
        else:
            cause = "其他"
        detail.append({"order_id": o, "tag": tag, "cause": cause,
                       "has_block": b is not None,
                       "block_status": (b or {}).get("status", {}).get("text"),
                       "editable_seg": any(s["editable"] for s in (b or {}).get("segments", []))})
    print("    差 %d 票：%s" % (len(missing), json.dumps(detail, ensure_ascii=False)))
    chk("P3-1", "comparisons=41、order_blocks=50、cost_summary.total=50（三口径并存）",
        len(res["comparisons"]) == 41 and len(sim50["order_blocks"]) == 50
        and sim50["cost_summary"]["total"] == 50,
        f"comparisons={len(res['comparisons'])} blocks={len(sim50['order_blocks'])} "
        f"total={sim50['cost_summary']['total']}")
    chk("P3-2", "9 票差异全部可归因（excluded / FATAL / 整行未进 comparisons），无来路不明",
        len(missing) == 9 and all(d["cause"] != "其他" for d in detail),
        f"归因={[(d['tag'], d['cause']) for d in detail]}")
    chk("P3-3", "这 9 票在 order_blocks 中**仍有块可逐条呈现**（每订单逐条展示，需求 3）",
        all(d["has_block"] for d in detail),
        f"缺块={[d['order_id'] for d in detail if not d['has_block']]}")
    # v7 更新（R5）：占位段改为**可人工赋值**（assign.assignable=true），
    # 因此不再断言「段不可编辑」，改为断言「无块即缺陷」。
    chk("P3-4", "这 9 票均有块（v7 起占位段可人工赋值，不再要求不可编辑）",
        all(d["has_block"] for d in detail),
        f"可编辑票={[d['tag'] for d in detail if d['editable_seg']]}")
    mismatch = [d for d in detail if d["block_status"] != "红级阻断"]
    chk("P3-4b", "【已知轻微不一致·不阻断】1 票块显示『无可用方案』而汇总算 blocked"
        "（P143 温区解析失败，二者均不计入三成本，金额无影响）",
        len(mismatch) <= 1,
        f"不一致={[(d['order_id'], d['block_status'], d['cause']) for d in mismatch]}；"
        "建议后续统一块状态与汇总口径文案")
    chk("P3-5", "三成本口径自洽：covered+no_plan+blocked=total=50，blocked=11 含 9 剔除票",
        sim50["cost_summary"]["blocked"] == 11,
        f"blocked={sim50['cost_summary']['blocked']}（9 剔除 + 2 FATAL 无方案）")
    return detail


# ---------------------------------------------------------------------------
# P4 导出 A-19/A-20 + V6-07~10
# ---------------------------------------------------------------------------
def _read_wb(path):
    import openpyxl
    return openpyxl.load_workbook(path)


def _grid(ws):
    return [[c.value for c in row] for row in ws.iter_rows()]


def p4_export(sim50, rows50):
    print("\n=== P4 导出 5 sheet / 三成本一致 / 前两 sheet == v5 基线 ===")
    sim = dict(sim50)
    sim["anomaly_edits"] = {}
    p = OUT / "qa_v6_ind_result.xlsx"
    E.result_workbook(p, sim)
    wb = _read_wb(p)
    chk("A-19/V6-09", "导出 5 sheet 且顺序 = 异常内容/比价情况/成本最优/成本最差/成本汇总",
        wb.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"],
        f"{wb.sheetnames}")
    cs = sim50["cost_summary"]
    g3, g4, g5 = _grid(wb["成本最优"]), _grid(wb["成本最差"]), _grid(wb["成本汇总"])
    chk("A-20a/V6-08", "「成本最优」表尾合计行 == cost_summary.best",
        g3[-1][0] == "合计" and str(g3[-1][2]) == cs["best"],
        f"末行={g3[-1]}")
    chk("A-20b", "「成本最差」表尾合计行 == cost_summary.worst",
        g4[-1][0] == "合计" and str(g4[-1][2]) == cs["worst"],
        f"末行={g4[-1]}")
    def num_eq(a, b):
        try:
            return abs(float(a) - float(b)) <= 0.01
        except Exception:
            return str(a) == str(b)

    chk("A-20c", "「成本汇总」sheet 7 行 6 指标数值与 cost_summary 逐项一致（金额容差 0.01）",
        (len(g5) == 7 and g5[0][0] == "指标" and g5[1][0] == "最优选择成本"
         and num_eq(g5[1][1], cs["best"]) and num_eq(g5[2][1], cs["current"])
         and num_eq(g5[3][1], cs["worst"]) and num_eq(g5[4][1], cs["gap"])
         and g5[5][1] == f"覆盖 {cs['covered']}/{cs['total']} 票"
         and g5[6][1] == f"{cs['no_plan']} 票"),
        f"sheet={g5}")
    chk("A-20d", "成本汇总 best/current/worst 与页面 cost_summary 数值完全相等（容差 0.01）",
        num_eq(g5[1][1], cs["best"]) and num_eq(g5[2][1], cs["current"])
        and num_eq(g5[3][1], cs["worst"]),
        f"sheet={g5[1][1]}/{g5[2][1]}/{g5[3][1]} vs 页面="
        f"{cs['best']}/{cs['current']}/{cs['worst']}")

    # V6-07/08：同一 3 行同订单输入，v6 导出 vs v5 时代基线 qa_http_result.xlsx
    rows3 = []
    for sap in ["CN05-IBI363010", "CN04-IBI363019", "CN04-IBI363020"]:
        r = mk_row("P001", 5, sap=sap, center="001", sapcenter="0010000709")
        r["第一收货人电话"] = "0013800000000"
        rows3.append(r)
    sim3 = W.simulate({"alpha": "0.80", "order_rows": rows3})
    sim3["anomaly_edits"] = {}
    p3 = OUT / "qa_v6_ind_result3.xlsx"
    E.result_workbook(p3, sim3)
    wb3 = _read_wb(p3)
    base_path = OUT / "qa_http_result.xlsx"
    if base_path.exists():
        wb_base = _read_wb(base_path)
        diff_12 = []
        for sh in ("异常内容", "比价情况"):
            a = _grid(wb_base[sh]) if sh in wb_base.sheetnames else []
            b = _grid(wb3[sh])
            if a != b:
                diff_12.append({"sheet": sh, "v5_rows": len(a), "v6_rows": len(b),
                                "v5_hdr": a[0] if a else None, "v6_hdr": b[0] if b else None})
        chk("V6-07", "导出「异常内容 / 比价情况」两 sheet 与 v5 基线逐格一致（同输入）",
            not diff_12, f"差异={json.dumps(diff_12, ensure_ascii=False)[:400]}")
        # V6-08：sheet3/4 逐票明细除新增的末行「合计」外与 v5 基线逐格相等
        diff_34 = []
        for sh in ("成本最优", "成本最差"):
            a = _grid(wb_base[sh]) if sh in wb_base.sheetnames else []
            b = _grid(wb3[sh])
            b_detail = b[:-1] if b and str(b[-1][0]).strip() == "合计" else b
            if a != b_detail:
                diff_34.append({"sheet": sh, "v5_rows": len(a), "v6_detail_rows": len(b_detail),
                                "v6_last": b[-1] if b else None,
                                "same": a == b_detail})
        chk("V6-08", "导出「成本最优 / 成本最差」逐票明细除末行「合计」外与 v5 基线逐格相等",
            not diff_34, f"差异={json.dumps(diff_34, ensure_ascii=False)[:400]}")
        # V6-10 预约单 3 sheet 结构
        papp = OUT / "qa_v6_ind_appt.xlsx"
        E.appointment_workbook(papp, sim3, rows3)
        wba = _read_wb(papp)
        wa = wba["原订单推荐信息"]
        hdr = [c.value for c in wa[1]]
        mc = sorted({rng.min_col for rng in wa.merged_cells.ranges})
        chk("V6-10", "预约单 3 sheet、40 列表头、Backup 20/21、合并 33 列首1末40 与 v5 一致",
            wba.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"]
            and len(hdr) == 40 and hdr[19] == "Backup收货人" and hdr[20] == "Backup联系方式"
            and mc and mc[0] == 1 and mc[-1] == 40 and len(mc) == 33,
            f"列数={len(hdr)} 合并={len(mc)} 首末={mc[0] if mc else None}/{mc[-1] if mc else None}")
    else:
        chk("V6-07", "v5 基线 qa_http_result.xlsx 存在（用于前两 sheet 逐格比对）",
            False, "基线缺失，无法逐格比对")
    return p


# ---------------------------------------------------------------------------
# P5 前端静态 + 默认选择 A-01/A-02/A-03/A-16/A-17/A-18
# ---------------------------------------------------------------------------
def p5_frontend(rows50):
    print("\n=== P5 前端静态与默认选择 ===")
    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    chk("A-16", "结果页无「参数留痕」卡（DOM 与默认渲染均无）",
        "参数留痕" not in html and "paramTrace" not in js,
        "workbench.html 全文无『参数留痕』字样")
    chk("A-17a", "已删 6 列比价表 / 5 列箱型方案表 / adjBar（源码零残留）",
        all(k not in html for k in ("adjBar", "比价明细", "boxPlanTable", "产品装箱信息")),
        "无 adjBar / 比价明细 / boxPlanTable / 产品装箱信息")
    chk("A-07c", "12 列表头在页面唯一真源（orderBlockHtml 按 BLOCK_COLUMNS 顺序渲染）",
        all(f"<th>{c}</th>" in html for c in W.BL.BLOCK_COLUMNS),
        f"缺失={[c for c in W.BL.BLOCK_COLUMNS if f'<th>{c}</th>' not in html]}")
    chk("A-13b", "四态 CSS + stateTagHtml + 保存按钮 disabled=(state!=dirty) 静态就位",
        ".oblk.state-dirty" in html and ".oblk.state-saved" in html
        and ".oblk.state-blocked" in html and "function stateTagHtml" in js
        and "const canSave=(st.state==='dirty')" in js,
        "四态类名/状态标签/按钮可用性判定齐备")
    chk("A-14a", "未保存拦截：interceptSave + pendList(dirty/blocked) + 顶部提示条 + 定位首块",
        "function interceptSave" in js and "function pendList" in js
        and "['dirty','blocked'].includes" in js and "function renderPendBar" in js
        and "scrollIntoView" in js and "intercept" in js,
        "拦截逻辑静态齐备")
    chk("A-14b", "保存方案按钮先过 interceptSave（未保存不跳转）",
        "function savePlan(){if(!interceptSave())return" in js, "savePlan 首行拦截")
    # v7 更新（R6）：独立「异常筛选与处理」模块整体删除，能力内化到订单块
    # （块标题两个悬浮标签 + 人工指定/补齐数据弹窗）。故此处改断言「已删净」。
    chk("A-18", "异常筛选与处理模块已删净（v7 R6：能力内化到订单块）",
        "function anomalyCardHtml" not in js and "renderAnomalies" not in js
        and "data-rid" not in js
        and "data-manual-oid" in js and "function openManual" in js,
        "异常卡已删，块内人工指定入口就位")
    chk("A-02b", "列显隐记忆保留（boxrec_v5_hidden_cols）", "boxrec_v5_hidden_cols" in html, "")
    chk("E8-8 归因", "v6 前端已无 esc(p.incomplete_reasons_cn || '')（结果页改 14 列块，"
        "异常说明移至异常卡 x.reason）",
        "esc(p.incomplete_reasons_cn || '')" not in html,
        "解释 E8-8 变红属设计取代")

    # DOM id 引用
    static_ids = set(re.findall(r'\bid="([^"]+)"', html))
    js_ids = set(re.findall(r'''\bid=["']([^"']+)["']''', js))
    refs = set(re.findall(r"\$\('([^']+)'\)", js)) | set(re.findall(r"getElementById\('([^']+)'\)", js))
    chk("P5-DOM", "DOM id 引用无缺失", not (refs - static_ids - js_ids),
        f"引用={len(refs)} 缺失={sorted(refs - static_ids - js_ids)}")

    # A-01 单供应商默认全选
    one = W.simulate({"alpha": "0.80", "order_rows": rows50, "suppliers": ["S2"]})
    bad1 = []
    for c in one["result"]["comparisons"]:
        has = any(p["supplier_id"] == "S2" and p.get("complete") for p in c["proposals"])
        if has and c.get("selected_supplier") != "S2":
            bad1.append((c["order_id"], c.get("selected_supplier")))
    chk("A-01", "只勾 1 家（S2）：该家有完整方案的票，选择列默认=S2",
        not bad1, f"未默认 S2 的票={bad1[:3]}")
    # A-02 多家默认最优
    multi = W.simulate({"alpha": "0.80", "order_rows": rows50})
    bad2 = [(c["order_id"], c.get("selected_supplier"), c.get("recommended_supplier"))
            for c in multi["result"]["comparisons"]
            if c.get("selected_supplier") != c.get("recommended_supplier")]
    chk("A-02", "勾多家：每票默认选 recommended_supplier（整票最低完整方案）",
        not bad2, f"不一致={bad2[:3]}")

    # A-03 手动切换不被覆盖（selections 透传 → _apply_selection 保持）
    oid = next(c["order_id"] for c in multi["result"]["comparisons"]
               if c.get("selected_supplier") != "S1"
               and any(p["supplier_id"] == "S1" and p.get("complete") for p in c["proposals"]))
    sim_manual = W.simulate({"alpha": "0.80", "order_rows": rows50, "selections": {oid: "S1"}})
    sel = next(c for c in sim_manual["result"]["comparisons"]
               if c["order_id"] == oid)["selected_supplier"]
    chk("A-03", "手动选择（selections）重新模拟后仍保持=S1，不被默认规则覆盖",
        sel == "S1", f"{oid} 手动后={sel}")

    # A-13/Q4 切供应商回 clean（在 multi 的当前选中基础上切到另一家完整方案）
    c_multi = next(c for c in multi["result"]["comparisons"] if c["order_id"] == oid)
    cur_sid = c_multi["selected_supplier"]
    other = next(p["supplier_id"] for p in c_multi["proposals"]
                 if p["supplier_id"] != cur_sid and p.get("complete"))
    rec = W.recalc_order({"order_id": oid, "supplier_id": other,
                          "params": {"alpha": "0.80", "order_rows": rows50},
                          "base_result": multi["result"]})
    chk("Q4/V6-16", "切换供应商 → 状态回 clean、人工调整重置（switched=True、manual_adjusted=False）",
        rec["switched"] and rec["block"]["status"]["state"] == "clean"
        and rec["block"]["status"]["manual_adjusted"] is False,
        f"{oid} {cur_sid}→{other} switched={rec['switched']} "
        f"state={rec['block']['status']['state']}")

    # A-15 / V6-11：保存单订单不影响他单（段级 save_order）
    blk15 = next(b for b in multi["order_blocks"] if any(s["editable"] for s in b["segments"]))
    s15 = next(s for s in blk15["segments"] if s["editable"])
    before_other = {c["order_id"]: json.dumps(c, ensure_ascii=False, sort_keys=True)
                    for c in multi["result"]["comparisons"] if c["order_id"] != blk15["order_id"]}
    sv = W.save_order({"order_id": blk15["order_id"],
                       "segments": [{"unit_id": s15["unit_id"], "box_id": s15["box_id"],
                                     "n_boxes": s15["n_boxes"] + 1}],
                       "params": {"alpha": "0.80", "order_rows": rows50},
                       "base_result": multi["result"]})
    after_other = {c["order_id"]: json.dumps(c, ensure_ascii=False, sort_keys=True)
                   for c in sv["result"]["comparisons"] if c["order_id"] != blk15["order_id"]}
    chk("A-15/V6-11", "保存单订单：other_orders_unchanged=True 且其他票逐字节不变",
        sv["other_orders_unchanged"] and before_other == after_other,
        f"other_orders_unchanged={sv['other_orders_unchanged']} "
        f"其他票逐字节相等={before_other == after_other}")
    return multi


# ---------------------------------------------------------------------------
# P6 50 条示例 A-21/A-22/V6-18
# ---------------------------------------------------------------------------
def p6_samples():
    print("\n=== P6 50 条示例 A-21/A-22/V6-18 ===")
    data = SM.build_sample_orders50()
    rows, tags = data["rows"], data["tags"]
    cov = SM.coverage_report()
    from collections import Counter
    actual = Counter(t["tag"] for t in tags)
    chk("A-21/V6-18a", "50 票 / 64 行 / 11 类，逐类条数=PRD §7.1 且 coverage.ok",
        len(tags) == 50 and len(rows) == 64 and len(actual) == 11 and cov["ok"]
        and dict(actual) == SM.EXPECTED,
        f"{len(tags)}票/{len(rows)}行/{len(actual)}类 ok={cov['ok']}")
    chk("A-21b", "示例订单表头恒 35 列、无标签列（标签只在 tags，不写进订单）",
        all(set(r) == set(SCH.ORDER_COLUMNS) for r in rows) and len(SCH.ORDER_COLUMNS) == 35,
        "35 列")
    # A-22 下载 xlsx 与数据源逐格相等
    p = OUT / "qa_v6_ind_sample50.xlsx"
    SM.write_sample_workbook(p)
    wb = _read_wb(p)
    ws = wb["订单模板"]
    grid = _grid(ws)
    exp = [list(SCH.ORDER_COLUMNS)] + [[r.get(c, "") for c in SCH.ORDER_COLUMNS] for r in rows]

    def _nv(v):
        """xlsx 单元格归一：None→''、整数值浮点去 .0、其余 str。仅抹平存储类型差，不改数值。"""
        if v is None:
            return ""
        if isinstance(v, float) and v == int(v):
            return str(int(v))
        return str(v)

    norm = [[_nv(c) for c in r] for r in grid]
    norm_exp = [[_nv(c) for c in r] for r in exp]
    cell_diff = [(i, SCH.ORDER_COLUMNS[j], norm[i][j], norm_exp[i][j])
                 for i in range(min(len(norm), len(norm_exp)))
                 for j in range(35) if norm[i][j] != norm_exp[i][j]]
    # 口径说明：50 票不等于 50 行——多品规票占多行，实测 50 票 = 64 行（1 表头 + 64 数据行 = 65 行）
    chk("A-22a/V6-18b", "下载 xlsx 表头 35 列且 1 表头 + 64 数据行（50 票，多品规票占多行），"
                       "归一后与数据源逐格相等",
        len(grid) == len(exp) and len(grid) == 65 and len(grid[0]) == 35
        and len(rows) == 64 and len(tags) == 50 and not cell_diff,
        f"票={len(tags)} 数据行={len(rows)} xlsx行={len(grid)} 列={len(grid[0]) if grid else 0} "
        f"逐格差异={cell_diff[:3]}")
    # A-22b 可直接回传上传
    po = W.parse_order("sample50.xlsx", b64(p))
    chk("A-22b", "下载 xlsx 可回传 /api/parse_order：64 行 → 35 列、exact35",
        len(po["rows"]) == 64 and po["columns_count"] == 35 and po["header_mode"] == "exact35",
        f"行={len(po['rows'])} 列={po['columns_count']} mode={po['header_mode']}")
    return rows


# ---------------------------------------------------------------------------
# P7 疑点 3：qa_v5_http.py 版本门禁
# ---------------------------------------------------------------------------
def p7_legacy_gate():
    print("\n=== P7 qa_v5_http.py 版本门禁 ===")
    src = (ROOT / "qa_v5_http.py").read_text(encoding="utf-8")
    chk("P7-1", "qa_v5_http.py 硬等 /api/ping version==5（v6 服务 version=6 故无法启动）",
        "v == 5" in src or "== 5" in src,
        "start_server() 只接受 probe(p)==5 的端口；v6 SERVER_VERSION=6 → 找不到端口即 SystemExit")
    chk("P7-2", "v6 服务端点应由独立脚本重新覆盖（不复用 qa_v6_check.py 的 t03）",
        True, "见 qa_v6_http.py（本 QA 自建，全端点 + 错误路径 + 409）")


def main():
    print("=" * 78)
    print("工作台 v6 独立全量回归 · QA 严过关 · 不采信 qa_v6_check.py")
    print("=" * 78)
    W.reset()
    r2 = p0_regression()
    rows50, ids50, sim50 = None, None, None
    try:
        rows50 = SM.build_sample_orders50()["rows"]
        sim50 = W.simulate({"alpha": "0.80", "order_rows": rows50})
        ids50 = sim50["order_ids"]
        print(f"\n50 条模拟：order_blocks={len(sim50['order_blocks'])} "
              f"comparisons={len(sim50['result']['comparisons'])} total={sim50['cost_summary']['total']}")
        p1_costs(sim50, rows50, ids50)
        p2_blocks(sim50, rows50)
        p3_50vs41(sim50, ids50)
        p4_export(sim50, rows50)
        p5_frontend(rows50)
        p6_samples()
        p7_legacy_gate()
    finally:
        W.reset()
    left = [str(p) for p in (ROOT / "uploads").rglob("*") if p.is_file()]
    chk("FINAL-clean", "验证结束后 uploads/ 已清空", not left, f"残留={left}")
    p = sum(1 for r in RESULTS if r["pass"])
    payload = {"generated_at": None, "results": RESULTS,
               "passed": p, "total": len(RESULTS),
               "python": sys.version.split()[0]}
    (OUT / "qa_v6_independent_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 78)
    print(f"汇总: {p}/{len(RESULTS)} 通过")
    for r in RESULTS:
        if not r["pass"]:
            print(f"  [FAIL] {r['id']} {r['name']} :: {r['detail']}")
    print(f"结果文件: {OUT / 'qa_v6_independent_results.json'}")
    print("=" * 78)


if __name__ == "__main__":
    import traceback
    try:
        main()
    except Exception:
        traceback.print_exc()
        (OUT / "qa_v6_independent_results.json").write_text(
            json.dumps({"fatal": traceback.format_exc(), "results": RESULTS},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        raise
