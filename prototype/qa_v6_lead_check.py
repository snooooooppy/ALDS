# -*- coding: utf-8 -*-
"""v6 主理人独立复核（QA teammate 因 502 网络故障未能执行时的替代取证）。

注意：本脚本及其结论属于主理人独立复核，**不是 QA 团队正式回归报告**。
运行：python qa_v6_lead_check.py
"""
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request

import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
BASE = "http://127.0.0.1:18765"
R = []


def ck(name, cond, detail=""):
    R.append((name, bool(cond)))
    print(("  [PASS] " if cond else "  [FAIL] ") + name
          + (" :: " + str(detail)[:230] if detail else ""))


def _req(path, body=None, timeout=240):
    if body is None:
        return urllib.request.urlopen(BASE + path, timeout=timeout)
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def jcall(path, body=None, timeout=240):
    return json.load(_req(path, body, timeout))


def status_call(path, body, timeout=240):
    try:
        r = _req(path, body, timeout)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def blob(path, body=None, timeout=240):
    return _req(path, body, timeout).read()


print("=" * 78)
print("v6 主理人独立复核（非 QA 正式报告）")
print("=" * 78)

# ---- T0 冻结区 ----
FREEZE = {
    "volume_sim.py": "c88e5050476d04c0c5a570aa24941f91fab04fa39bce8589e62d52a73325629b",
    "boxrec.py": "bfc1681daa08f57f57e08ab7d4039b45487811aacb6de87bba28d6f370f427dc",
    "run_volume_sim.py": "adb13eafd22d46942b326688712fb795e42c660a589f585fc81a5fd2f322f101",
}
for f, h in FREEZE.items():
    got = hashlib.sha256(open(os.path.join(HERE, f), "rb").read()).hexdigest()
    ck("T0 冻结区字节未改 " + f, got == h, got[:16])
n_data = sum(len(fs) for _, _, fs in os.walk(os.path.join(HERE, "data")))
ck("T0 data/** 文件数 = 22", n_data == 22, n_data)

# ---- T1 服务与自检 ----
ping = jcall("/api/ping")["data"]
ck("T1 /api/ping version=6", ping.get("version") == 6, ping)
sel = jcall("/api/selftest", {})["data"]
ck("T1 三条断言 29/29 35/35 5/5 + Backup 7/7",
   sel["passed"] == 29 and sel["demo"]["passed"] == 35
   and sel["extensibility"]["passed"] == 5 and sel["backup_passed"] == 7,
   (sel["passed"], sel["demo"], sel["extensibility"], sel["backup_passed"]))
ck("T1 快照哈希未变",
   sel["snapshot_sha256"] == "72a9527bc8d83ce5ad61cb0918b16ee215bd9a1f6725e79bf805c68cfef5d730",
   sel["snapshot_sha256"][:16])
ck("T1 selftest 含 v6 分组", isinstance(sel.get("v6"), dict),
   list(sel["v6"].keys()) if isinstance(sel.get("v6"), dict) else sel.get("v6"))

# ---- T2 50 条示例 ----
s50 = jcall("/api/sample_orders_50")["data"]
rows, tags = s50["rows"], s50["tags"]
ck("T2 示例 64 行 x 35 列",
   len(rows) == 64 and all(len(r) == 35 for r in rows),
   (len(rows), len(rows[0]) if rows else 0))
ck("T2 覆盖 11 类场景",
   {t["tag"] for t in tags} == {"S%d" % i for i in range(1, 12)},
   sorted({t["tag"] for t in tags}))
ck("T2 示例标签不污染 35 列",
   all("tag" not in r and "scenario" not in r for r in rows), "")

# ---- T3 全批模拟与三成本 ----
st = jcall("/api/state")["data"]
# v7 更新（R2）：三家示例报价默认隐藏，先走唯一入口「载入示例」再取供应商清单
if not st["suppliers"]:
    jcall("/api/load_example", {})
    st = jcall("/api/state")["data"]
sup = st["suppliers"]
P = {"suppliers": sup, "alpha": "0.80", "default_origin_city": "苏州",
     "order_rows": rows}
