# -*- coding: utf-8 -*-
"""QA v7 独立探测脚本（自写，**不复用**开发侧 qa_v7_check / qa_v7_http / qa_v7_front 的断言）。

用途：对「箱型推荐工作台 v7」的 8 条需求做第三方独立验证。所有结论只来自
本脚本自己发起的 HTTP 请求、自己读的源码文本、自己解包的 xlsx。

用法::

    python qa_v7_indep_http.py            # 全跑，末尾打印汇总

产物：``output/qa_v7_indep_http.json``（逐条结论 + 实测数字，可复核）。
"""
from __future__ import annotations

import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from decimal import Decimal
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)

BASE = ""
REC = []


def chk(cid, need, cond, detail=""):
    """记录一条独立断言。``need`` 是需求号（R1..R8 / ZR 零回归）。"""
    ok = bool(cond)
    REC.append({"id": cid, "need": need, "pass": ok, "detail": str(detail)})
    print(f"  [{'PASS' if ok else 'FAIL'}] {cid} ({need}) :: {detail}")
    return ok


def info(cid, need, detail):
    REC.append({"id": cid, "need": need, "pass": None, "detail": str(detail)})
    print(f"  [INFO] {cid} ({need}) :: {detail}")


# ---------------------------------------------------------------- HTTP 基元
def _req(path, body=None, raw=False, timeout=300):
    url = BASE + path
    if body is None:
        rq = urllib.request.Request(url, method="GET")
    else:
        rq = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as resp:
            payload = resp.read()
            if raw:
                return resp.status, payload
            return resp.status, json.loads(payload.decode("utf-8"))
    except urllib.error.HTTPError as e:
        payload = e.read()
        if raw:
            return e.code, payload
        try:
            return e.code, json.loads(payload.decode("utf-8"))
        except Exception:
            return e.code, {"ok": False, "error": payload.decode("utf-8", "replace")}


def get(path):
    return _req(path)


def post(path, body):
    return _req(path, body)


def _live_ports():
    out = set()
    for p in range(18765, 18785):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{p}/api/ping", timeout=0.7) as r:
                if r.status == 200:
                    out.add(p)
        except Exception:
            continue
    return out