sim = jcall("/api/simulate", P)["data"]
res, blocks, cs = sim["result"], sim["order_blocks"], sim["cost_summary"]
ck("T3 order_blocks = 50", len(blocks) == 50, len(blocks))
ck("T3 cost_summary total = 50", cs["total"] == 50, cs["total"])
ck("T3 三成本数值 best/current/worst/gap",
   (cs["best"], cs["current"], cs["worst"], cs["gap"])
   == ("25143.26", "25143.26", "30018.16", "0.00"),
   (cs["best"], cs["current"], cs["worst"], cs["gap"]))
ck("T3 36+3+11 = 50（三分类穷尽）",
   cs["covered"] + cs["no_plan"] + cs["blocked"] == 50,
   (cs["covered"], cs["no_plan"], cs["blocked"]))

# ---- T4 50 vs 41 差异归类 ----
comps = res["comparisons"]
cids = {c["order_id"] for c in comps}
missing = [b for b in blocks if b["order_id"] not in cids]
ck("T4 领域层 comparisons = 41", len(comps) == 41, len(comps))
ck("T4 差 9 票", len(missing) == 9, len(missing))
ck("T4 9 票均为红级阻断/无可用方案且仍可逐条展示",
   all(b["status"]["text"] in ("红级阻断", "无可用方案") and b.get("rows")
       for b in missing),
   [(b["order_id"], b["status"]["text"]) for b in missing])
ck("T4 三成本按 50 票统计（orders 50 条）而非 41",
   len(cs.get("orders", [])) == 50 and cs["total"] == 50,
   len(cs.get("orders", [])))

# ---- T5 默认选择：单家全选 / 多家最优 ----
bad = [c["order_id"] for c in comps
       if c.get("recommended_supplier")
       and c["selected_supplier"] != c["recommended_supplier"]]
ck("T5 多家默认逐票选最优（recommended_supplier）", not bad, bad[:3])
P1 = dict(P)
P1["suppliers"] = ["S1"]
sim1 = jcall("/api/simulate", P1)["data"]
c1 = sim1["result"]["comparisons"]
bad1 = [(c["order_id"], c["selected_supplier"]) for c in c1
        if any(p.get("complete") for p in c["proposals"])
        and c["selected_supplier"] != "S1"]
ck("T5 单家：有方案票默认全选该家", not bad1, bad1[:3])
no_plan1 = [b for b in sim1["order_blocks"]
            if b["status"]["text"] in ("无可用方案", "红级阻断")]
ck("T5 单家：无方案票有明确中文状态（非静默空白）",
   len(no_plan1) >= 3 and all(b["status"]["text"] for b in no_plan1),
   [(b["order_id"], b["status"]["text"]) for b in no_plan1[:5]])

# ---- T6 E6-1 独立验证：改一票后其他票逐字段不变 ----
cand = None
for b in blocks:
    if b["status"]["complete"] and any(s.get("box_id") for s in b["segments"]):
        c = next((x for x in comps if x["order_id"] == b["order_id"]), None)
        if c and len(c["proposals"]) >= 2 and c.get("selected_complete"):
            cand = (b, c)
            break
ck("T6 找到可改且有多家方案的票", cand is not None,
   cand[0]["order_id"] if cand else "")
if cand:
    b0, c0 = cand
    oid = b0["order_id"]
    segs = [{"unit_id": s["unit_id"], "zone_id": s["zone_id"],
             "box_id": s["box_id"], "n_boxes": s["n_boxes"] + 1}
            for s in b0["segments"] if s.get("box_id")]
    sv = jcall("/api/save_order",
               {"order_id": oid, "segments": segs, "params": P,
                "base_result": res})["data"]
    res2 = sv["result"]

    def sig(c):
        return json.dumps(
            [{"sid": p["supplier_id"], "amt": str(p.get("total_amount")),
              "complete": p.get("complete"), "sel": p.get("is_selected")}
             for p in c["proposals"]],
            sort_keys=True, ensure_ascii=False)

    a = {c["order_id"]: sig(c) for c in comps}
    b = {c["order_id"]: sig(c) for c in res2["comparisons"]}
    diff = [k for k in a if k != oid and a[k] != b.get(k)]
    ck("T6 改一票后其他票 proposals 逐字段不变（E6-1 关键）",
       not diff, diff[:5])
    ck("T6 other_orders_unchanged = True",
       sv["other_orders_unchanged"] is True, sv["other_orders_unchanged"])

    # ---- T7 A-06 仅改箱数也要重算该票全部完整方案 ----
    before = {p["supplier_id"]: str(p["total_amount"])
              for p in c0["proposals"] if p.get("complete")}
    after_c = next(x for x in res2["comparisons"] if x["order_id"] == oid)
    after = {p["supplier_id"]: str(p["total_amount"])
             for p in after_c["proposals"] if p.get("complete")}
    changed = [k for k in before if before[k] != after.get(k)]
    ck("T7 仅改箱数：多家完整方案金额均被重算（非只改当前方案）",
       len(changed) >= 2 and len(before) >= 2,
       {"before": before, "after": after, "changed": changed})
    o_cs = next((o for o in sv["cost_summary"]["orders"]
                 if o["order_id"] == oid), {})
    from decimal import Decimal
    nums = [Decimal(v) for v in after.values()
            if v not in (None, "", "None")]
    dropped = [k for k, v in after.items() if v in (None, "", "None")]
    if nums:
        ck("T7 该票 best/worst = 重算后可行方案 min/max（剔除方案不计入）",
           o_cs.get("best") == str(min(nums))
           and o_cs.get("worst") == str(max(nums))
           and o_cs.get("n_complete") == len(nums),
           {"cs": (o_cs.get("best"), o_cs.get("worst"),
                   o_cs.get("n_complete")),
            "after": after, "dropped": dropped})
    ck("T7 无该箱型的供应商被剔除且金额置空（非静默沿用旧值）",
       len(dropped) >= 1, dropped)

    # ---- T15 切供应商全态归 clean ----
    cur = c0["selected_supplier"]
    other = next((p["supplier_id"] for p in c0["proposals"]
                  if p["supplier_id"] != cur), None)
    if other:
        rj = jcall("/api/recalc_order",
                   {"order_id": oid, "supplier_id": other, "params": P,
                    "base_result": res})["data"]
        ck("T15 切供应商 switched=True 且状态回 clean",
           rj["switched"] is True
           and rj["block"]["status"]["state"] == "clean",
           (rj["switched"], rj["block"]["status"]["state"]))

# ---- T8 无报价箱型拒绝落值（422 + 零写入）----
s2b = next((b for b in blocks if b["supplier_id"] == "S2"
            and b["status"]["complete"]
            and any(s.get("box_id") for s in b["segments"])), None)
if s2b:
    segs_bad = [{"unit_id": s["unit_id"], "zone_id": s["zone_id"],
                 "box_id": "BX290", "n_boxes": s["n_boxes"]}
                for s in s2b["segments"] if s.get("box_id")]
    code, data = status_call("/api/recalc_order",
                             {"order_id": s2b["order_id"],
                              "segments": segs_bad, "params": P,
                              "base_result": res})
    txt = data.decode("utf-8", "replace")
    ck("T8 无报价箱型返回 422 NO_RATE_FOR_BOX",
       code == 422 and "NO_RATE_FOR_BOX" in txt, (code, txt[:180]))
    ck("T8 失败响应不含被写入的 result/block（零写入）",
       '"result"' not in txt and '"block"' not in txt, txt[:180])

    # ---- T9 非法箱数 ----
    segs_zero = [{"unit_id": s["unit_id"], "zone_id": s["zone_id"],
                  "box_id": s["box_id"], "n_boxes": 0}
                 for s in s2b["segments"] if s.get("box_id")]
    code0, data0 = status_call("/api/recalc_order",
                               {"order_id": s2b["order_id"],
                                "segments": segs_zero, "params": P,
                                "base_result": res})
    ck("T9 箱数 0 返回 400 N_BOXES_INVALID",
       code0 == 400 and "N_BOXES_INVALID" in data0.decode("utf-8", "replace"),
       (code0, data0.decode("utf-8", "replace")[:160]))

# ---- T10 篡改汇总 409 阻断 ----
bad_body = {"kind": "result", "params": P, "order_rows": rows,
            "anomaly_edits": {}, "order_segments": {},
            "cost_summary": dict(cs, best="1.00")}
code, data = status_call("/api/export", bad_body)
ck("T10 前端汇总与服务端不一致 → 409 阻断",
   code == 409 and b"COST_SUMMARY" in data,
   (code, data.decode("utf-8", "replace")[:160]))

# ---- T11 导出 5 sheet 实读 xlsx ----
ok_body = {"kind": "result", "params": P, "order_rows": rows,
           "anomaly_edits": {}, "order_segments": {}, "cost_summary": cs}