def start_server():
    """自起全新进程（保证测的是当前磁盘上的最新代码，且示例态是干净的）。"""
    global BASE
    before = _live_ports()
    log = open(OUT / "qa_v7_indep_server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "workbench.py", "--no-browser"],
                            stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    for _ in range(120):
        for p in range(18765, 18785):
            if p in before:
                continue
            try:
                with urllib.request.urlopen(
                        f"http://127.0.0.1:{p}/api/ping", timeout=1.5) as r:
                    j = json.loads(r.read().decode("utf-8"))
                if j.get("ok"):
                    BASE = f"http://127.0.0.1:{p}"
                    print(f"已自起全新服务进程：{BASE}（起前占用端口 {sorted(before)}）")
                    return proc, p
            except Exception:
                continue
        time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("服务未能启动，见 output/qa_v7_indep_server.log")


def stop_server(proc):
    try:
        proc.terminate()
        proc.wait(timeout=8)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------- 通用工具
def order_rows_from(j):
    rows = j.get("data", {}).get("rows") if isinstance(j, dict) else None
    return rows or []


def params_for(rows, suppliers, alpha="0.80", origin="苏州"):
    return {"suppliers": list(suppliers), "default_origin_city": origin,
            "alpha": alpha, "order_rows": rows}


def sim_direct(rows, suppliers, **extra):
    body = params_for(rows, suppliers)
    body.update(extra)
    st, j = post("/api/simulate", body)
    if not j.get("ok"):
        return st, j, None
    return st, j, j["data"]


def find_oid(order_ids, prefix):
    for oid in order_ids:
        if str(oid).startswith(prefix + "|"):
            return oid
    return ""


def block_of(sim, oid):
    for b in sim.get("order_blocks") or []:
        if b.get("order_id") == oid:
            return b
    return None


def pick_box_with_rate(block, zone_id):
    """从后端下发的候选里挑一个 has_rate=True 的箱型（前端也是这么用的）。"""
    a = block.get("assign") or {}
    for o in (a.get("box_by_zone") or {}).get(zone_id) or []:
        if o.get("has_rate"):
            return o
    for s in block.get("segments") or []:
        if s.get("zone_id") == zone_id:
            for o in s.get("box_options") or []:
                if o.get("has_rate"):
                    return o
    return None


def html_text():
    return (ROOT / "workbench.html").read_text(encoding="utf-8")


def js_count(text, pattern):
    return len(re.findall(pattern, text))


# ---------------------------------------------------------------- 探测组
def q01_fresh_state():
    """R1/R2：全新进程 = 无供应商、无示例、quote_source=none。"""
    st, j = get("/api/state")
    d = j.get("data") or {}
    chk("q01-01", "R2", st == 200 and j.get("ok"), f"HTTP {st}")
    chk("q01-02", "R2", d.get("suppliers") == [], f"suppliers={d.get('suppliers')}")
    chk("q01-03", "R2", d.get("example_loaded") is False,
        f"example_loaded={d.get('example_loaded')}")
    chk("q01-04", "R2", d.get("quote_source") == "none",
        f"quote_source={d.get('quote_source')}")
    qfiles = ((d.get("datasets") or {}).get("quotes") or {}).get("files") or []
    chk("q01-05", "R2", qfiles == [], f"state.datasets.quotes.files={len(qfiles)} 个")
    chk("q01-06", "R2", d.get("defaults", {}).get("default_origin_city") == "苏州",
        f"defaults={d.get('defaults')}")
    return d


def q02_page_source():
    """R1/R3/R4/R5/R6/R7：前端源码静态取证。"""
    h = html_text()
    chk("q02-01", "R1", "data-sample50" not in h and "下载 50 条" not in h,
        "页面无 data-sample50 / 无「下载 50 条」")
    chk("q02-02", "R1", h.count("data-load-example") >= 1,
        f"「载入示例」入口 {h.count('data-load-example')} 处")
    n_schedule = js_count(h, r"\bschedule\s*\(")
    chk("q02-03", "R3", n_schedule == 0, f"schedule( 出现 {n_schedule} 次")
    chk("q02-04", "R3", "markStale" in h, f"markStale 出现 {h.count('markStale')} 次")
    chk("q02-05", "R3", js_count(h, r"320") == 0, "无 320ms 防抖残留")
    # R4
    chk("q02-06", "R4", "<colgroup>" in h or "colgroup" in h,
        f"colgroup 出现 {h.count('colgroup')} 次")
    chk("q02-07", "R4", "table-layout:fixed" in h, "table-layout:fixed 存在")
    chk("q02-08", "R4", "方案编号" not in h.split("function orderBlockHtml")[1].split("function replaceBlock")[0],
        "订单块渲染段内无「方案编号」")
    chk("q02-09", "R4", "中心编号" not in h.split("function orderBlockHtml")[1].split("function replaceBlock")[0],
        "订单块渲染段内无「中心编号」")
    th = re.search(r"const thead='(.*?)';", h)
    ths = re.findall(r"<th>(.*?)</th>", th.group(1)) if th else []
    chk("q02-10", "R4", ths == ["选择", "供应商", "申请人", "SAP编码", "药品名称", "温区",
                                "数量", "状态", "推荐箱型", "箱数", "单箱金额", "整票金额"],
        f"表头 {len(ths)} 列：{ths}")
    # R5
    chk("q02-11", "R5", "setTimeout(()=>showTip(a),500)" in h.replace(" ", ""),
        "hover 0.5s 定时器存在")
    chk("q02-12", "R5", "异常说明" in h and "修改意见" in h, "两个异常标签文案存在")
    chk("q02-13", "R5", "data-tip=\"anomaly\"" in h and "data-tip=\"advice\"" in h,
        "两个标签均带 data-tip 悬停内容")
    # R6
    chk("q02-14", "R6", "异常筛选" not in h and "异常处理" not in h,
        "页面无「异常筛选」「异常处理」字样")
    # R7
    chk("q02-15", "R7", "Promise.all" not in h, "批量无 Promise.all（串行）")
    m = re.search(r"for\(const oid of oids\)\{(.*?)\n\}", h, re.S)
    chk("q02-16", "R7", bool(m) and "await" in (m.group(1) if m else ""),
        "批量循环体内有 await（逐票串行）")
    chk("q02-17", "R7", "data-pick-oid" in h and "批量保存" in h,
        "块级勾选框 + 批量保存按钮存在")
    # R8
    m_cost = re.search(r"最优/最差按([^（<]*)", h)
    info("q02-18a", "R8", f"成本卡口径文案原文 = 「最优/最差按{m_cost.group(1) if m_cost else '?'}」"
                          "（PRD 写「全部有报价供应商」，页面写「全部可见供应商」）")
    # D-03 已修（2026-12-08）：本条由「指证缺陷」改为「守护修复」——必须不再出现旧写法
    n_allsel = js_count(h, r"S\.selected=\[\.\.\.S\.state\.suppliers\]")
    n_empty = js_count(h, r"S\.selected=\[\];")
    chk("q02-19", "R2", n_allsel == 0 and n_empty >= 1,
        f"载入示例后默认不勾选（S.selected=[...S.state.suppliers] 命中 {n_allsel} 处，"
        f"S.selected=[]; 命中 {n_empty} 处）→ PRD §5.2 已对齐")
    chk("q02-20", "R2", "'btnRun').disabled=true" in h,
        "无可见报价时「运行分配模拟」被禁用（A-03 守护）")
    chk("q02-18", "R8", "不随页面勾选变化" in h and
        ("全部可见供应商" in h or "全部有报价供应商" in h or "所有有报价供应商" in h),
        "成本卡写明最优/最差按全部供应商、且不随勾选变化")
    return h


def q03_load_example():
    """R1：一次载入 50 票 / 64 行 + 3 家报价，且不自动出方案。"""
    st, j = post("/api/load_example", {})
    d = j.get("data") or {}
    rows = d.get("rows") or []
    chk("q03-01", "R1", st == 200 and j.get("ok"), f"HTTP {st}")
    chk("q03-02", "R1", len(rows) == 64, f"rows={len(rows)} 行")
    oids = []
    for r in rows:
        k = "|".join(str(r.get(c, "") or "").strip() for c in
                     ("方案编号", "中心编号（如：01， 02）", "收货中心SAP编号"))
        if k not in oids:
            oids.append(k)
    chk("q03-03", "R1", len(oids) == 50, f"唯一订单号 {len(oids)} 票")
    stj = (d.get("state") or {})
    chk("q03-04", "R1", stj.get("suppliers") == ["S1", "S2", "S3"],
        f"载入后 suppliers={stj.get('suppliers')}")
    chk("q03-05", "R1", stj.get("example_loaded") is True and
        stj.get("quote_source") == "example",
        f"example_loaded={stj.get('example_loaded')} quote_source={stj.get('quote_source')}")
    chk("q03-06", "R1", "cost_summary" not in d and "result" not in d,
        "载入示例响应不含 result / cost_summary（未自动跑模拟）")
    chk("q03-07", "R1", bool(d.get("supplier_names")), f"supplier_names={d.get('supplier_names')}")
    return rows, oids


def q04_clear_supplier(rows):
    """R2：逐个清除 + 再载入恢复 + 全清后拦截运行。"""
    st, j = post("/api/clear_supplier", {"supplier_id": "S1"})
    d = j.get("data") or {}
    chk("q04-01", "R2", st == 200 and j.get("ok"), f"清除 S1 HTTP {st}")
    chk("q04-02", "R2", (d.get("state") or {}).get("suppliers") == ["S2", "S3"],
        f"清除后 suppliers={(d.get('state') or {}).get('suppliers')}")
    chk("q04-03", "R2", (d.get("state") or {}).get("example_excluded"),
        f"example_excluded={(d.get('state') or {}).get('example_excluded')}")
    st, j = post("/api/clear_supplier", {"supplier_id": "S2"})
    chk("q04-04", "R2", ((j.get("data") or {}).get("state") or {}).get("suppliers") == ["S3"],
        f"再清 S2 → {((j.get('data') or {}).get('state') or {}).get('suppliers')}")
    st, j = post("/api/clear_supplier", {"supplier_id": "S3"})
    chk("q04-05", "R2", ((j.get("data") or {}).get("state") or {}).get("suppliers") == [],
        f"三家全清 → {((j.get('data') or {}).get('state') or {}).get('suppliers')}")
    st, j = post("/api/simulate", params_for(rows, []))
    chk("q04-06", "R2", st >= 400 and not j.get("ok"),
        f"全清后运行被拦截：HTTP {st} / {j.get('error')}")
    st, j = post("/api/load_example", {})
    chk("q04-07", "R2", ((j.get("data") or {}).get("state") or {}).get("suppliers") ==
        ["S1", "S2", "S3"],
        f"再载入恢复 → {((j.get('data') or {}).get('state') or {}).get('suppliers')}")
    chk("q04-08", "R2", ((j.get("data") or {}).get("state") or {}).get("example_excluded") == [],
        f"恢复后 excluded={((j.get('data') or {}).get('state') or {}).get('example_excluded')}")
    return order_rows_from(j) or rows


def q05_blocks_and_columns(rows, oids):
    """R4：12 列定义 + 合并跨度自校验（后端装配层）。"""
    import workbench_blocks as BL
    chk("q05-01", "R4", BL.BLOCK_COLUMNS == ["选择", "供应商", "申请人", "SAP编码", "药品名称",
                                              "温区", "数量", "状态", "推荐箱型", "箱数",
                                              "单箱金额", "整票金额"],
        f"BLOCK_COLUMNS={BL.BLOCK_COLUMNS}")
    chk("q05-02", "R4", sum(BL.COLUMN_WIDTHS) == 1008,
        f"COLUMN_WIDTHS 合计 {sum(BL.COLUMN_WIDTHS)}px = {BL.COLUMN_WIDTHS}")
    chk("q05-03", "R4", tuple(BL.ROWSPAN_KEYS) == ("AC", "H", "L"),
        f"ROWSPAN_KEYS={BL.ROWSPAN_KEYS}")
    st, j, sim = sim_direct(rows, ["S1", "S2", "S3"])
    chk("q05-04", "R4", sim is not None, f"simulate HTTP {st}")
    if not sim:
        return None
    blocks = sim.get("order_blocks") or []
    chk("q05-05", "R4", len(blocks) == 50, f"order_blocks={len(blocks)} 个")
    bad_span, bad_key, multi = [], [], 0
    for b in blocks:
        n = len(b.get("rows") or [])
        rs = b.get("rowspan") or {}
        if sorted(rs) != ["AC", "H", "L"] or any(v != n for v in rs.values()):
            bad_key.append((b["order_id"], rs, n))
        seg_sum = sum(int(s.get("row_span") or 0) for s in (b.get("segments") or []))
        if seg_sum != n:
            bad_span.append((b["order_id"], seg_sum, n))
        if n > 1:
            multi += 1
    chk("q05-06", "R4", not bad_key, f"rowspan 键/值全为 {{AC,H,L}} 且等于行数；异常 {bad_key[:2]}")
    chk("q05-07", "R4", not bad_span,
        f"段 row_span 合计 == 行数（{multi} 个多行块）；异常 {bad_span[:2]}")
    return sim


def q06_r8_scopes(rows, sim_all):
    """R8：best/worst 不随勾选变化，current 随之变化。"""
    res = {}
    for sup in (["S1"], ["S2"], ["S3"], ["S2", "S3"], ["S1", "S2"],
                ["S1", "S2", "S3"]):
        st, j, sim = sim_direct(rows, sup)
        if not sim:
            chk(f"q06-{'-'.join(sup)}", "R8", False, f"simulate 失败 HTTP {st} {j.get('error')}")
            continue
        cs = sim["cost_summary"]
        res["+".join(sup)] = cs
        chk(f"q06-{'+'.join(sup)}", "R8", True,
            f"best={cs['best']} current={cs['current']} worst={cs['worst']} "
            f"gap={cs['gap']} covered={cs['covered']}/{cs['total']} "
            f"no_plan={cs['no_plan']} blocked={cs['blocked']}")
    bests = {k: v["best"] for k, v in res.items()}
    worsts = {k: v["worst"] for k, v in res.items()}
    currs = {k: v["current"] for k, v in res.items()}
    chk("q06-01", "R8", len(set(bests.values())) == 1,
        f"四组勾选 best 必须一字不变 → {bests}")
    chk("q06-02", "R8", len(set(worsts.values())) == 1,
        f"四组勾选 worst 必须一字不变 → {worsts}")
    chk("q06-03", "R8", len(set(currs.values())) > 1,
        f"current 随勾选变化 → {currs}")
    allc = res.get("S1+S2+S3") or {}
    chk("q06-04", "R8", allc and allc.get("current") == allc.get("best") and allc.get("gap") == "0.00",
        f"三家全勾默认推荐时 current == best 且 gap=0 → "
        f"{allc.get('current')} / {allc.get('best')} / gap={allc.get('gap')}")
    for k, v in res.items():
        chk(f"q06-id-{k}", "R8",
            int(v["covered"]) + int(v["no_plan"]) + int(v["blocked"]) == int(v["total"]) == 50,
            f"{k}: covered({v['covered']})+no_plan({v['no_plan']})+blocked({v['blocked']})"
            f"==total({v['total']})")
    # 参考值比对（只在有偏差时提示，不作为唯一判据）
    info("q06-ref", "R8", f"任务书参考值 best=25143.26/worst=30018.16，本次实测 best={allc.get('best')}"
                          f"/worst={allc.get('worst')}")
    # 落盘：node 端用页面自己的 costCard()/summary 规则复核「不可比」文案
    (OUT / "qa_v7_indep_costs.json").write_text(
        json.dumps(res, ensure_ascii=False), encoding="utf-8")
    # ---- 若 best/worst 随勾选变化，做归因：多出来的「红级阻断」票带走了多少最优/最差 -----
    if len(set(bests.values())) > 1 and sim_all:
        base_by = {o["order_id"]: o for o in sim_all["cost_summary"]["orders"]}
        base_blocked = {o["order_id"] for o in sim_all["cost_summary"]["orders"]
                        if not o.get("included") and o.get("reason_cn") == "红级阻断"}
        for k, v in res.items():
            if v["best"] == allc.get("best"):
                continue
            extra = [o["order_id"] for o in v["orders"]
                     if not o.get("included") and o.get("reason_cn") == "红级阻断"
                     and o["order_id"] not in base_blocked]
            drop_b = sum(Decimal(str(base_by[x]["best"])) for x in extra if base_by.get(x, {}).get("best"))
            drop_w = sum(Decimal(str(base_by[x]["worst"])) for x in extra if base_by.get(x, {}).get("worst"))
            gap_b = Decimal(str(allc["best"])) - Decimal(str(v["best"]))
            gap_w = Decimal(str(allc["worst"])) - Decimal(str(v["worst"]))
            chk(f"q06-cause-{k}", "R8", drop_b == gap_b and drop_w == gap_w,
                f"{k} 多判红级 {len(extra)} 票 {[x.split('|')[0] for x in extra]}；"
                f"这些票在全集的最优/最差合计 {drop_b}/{drop_w} 恰好等于 best 降幅 {gap_b}"
                f"/worst 降幅 {gap_w} → 归因为「红级集合被当前勾选结果的 FATAL 并集污染」")
    return res


def default_supplier(block):
    """弹窗里的默认供应商（前端 ``#mSup`` 的默认项 = ``assign.default_supplier``）。"""
    a = block.get("assign") or {}
    return str(a.get("default_supplier") or (a.get("suppliers") or [""])[0] or "")


def q07_A_manual(rows, oids, sim_all):
    """R5 A 档：有报价票人工指定箱型箱数 → 按真实报价计费。"""
    oid = find_oid(oids, "P132")
    b = block_of(sim_all, oid)
    chk("q07-01", "R5", bool(b), f"P132 块存在 order_id={oid}")
    if not b:
        return None
    a = b.get("assign") or {}
    info("q07-info", "R5",
         f"P132 原状态={b['status']['text']} 原整票金额={b['total_amount']} "
         f"assign.mode={a.get('mode')} requires_price={a.get('requires_price')}")
    seg = next((s for s in (b.get("segments") or []) if s.get("zone_id")), None)
    zone = seg.get("zone_id") if seg else ""
    box = pick_box_with_rate(b, zone)
    chk("q07-02", "R5", bool(zone and box), f"候选温区={zone} 有报价箱型={box and box.get('box_id')}")
    if not (zone and box):
        return None
    # 用与该票当前不同的箱数，保证金额确实按真实报价重新算
    old_n = int(seg.get("n_boxes") or 1)
    new_n = old_n + 1
    body = {"order_id": oid,
            "params": params_for(rows, ["S1", "S2", "S3"]),
            "base_result": sim_all["result"],
            "manual": {"segments": [{"zone_id": zone, "box_id": box["box_id"],
                                     "n_boxes": new_n}],
                       "supplier_id": default_supplier(b),
                       "order_fields": {}, "missing_fields": []}}
    st, j = post("/api/recalc_order", body)
    d = j.get("data") or {}
    chk("q07-03", "R5", st == 200 and j.get("ok"), f"recalc HTTP {st} {j.get('error')}")
    if not d:
        return None
    amt = Decimal(str(d.get("total_amount") or "0"))
    # 独立证伪方式：同一箱型分别 1 箱 / N 箱各保存一次，金额必须严格线性（= n × 真实单箱报价）
    st1, j1 = post("/api/recalc_order", {
        "order_id": oid, "params": params_for(rows, ["S1", "S2", "S3"]),
        "base_result": sim_all["result"],
        "manual": {"segments": [{"zone_id": zone, "box_id": box["box_id"], "n_boxes": 1}],
                   "supplier_id": default_supplier(b), "order_fields": {},
                   "missing_fields": []}})
    one = Decimal(str((j1.get("data") or {}).get("total_amount") or "0"))
    chk("q07-04", "R5", one > 0 and (one * new_n).quantize(Decimal("0.01")) == amt,
        f"1 箱 = {one}，{new_n} 箱 = {amt}（严格 {new_n} 倍 → 按真实报价线性计费）")
    mq = d.get("manual_quote") or {}
    chk("q07-05", "R5", bool(d.get("released")) and mq.get("source") == "人工指定",
        f"released={d.get('released')} source={mq.get('source')}")
    chk("q07-06", "R5", ((d.get("block") or {}).get("status") or {}).get("text") == "人工指定·已计入",
        f"保存后状态={(d.get('block') or {}).get('status')}")
    chk("q07-07", "R5", d.get("other_orders_unchanged") is True,
        f"other_orders_unchanged={d.get('other_orders_unchanged')}")
    # 落盘真实响应块：node 端再用页面自身的 headTagsHtml 复核「标签是否消失」
    (OUT / "qa_v7_indep_released_block.json").write_text(
        json.dumps({"order_id": oid,
                    "status": (d.get("block") or {}).get("status"),
                    "anomaly": (d.get("block") or {}).get("anomaly"),
                    "assign_mode": ((d.get("block") or {}).get("assign") or {}).get("mode"),
                    "total_amount": d.get("total_amount")},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    cs = d.get("cost_summary") or {}
    info("q07-info2", "R5",
         f"人工后 covered={cs.get('covered')}/{cs.get('total')} no_plan={cs.get('no_plan')} "
         f"blocked={cs.get('blocked')} manual_released={cs.get('manual_released')} "
         f"current={cs.get('current')} best={cs.get('best')} worst={cs.get('worst')}")
    return {"oid": oid, "amount": str(amt), "resp": d}


def q08_B_manual(rows, sim_all, oids):
    """R5 B 档：缺报价票先拦空单价，填单价后 单价×箱数 计费。"""
    oid = find_oid(oids, "P140")
    b = block_of(sim_all, oid)
    chk("q08-01", "R5", bool(b), f"P140 块存在 order_id={oid}")
    if not b:
        return None
    a = b.get("assign") or {}
    mf = [x.get("field") for x in (a.get("missing_fields") or [])]
    chk("q08-02", "R5", a.get("mode") == "missing_data" and bool(mf),
        f"P140 assign.mode={a.get('mode')} missing_fields={mf}")
    seg = next((s for s in (b.get("segments") or []) if s.get("zone_id")), None)
    zone = seg.get("zone_id") if seg else ""
    box = pick_box_with_rate(b, zone) or next(
        (o for o in (a.get("box_by_zone") or {}).get(zone) or []), None)
    chk("q08-03", "R5", bool(zone and box), f"温区={zone} 箱型={box and box.get('box_id')}")
    if not (zone and box):
        return None
    base = {"order_id": oid,
            "params": params_for(rows, ["S1", "S2", "S3"]),
            "base_result": sim_all["result"]}
    # (1) 不填单价 → 必须被拦截
    b1 = dict(base, manual={"segments": [{"zone_id": zone, "box_id": box["box_id"], "n_boxes": 3}],
                            "supplier_id": default_supplier(b),
                            "order_fields": {"医院所在城市": "苏州市"},
                            "missing_fields": [{"field": "单价（元/箱）"}]})
    st1, j1 = post("/api/save_order", b1)
    chk("q08-04", "R5", st1 >= 400 and not j1.get("ok"),
        f"空单价保存被拦截：HTTP {st1} code={j1.get('code')} err={j1.get('error')}")
    chk("q08-05", "R5", (j1.get("code") or "") in
        ("NO_RATE_FOR_BOX", "MANUAL_UNIT_PRICE_INVALID"), f"拒绝码={j1.get('code')}")
    # (2) 填 500 元/箱 × 3 箱 = 1500
    b2 = dict(base, manual={"segments": [{"zone_id": zone, "box_id": box["box_id"],
                                          "n_boxes": 3, "unit_price": "500"}],
                            "supplier_id": default_supplier(b),
                            "order_fields": {"医院所在城市": "苏州市"},
                            "missing_fields": [{"field": "单价（元/箱）"}]})
    st2, j2 = post("/api/save_order", b2)
    d2 = j2.get("data") or {}
    chk("q08-06", "R5", st2 == 200 and j2.get("ok"), f"填单价保存 HTTP {st2} {j2.get('error')}")
    if not d2:
        return None
    amt = Decimal(str(d2.get("amount") or "0"))
    chk("q08-07", "R5", amt == Decimal("1500.00"), f"500 × 3 = {amt}")
    chk("q08-08", "R5", (d2.get("manual_quote") or {}).get("source") == "人工填写单价",
        f"来源={(d2.get('manual_quote') or {}).get('source')}")
    chk("q08-09", "R5", ((d2.get("block") or {}).get("status") or {}).get("text") == "人工指定·已计入",
        f"状态={((d2.get('block') or {}).get('status') or {}).get('text')}")
    chk("q08-10", "R5", d2.get("other_orders_unchanged") is True,
        f"other_orders_unchanged={d2.get('other_orders_unchanged')}")
    # 「修改人工单价」入口的可用性：同一票再存一次不同单价（前端就是重开弹窗再存）
    st3, j3 = post("/api/save_order", dict(
        base, manual={"segments": [{"zone_id": zone, "box_id": box["box_id"],
                                     "n_boxes": 3, "unit_price": "600"}],
                      "supplier_id": default_supplier(b),
                      "order_fields": {"医院所在城市": "苏州市"},
                      "missing_fields": [{"field": "单价（元/箱）"}]}))
    d3 = j3.get("data") or {}
    chk("q08-11", "R5", st3 == 200 and j3.get("ok")
        and Decimal(str(d3.get("amount") or "0")) == Decimal("1800.00"),
        f"改人工单价 600×3 = {d3.get('amount')}（B 档单价的「修改」路径可走通）")
    (OUT / "qa_v7_indep_released_block_b.json").write_text(
        json.dumps({"order_id": oid,
                    "status": (d2.get("block") or {}).get("status"),
                    "assign": {"mode": ((d2.get("block") or {}).get("assign") or {}).get("mode")},
                    "total_amount": d2.get("amount")}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return {"oid": oid, "amount": str(amt), "resp": d2}


def q09_a45(rows, sim_all):
    """R8/A-45 专项：人工指定一张有报价票（金额变了），best/worst 必须一字不变。"""
    cs0 = sim_all["cost_summary"]
    oid = find_oid(sim_all.get("order_ids") or [], "P101")
    if not oid:
        oid = next((b["order_id"] for b in sim_all["order_blocks"]
                    if b["status"]["text"] == "完整"), "")
    b = block_of(sim_all, oid)
    chk("q09-01", "R8", bool(b and b["status"]["text"] == "完整"),
        f"挑一张「完整」票做对照：{oid} 状态={b and b['status']['text']} 金额={b and b['total_amount']}")
    if not b:
        return
    seg = next((s for s in (b.get("segments") or []) if s.get("zone_id")), None)
    zone = seg.get("zone_id") if seg else ""
    box = pick_box_with_rate(b, zone)
    if not (zone and box):
        chk("q09-02", "R8", False, "找不到可人工指定的有报价箱型")
        return
    old_amt = Decimal(str(b.get("total_amount") or "0"))
    new_n = int(seg.get("n_boxes") or 1) + 2
    st, j = post("/api/recalc_order", {
        "order_id": oid,
        "params": params_for(rows, ["S1", "S2", "S3"]),
        "base_result": sim_all["result"],
        "manual": {"segments": [{"zone_id": zone, "box_id": box["box_id"], "n_boxes": new_n}],
                   "supplier_id": default_supplier(b),
                   "order_fields": {}, "missing_fields": []}})
    d = j.get("data") or {}
    chk("q09-02", "R8", st == 200 and j.get("ok"), f"人工指定 HTTP {st} {j.get('error')}")
    if not d:
        return
    cs1 = d.get("cost_summary") or {}
    new_amt = Decimal(str(d.get("total_amount") or "0"))
    chk("q09-03", "R8", new_amt != old_amt,
        f"该票金额确实变了：{old_amt} → {new_amt}（箱数 {seg.get('n_boxes')} → {new_n}）")
    chk("q09-04", "R8", cs1.get("best") == cs0.get("best"),
        f"best 一字不变：{cs0.get('best')} → {cs1.get('best')}")
    chk("q09-05", "R8", cs1.get("worst") == cs0.get("worst"),
        f"worst 一字不变：{cs0.get('worst')} → {cs1.get('worst')}")
    d_cur = Decimal(str(cs1.get("current") or "0")) - Decimal(str(cs0.get("current") or "0"))
    chk("q09-06", "R8", d_cur == (new_amt - old_amt),
        f"current 变动 {d_cur} == 人工金额差 {new_amt - old_amt}")
    chk("q09-07", "R8", int(cs1.get("covered") or 0) + int(cs1.get("no_plan") or 0)
        + int(cs1.get("blocked") or 0) == int(cs1.get("total") or 0) == 50,
        f"人工后恒等式：{cs1.get('covered')}+{cs1.get('no_plan')}+{cs1.get('blocked')}"
        f"={cs1.get('total')}")


def q13_all_anomaly_assignable(rows, sim_all):
    """R5/F1：**12 张异常票全部可赋值**（A 档直接指定箱型箱数 / B 档补字段+人工单价）。"""
    blocks = sim_all.get("order_blocks") or []
    anomaly = [b for b in blocks if (b.get("anomaly") or {}).get("show")]
    chk("q13-00", "R5", len(anomaly) >= 12,
        f"anomaly.show=true 的块 = {len(anomaly)} 张（任务书称 12 张：A 档 5 + B 档 9；"
        f"实测 {len(anomaly)} 张 = 红级阻断/无可用方案/异常未计入 三类合计）")
    ok_a = ok_b = 0
    fails = []
    modes = {}
    for b in anomaly:
        a = b.get("assign") or {}
        mode = a.get("mode")
        modes[mode] = modes.get(mode, 0) + 1
        seg = next((s for s in (b.get("segments") or []) if s.get("zone_id")), None)
        zone = (seg or {}).get("zone_id") or ((a.get("zone_options") or [{}])[0].get("zone_id") or "")
        box = pick_box_with_rate(b, zone)
        if not box:
            box = next(iter((a.get("box_by_zone") or {}).get(zone) or []), None)
        if not (zone and box):
            fails.append((b["order_id"], "无候选温区/箱型"))
            continue
        segspec = {"zone_id": zone, "box_id": box["box_id"], "n_boxes": 1}
        fields = {}
        if str(a.get("mode")) == "missing_data":
            if a.get("requires_price"):
                segspec["unit_price"] = "500"
            if any(x.get("field") == "医院所在城市" for x in (a.get("missing_fields") or [])):
                fields["医院所在城市"] = "苏州市"
        st, j = post("/api/save_order", {
            "order_id": b["order_id"],
            "params": params_for(rows, ["S1", "S2", "S3"]),
            "base_result": sim_all["result"],
            "manual": {"segments": [segspec], "supplier_id": default_supplier(b),
                       "order_fields": fields,
                       "missing_fields": [x.get("field") for x in (a.get("missing_fields") or [])]}})
        d = j.get("data") or {}
        good = (st == 200 and j.get("ok") and d.get("released")
                and ((d.get("block") or {}).get("status") or {}).get("text") == "人工指定·已计入")
        if good:
            if mode == "missing_data":
                ok_b += 1
            else:
                ok_a += 1
        else:
            fails.append((b["order_id"], f"{mode} HTTP {st} {j.get('code') or j.get('error')}"))
    chk("q13-01", "R5", not fails,
        f"12 张全部赋值成功：A 档(box) {ok_a} 张 / B 档(missing_data) {ok_b} 张；"
        f"mode 分布={modes}；失败={fails or '无'}")
    # 反例：B 档留空单价必须被拦截（不推断、不填 0）
    b_b = next((b for b in anomaly if (b.get("assign") or {}).get("requires_price")), None)
    if b_b:
        a = b_b.get("assign") or {}
        seg = next((s for s in (b_b.get("segments") or []) if s.get("zone_id")), None)
        zone = (seg or {}).get("zone_id") or ((a.get("zone_options") or [{}])[0].get("zone_id") or "")
        box = next(iter((a.get("box_by_zone") or {}).get(zone) or []), None)
        st, j = post("/api/save_order", {
            "order_id": b_b["order_id"],
            "params": params_for(rows, ["S1", "S2", "S3"]),
            "base_result": sim_all["result"],
            "manual": {"segments": [{"zone_id": zone, "box_id": box["box_id"], "n_boxes": 1}],
                       "supplier_id": default_supplier(b_b),
                       "order_fields": {"医院所在城市": "苏州市"},
                       "missing_fields": [x.get("field") for x in (a.get("missing_fields") or [])]}})
        chk("q13-02", "R5", st >= 400 and not j.get("ok"),
            f"{b_b['order_id'].split('|')[0]} 留空单价必被拦截：HTTP {st} code={j.get('code')}")
    return ok_a, ok_b


def q10_export(rows, sim_all):
    """导出：5 sheet（模拟结果）+ 3 sheet（预约单），成本汇总第 6 行说明列，数值同源。"""
    import openpyxl
    cs = sim_all["cost_summary"]
    st, raw = _req("/api/export", {"params": params_for(rows, ["S1", "S2", "S3"]),
                                   "order_rows": rows}, raw=True)
    chk("q10-01", "R8", st == 200 and raw[:2] == b"PK", f"模拟结果导出 HTTP {st} bytes={len(raw)}")
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True)
    chk("q10-02", "R8", wb.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"],
        f"sheet={wb.sheetnames}")
    ws = wb["成本汇总"]
    rows_v = [[c for c in r] for r in ws.iter_rows(values_only=True)]
    for i, r in enumerate(rows_v[1:8], start=2):
        info(f"q10-row{i}", "R8", f"第 {i} 行: {r}")
    r6 = rows_v[5] if len(rows_v) >= 6 else []
    chk("q10-03", "R8", r6 and str(r6[0]) == "覆盖票数" and
        "计入成本的票数" in str(r6[2]),
        f"第 6 行 = {r6}")
    chk("q10-04", "R8", len(rows_v) >= 7 and str(rows_v[4][0]) == "当前与最优差额",
        f"第 5 行 = {rows_v[4] if len(rows_v) > 4 else None}")
    vals = {str(r[0]): r[1] for r in rows_v[1:]}
    chk("q10-05", "R8",
        str(vals.get("最优选择成本")) == cs["best"]
        and str(vals.get("当前方案成本")) == cs["current"]
        and str(vals.get("最差选择成本")) == cs["worst"],
        f"导出成本 sheet 与页面同源：{vals.get('最优选择成本')}/{vals.get('当前方案成本')}"
        f"/{vals.get('最差选择成本')} vs {cs['best']}/{cs['current']}/{cs['worst']}")
    chk("q10-06", "R8", str(vals.get("覆盖票数")) == f"覆盖 {cs['covered']}/{cs['total']} 票",
        f"覆盖票数行 = {vals.get('覆盖票数')}")
    # 只勾 S2 导出：best/worst 必须与全勾一致（D-01 的导出侧复现，同一真源）
    st_s2, raw_s2 = _req("/api/export", {
        "params": params_for(rows, ["S2"]), "order_rows": rows}, raw=True)
    wb_s2 = openpyxl.load_workbook(io.BytesIO(raw_s2), read_only=True)
    rws_s2 = [[c for c in r] for r in wb_s2["成本汇总"].iter_rows(values_only=True)]
    v_s2 = {r[0]: r[1] for r in rws_s2 if r and r[0]}
    chk("q10-08", "R8",
        str(v_s2.get("最优选择成本")) == cs["best"]
        and str(v_s2.get("最差选择成本")) == cs["worst"],
        f"只勾 S2 导出成本汇总 best/worst = {v_s2.get('最优选择成本')}/{v_s2.get('最差选择成本')}"
        f"（全勾为 {cs['best']}/{cs['worst']}）")
    gap_s2 = v_s2.get("当前与最优差额")
    note_s2 = rws_s2[4][2] if len(rws_s2) > 4 else ""
    chk("q10-09", "R8", "不可比" in str(gap_s2) and "-" not in str(gap_s2),
        f"只勾 S2 导出第 5 行 = {gap_s2!r}（说明列 = {note_s2!r}），不得直接抛出负数差额")
    chk("q10-10", "R8", len(rws_s2) == 7 and str(rws_s2[5][0]) == "覆盖票数",
        f"只勾 S2 的成本汇总仍 7 行（A-58 结构不动），行数={len(rws_s2)}")
    ids_best = [str(r[0]) for r in
                [[c for c in x] for x in wb_s2["成本最优"].iter_rows(values_only=True)][1:]
                if r and r[0] and str(r[0]) != "合计"]
    got_extra = sorted(x.split("|")[0] for x in ids_best
                       if x.split("|")[0] in ("P146", "P147", "P148"))
    chk("q10-12", "R8", got_extra == ["P146", "P147", "P148"],
        f"只勾 S2 的「成本最优」明细里仍包含只在别家有价的三票 {got_extra}"
        f"（修复前这三票被整票剔出，best 才会少 10770.00）")
    chk("q10-11", "R8", str(v_s2.get("覆盖票数")) == "覆盖 33/50 票",
        f"只勾 S2 导出覆盖票数 = {v_s2.get('覆盖票数')}（应为 33，红级计数不被误改）")
    st2, raw2 = _req("/api/export", {"params": params_for(rows, ["S1", "S2", "S3"]),
                                     "order_rows": rows, "kind": "appointment"}, raw=True)
    wb2 = openpyxl.load_workbook(io.BytesIO(raw2), read_only=True)
    chk("q10-07", "R8", st2 == 200 and len(wb2.sheetnames) == 3,
        f"预约单 HTTP {st2} sheet={wb2.sheetnames}")


def q11_error_paths(rows):
    """W-5 / 无报价拦截。"""
    st, j = post("/api/simulate", {"suppliers": ["S1"], "order_rows": []})
    chk("q11-01", "R3", st >= 400 and "请先上传或载入订单" in str(j.get("error")),
        f"空订单 → HTTP {st} / {j.get('error')}")
    st, j = post("/api/simulate", {"suppliers": ["S9"], "order_rows": rows})
    chk("q11-02", "R8", st >= 400 and not j.get("ok"),
        f"未知供应商 → HTTP {st} / {j.get('error')}")
    st, j = post("/api/selftest", {})
    d = j.get("data") or {}
    chk("q11-03", "ZR", st == 200 and j.get("ok"), f"POST /api/selftest HTTP {st}")
    groups = {}

    def _walk(node, prefix=""):
        if isinstance(node, dict):
            if isinstance(node.get("checks"), list):
                gs = node["checks"]
                groups[prefix or "root"] = (
                    f"{sum(1 for c in gs if c.get('pass'))}/{len(gs)}")
            for k2, v2 in node.items():
                if isinstance(v2, (dict, list)) and v2 is not node.get("checks"):
                    _walk(v2, f"{prefix}.{k2}" if prefix else str(k2))
        elif isinstance(node, list):
            if node and all(isinstance(x, dict) and "pass" in x for x in node):
                groups[prefix or "root"] = (
                    f"{sum(1 for c in node if c.get('pass'))}/{len(node)}")
            else:
                for i2, v2 in enumerate(node):
                    _walk(v2, f"{prefix}[{i2}]")
    _walk(d)
    chk("q11-04", "ZR", bool(groups), f"自检分组通过情况：{groups}")
    st, j = get("/api/selftest")
    chk("q11-05", "ZR", st == 404, f"GET /api/selftest 应为 404 → HTTP {st}")


def q14_uploaded_quotes_precedence(rows):
    """R2/A-07：已上传自有报价 → 示例不出现，且「载入示例」被拒（测完清空，不留痕）。"""
    import base64
    src = ROOT / "data" / "quotes_v2" / "分配报价_S1_生生物流.csv"
    b64 = base64.b64encode(src.read_bytes()).decode("ascii")
    st, j = post("/api/upload", {"kind": "quotes", "filename": "indep_probe_quotes.csv",
                                 "content_b64": b64})
    chk("q14-01", "R2", st == 200 and j.get("ok"), f"上传自有报价 HTTP {st} {j.get('error')}")
    stj, jj = get("/api/state")
    d = stj == 200 and (jj.get("data") or {})
    if d:
        chk("q14-02", "R2", d.get("quote_source") == "uploaded",
            f"quote_source={d.get('quote_source')} suppliers={d.get('suppliers')}")
    st, j = post("/api/load_example", {})
    chk("q14-03", "R2", st >= 400 and not j.get("ok"),
        f"有自有报价时载入示例被拒：HTTP {st} / {str(j.get('error'))[:40]}")
    st, j = post("/api/reset", {"kind": "quotes"})
    chk("q14-04", "R2", st == 200 and j.get("ok"), f"清空报价模块 HTTP {st}")
    st, j = get("/api/state")
    chk("q14-05", "R2", st == 200, f"清空后 state 可用，quote_source="
        f"{((j.get('data') or {}).get('quote_source'))}")


def q16_gap_scope(rows):
    """D-01 连带：差额只在「当前覆盖票数 ≥ 最优基准票数」时可展示，否则标「不可比」。"""
    import workbench_cost as CC
    expect = {"S1": "824.74", "S3": "4545.22", "S1+S2+S3": "0.00"}
    res = {}
    for sup, key in ((["S1"], "S1"), (["S2"], "S2"), (["S3"], "S3"),
                     (["S1", "S2", "S3"], "S1+S2+S3")):
        st, j, sim = sim_direct(rows, sup)
        if not sim:
            chk(f"q16-{key}", "R8", False, f"simulate 失败 HTTP {st}")
            continue
        cs = sim["cost_summary"]
        rws = CC.summary_rows(cs)
        row5 = rws[4]
        scope = CC.best_scope(cs)
        res[key] = (cs, rws)
        if key == "S2":
            chk("q16-S2", "R8",
                "不可比" in str(row5[1])
                and "当前覆盖 33 票" in str(row5[1]) and "最优基准 36 票" in str(row5[1])
                and "不可直接比较" in str(row5[2]),
                f"S2 第 5 行 = {row5[1]!r} / 说明 {row5[2]!r}；"
                f"covered={cs['covered']} best_scope={scope} gap={cs['gap']}")
            chk("q16-S2b", "R8", int(cs["blocked"]) == 14 and cs["covered"] == 33,
                f"S2 计数：covered={cs['covered']} blocked={cs['blocked']} no_plan={cs['no_plan']}"
                f"（blocked 必须仍是 14，不能被 best/worst 修复连带改回 11）")
        else:
            chk(f"q16-{key}", "R8", str(row5[1]) == expect[key],
                f"{key} 第 5 行 = {row5[1]!r}（应为 {expect[key]}，covered={cs['covered']} "
                f"best_scope={scope}）")
    # 反例：人工救回一张「全集无价」的票（P132）→ covered > best_scope，仍应可比
    sim3 = None
    st, j, sim3 = sim_direct(rows, ["S1", "S2", "S3"])
    if sim3:
        oid = find_oid(sim3.get("order_ids") or [], "P132")
        b = block_of(sim3, oid)
        seg = next((s for s in ((b or {}).get("segments") or []) if s.get("zone_id")), None)
        zone = (seg or {}).get("zone_id", "")
        box = pick_box_with_rate(b, zone) if b else None
        if zone and box:
            st, j = post("/api/recalc_order", {
                "order_id": oid, "params": params_for(rows, ["S1", "S2", "S3"]),
                "base_result": sim3["result"],
                "manual": {"segments": [{"zone_id": zone, "box_id": box["box_id"],
                                          "n_boxes": 1}],
                           "supplier_id": default_supplier(b), "order_fields": {},
                           "missing_fields": []}})
            cs = (j.get("data") or {}).get("cost_summary") or {}
            if cs:
                rws = CC.summary_rows(cs)
                scope = CC.best_scope(cs)
                chk("q16-manual", "R8",
                    cs["covered"] >= scope and "不可比" not in str(rws[4][1]),
                    f"人工救回 P132 后 covered={cs['covered']} ≥ best_scope={scope} → "
                    f"第 5 行仍可展示 = {rws[4][1]!r}（`>=` 判据生效，不误标不可比）")
    return res


def q15_clear_scope_shrink(rows):
    """A-44：清除一家示例供应商后，best/worst 的比较范围同步缩小（与 D-01 对照）。"""
    st, j, s3 = sim_direct(rows, ["S1", "S2", "S3"])
    if not s3:
        chk("q15-01", "R8", False, f"基线 simulate 失败 HTTP {st}")
        return
    base = s3["cost_summary"]
    post("/api/clear_supplier", {"supplier_id": "S1"})
    st, j, s2 = sim_direct(rows, ["S2", "S3"])
    if s2:
        cs = s2["cost_summary"]
        chk("q15-01", "R8", cs["best"] != base["best"],
            f"清 S1（剩 S2+S3）后 best 由 {base['best']} 变为 {cs['best']}、"
            f"worst 由 {base['worst']} 变为 {cs['worst']}、visible={s2.get('visible_suppliers')}")
    post("/api/clear_supplier", {"supplier_id": "S3"})
    st, j, s1 = sim_direct(rows, ["S2"])
    if s1:
        cs = s1["cost_summary"]
        chk("q15-02", "R8", cs["best"] == cs["current"] == cs["worst"],
            f"只剩 S2 一家可见时 best/current/worst = "
            f"{cs['best']}/{cs['current']}/{cs['worst']}、visible={s1.get('visible_suppliers')}")
    post("/api/load_example", {})
    st, j, sr = sim_direct(rows, ["S1", "S2", "S3"])
    if sr:
        cs = sr["cost_summary"]
        chk("q15-03", "R8", cs["best"] == base["best"] and cs["worst"] == base["worst"],
            f"重载示例后恢复三家：best/worst = {cs['best']}/{cs['worst']}"
            f"（与基线 {base['best']}/{base['worst']} 一致）")


def q12_zero_regression():
    """零回归：三个冻结文件 sha256 + data/** 未改动（非 git 仓库，用 mtime+清单取证）。"""
    import hashlib
    frozen = {
        "volume_sim.py": "c88e5050476d04c0c5a570aa24941f91fab04fa39bce8589e62d52a73325629b",
        "boxrec.py": "bfc1681daa08f57f57e08ab7d4039b45487811aacb6de87bba28d6f370f427dc",
        "run_volume_sim.py": "adb13eafd22d46942b326688712fb795e42c660a589f585fc81a5fd2f322f101",
    }
    for name, want in frozen.items():
        got = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        chk(f"q12-{name}", "ZR", got == want, f"{name} sha256={got}")
    files = sorted(p for p in (ROOT / "data").rglob("*") if p.is_file())
    chk("q12-01", "ZR", len(files) == 22, f"data/ 下文件数={len(files)}（预期 22）")
    newest = max(files, key=lambda p: p.stat().st_mtime)
    ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(newest.stat().st_mtime))
    chk("q12-02", "ZR", not ts.startswith("2026-12-08"),
        f"data/ 最新 mtime = {newest.name} @ {ts}（本轮 2026-12-08 未改动）")
    import hashlib as H
    agg = H.sha256()
    for p in files:
        agg.update(p.relative_to(ROOT).as_posix().encode("utf-8"))
        agg.update(H.sha256(p.read_bytes()).hexdigest().encode("ascii"))
    info("q12-agg", "ZR", f"data/** 22 个文件聚合指纹 = {agg.hexdigest()}")
    return agg.hexdigest()


def main():
    t0 = time.perf_counter()
    proc, port = start_server()
    try:
        print("\n--- q01 全新状态（R2）---")
        q01_fresh_state()
        print("\n--- q02 前端源码静态取证（R1/R3/R4/R5/R6/R7/R8）---")
        q02_page_source()
        print("\n--- q03 载入示例（R1）---")
        rows, oids = q03_load_example()
        print("\n--- q04 逐个清除示例供应商（R2）---")
        rows = q04_clear_supplier(rows)
        print("\n--- q05 12 列与合并跨度（R4）---")
        sim_all = q05_blocks_and_columns(rows, oids)
        print("\n--- q06 三成本口径（R8）---")
        if sim_all:
            q06_r8_scopes(rows, sim_all)
            print("\n--- q07 A 档人工指定（R5）---")
            q07_A_manual(rows, oids, sim_all)
            print("\n--- q08 B 档补齐单价（R5）---")
            q08_B_manual(rows, sim_all, oids)
            print("\n--- q09 A-45 专项（R8）---")
            q09_a45(rows, sim_all)
            print("\n--- q13 12 张异常票全部可赋值（R5）---")
            q13_all_anomaly_assignable(rows, sim_all)
            print("\n--- q10 导出（R8）---")
            q10_export(rows, sim_all)
        print("\n--- q11 错误路径与自检（R3/ZR）---")
        q11_error_paths(rows)
        print("\n--- q14 自有报价优先 / 载入示例被拒（R2）---")
        q14_uploaded_quotes_precedence(rows)
        print("\n--- q16 差额可比性（R8/D-01 连带）---")
        q16_gap_scope(rows)
        print("\n--- q15 清除一家后范围缩小（R8/A-44，与 D-01 对照）---")
        q15_clear_scope_shrink(rows)
        print("\n--- q12 零回归硬边界（ZR）---")
        q12_zero_regression()
    finally:
        stop_server(proc)

    passed = sum(1 for r in REC if r["pass"] is True)
    failed = [r for r in REC if r["pass"] is False]
    infos = sum(1 for r in REC if r["pass"] is None)
    print("\n" + "=" * 70)
    print(f"独立探测合计：PASS {passed} / FAIL {len(failed)} / INFO {infos}"
          f"（耗时 {time.perf_counter() - t0:.1f}s，端口 {port}）")
    for r in failed:
        print(f"  !! {r['id']} ({r['need']}) {r['detail']}")
    print("=" * 70)
    (OUT / "qa_v7_indep_http.json").write_text(
        json.dumps({"port": port, "pass": passed, "fail": len(failed),
                    "records": REC}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if not failed else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(2)