x = blob("/api/export", ok_body)
wb = openpyxl.load_workbook(io.BytesIO(x), data_only=True)
ck("T11 模拟结果 5 sheet 顺序",
   wb.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"],
   wb.sheetnames)
ws5 = wb["成本汇总"]
vals = [[c.value for c in row] for row in ws5.iter_rows()]
ck("T11 sheet5 第 2 列表头「金额（元）／票数」",
   vals[0][1] == "金额（元）／票数", vals[0])
m = {r[0]: r[1] for r in vals[1:] if r[0]}
ck("T11 sheet5 三成本 = 页面 cost_summary",
   (m.get("最优选择成本"), m.get("当前方案成本"), m.get("最差选择成本"))
   == (float(cs["best"]), float(cs["current"]), float(cs["worst"])), m)
last3 = [c.value for c in wb["成本最优"][wb["成本最优"].max_row]]
last4 = [c.value for c in wb["成本最差"][wb["成本最差"].max_row]]
ck("T11 sheet3/4 合计取 summary 而非明细求和",
   abs(float(last3[2]) - float(cs["best"])) < 0.01
   and abs(float(last4[2]) - float(cs["worst"])) < 0.01,
   (last3, last4))
appt = blob("/api/export", dict(ok_body, kind="appointment"))
wba = openpyxl.load_workbook(io.BytesIO(appt), data_only=True)
ck("T11 预约单仍 3 sheet", len(wba.sheetnames) == 3, wba.sheetnames)
ck("T11 预约单首表 40 列（35 原始 + 5 扩展）",
   wba[wba.sheetnames[0]].max_column == 40,
   wba[wba.sheetnames[0]].max_column)

# ---- T12 50 条下载 xlsx → 回传上传闭环 ----
x50 = blob("/api/template?kind=lines_sample50")
wb50 = openpyxl.load_workbook(io.BytesIO(x50), data_only=True)
ws = wb50.active
ck("T12 下载模板 64 数据行 x 35 列",
   ws.max_row == 65 and ws.max_column == 35, (ws.max_row, ws.max_column))
hdr = [c.value for c in ws[1]]
import v5_schema as S
ck("T12 表头严格 == ORDER_COLUMNS 35 列", hdr == list(S.ORDER_COLUMNS), hdr[:3])
back = [dict(zip(hdr, [c.value for c in row]))
        for row in ws.iter_rows(min_row=2)]
sim_back = jcall("/api/simulate", dict(P, order_rows=back))["data"]
ck("T12 回传后仍 50 票且三成本逐字段相同",
   len(sim_back["order_blocks"]) == 50
   and sim_back["cost_summary"]["best"] == cs["best"]
   and sim_back["cost_summary"]["worst"] == cs["worst"],
   (len(sim_back["order_blocks"]), sim_back["cost_summary"]["best"]))

# ---- T13 静态：旧模块无残留 / 新机制齐备 ----
html = open(os.path.join(HERE, "workbench.html"), encoding="utf-8").read()
for bad in ["参数留痕", "boxPlanTable", "adjBar", "packing()"]:
    ck("T13 结果页无残留 " + bad, bad not in html, "")
for good in ["clean", "dirty", "saved", "blocked", "S.recalcSeq",
             "成本汇总", "savePlan", "row_span", "data-load-example"]:  # v7：R1 合并为唯一「载入示例」
    ck("T13 结果页含 " + good, good in html, "")
import workbench_blocks as BB
ck("T13 BLOCK_COLUMNS 恰 12 列（v7 R4）", len(BB.BLOCK_COLUMNS) == 12, BB.BLOCK_COLUMNS)

# ---- T14 多温区段合并跨度 ----
multi = [b for b in blocks if len(b["segments"]) >= 2]
ck("T14 存在多温区段票", len(multi) > 0, len(multi))
if multi:
    b = multi[0]
    ck("T14 段 row_span 覆盖该票全部品规行",
       sum(s["row_span"] for s in b["segments"]) == len(b["rows"]),
       (b["order_id"], [s["row_span"] for s in b["segments"]], len(b["rows"])))

p = sum(1 for _, ok in R if ok)
t = len(R)
print("=" * 78)
print("汇总: %d/%d 通过" % (p, t))
print("=" * 78)
sys.exit(0 if p == t else 1)
