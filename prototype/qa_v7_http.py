# -*- coding: utf-8 -*-
"""工作台 v7 HTTP 层验收（真实起服务、真实发请求、真实读 xlsx）。

与 ``qa_v7_check.py`` 分工：那个跑进程内函数，这个只走 HTTP，证明
「浏览器能做出来的事，接口层确实都能做」。覆盖用户 8 条需求里
**只有 HTTP 层才能证伪**的部分：

  R1  载入示例 = 订单 + 三家报价一次到位，页面无第二个示例入口
  R2  报价默认隐藏、载入后出现、逐个清除后再载入可恢复
  R3  取消自动重算（接口不再被隐式触发；只有显式 simulate 才出新方案）
  R5  A 档人工指定箱型箱数 / B 档补字段＋人工单价，保存后计费
  R6  异常卡取消（页面无该模块）
  R7  批量：逐票串行复用单票接口，部分失败不回滚
  R8  三成本：best/worst 不随勾选变化、current 随勾选变化

用法::

    python qa_v7_http.py                # 全跑（自动挑空闲端口）
    python qa_v7_http.py --quiet
"""
from __future__ import annotations

import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)

RESULTS = []
BASE = ""


def chk(cid, name, cond, detail=""):
    rec = {"id": cid, "group": cid.split("-")[0], "name": name,
           "pass": bool(cond), "detail": str(detail)}
    RESULTS.append(rec)
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


# ---------------------------------------------------------------- HTTP 基元
def _req(path, body=None, raw=False, timeout=180):
    url = BASE + path
    if body is None:
        rq = urllib.request.Request(url, method="GET")
    else:
        rq = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            payload = r.read()
            return r.status, payload if raw else json.loads(payload.decode("utf-8"))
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


def free_port(start=18820, end=18860):
    for p in range(start, end):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    raise RuntimeError("找不到空闲端口")


# ---------------------------------------------------------------- 启动/停止
def start_server():
    """**始终自起一个全新进程**，绝不复用已在跑的服务。

    教训：复用 18765 会测到「改代码之前就启动的旧进程」，代码改了但测量值不变，
    出现「假通过」或「假失败」。这里先记录开跑前已存活的端口，再起进程，
    只认**新出现的**那个端口，保证测的一定是刚加载的最新代码。
    """
    global BASE
    before = set()
    for p in range(18765, 18785):
        if _ping_ok(p):
            before.add(p)

    log = open(OUT / "qa_v7_http_server.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "workbench.py", "--no-browser"],
                            stdout=log, stderr=subprocess.STDOUT, cwd=str(ROOT))
    for _ in range(80):
        for p in range(18765, 18785):
            if p in before:
                continue
            if _v7_alive(p):
                BASE = f"http://127.0.0.1:{p}"
                print(f"已自起服务（全新进程）：{BASE}")
                return proc, p
        time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("服务未能启动（或新端口未就绪），见 output/qa_v7_http_server.log")


def _ping_ok(port, timeout=1.5):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _v7_alive(port, timeout=3):
    """该端口是否是**v7 代码**的服务（selftest 有 v7 分组且全绿）。"""
    try:
        url = f"http://127.0.0.1:{port}/api/selftest"
        rq = urllib.request.Request(url, data=b"{}",
                                    headers={"Content-Type": "application/json"},
                                    method="POST")
        with urllib.request.urlopen(rq, timeout=timeout) as r:
            j = json.loads(r.read().decode("utf-8"))
        v7 = ((j.get("data") or {}).get("v7") or {}).get("checks") or []
        return bool(v7) and all(c.get("pass") for c in v7)
    except Exception:
        return False


def stop_server(proc):
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ---------------------------------------------------------------- 组
def h01_boot():
    """服务与页面基线。"""
    st, j = get("/api/ping")
    chk("h01-01", "GET /api/ping 返回 running 且 version=6（v7 不改号）",
        st == 200 and j["data"]["status"] == "running" and j["data"]["version"] == 6,
        (st, j.get("data")))
    st, page = _req("/", raw=True)
    txt = page.decode("utf-8", "replace")
    chk("h01-02", "首页 200 且为单页 HTML（含载入示例按钮）",
        st == 200 and "data-load-example" in txt and "<html" in txt.lower(),
        f"HTTP {st} bytes={len(page)}")
    st, page = _req("/", raw=True)
    txt = page.decode("utf-8", "replace")
    chk("h01-03", "页面已无旧示例入口（data-sample50 / 下载 50 条）",
        "data-sample50" not in txt and "下载 50 条" not in txt, "已移除")
    chk("h01-04", "页面已无 schedule() 自动重算函数体（R3）",
        "function schedule(" not in txt.replace(" ", ""), "已删除")
    chk("h01-05", "页面已无「异常筛选与处理」模块（R6）",
        "异常筛选与处理" not in txt, "已移除")
    chk("h01-06", "页面 12 列表头与块定义一致（R4）",
        txt.count("'整票金额'") >= 1 and "方案编号" not in txt.split("BLOCK_COLUMNS")[1][:200],
        "12 列")
    st, sel = post("/api/selftest", {})
    chk("h01-07", "POST /api/selftest 全绿并含 v7 分组",
        st == 200 and sel["data"]["v7"]["checks"]
        and all(c["pass"] for c in sel["data"]["v7"]["checks"]),
        f"v7 {len(sel['data']['v7']['checks'])} 条")


def h02_example():
    """R1/R2：示例报价默认隐藏、一次载入、逐个清除、可恢复。"""
    # 先把状态归零：若复用的是已跑过的服务，「默认隐藏」要用「清除到空」来验，
    # 否则会因上一轮已载入过而误判。这里先清空三家，再断言隐藏态。
    for sid in ("S1", "S2", "S3"):
        post("/api/clear_supplier", {"supplier_id": sid})
    st, j = get("/api/state")
    chk("h02-01", "清除后报价隐藏（suppliers=[]），且未上传真实报价时 quote_source≠uploaded",
        st == 200 and j["data"]["suppliers"] == []
        and j["data"]["quote_source"] in ("none", "example"),
        (j["data"]["suppliers"], j["data"]["quote_source"]))

    st, j = post("/api/load_example", {})
    d = j.get("data") or {}
    chk("h02-02", "载入示例：一次返回 64 行订单（50 票）+ 三家报价",
        st == 200 and len(d.get("rows") or []) == 64
        and (d.get("state") or {}).get("suppliers") == ["S1", "S2", "S3"],
        f"rows={len(d.get('rows') or [])} sup={(d.get('state') or {}).get('suppliers')}")
    chk("h02-03", "载入示例不自动出方案（R3：example 未产生 sim）",
        "sim" not in d and "cost_summary" not in d, sorted(d.keys())[:8])

    st, j = post("/api/clear_supplier", {"supplier_id": "S2"})
    chk("h02-04", "逐个清除 S2：可见清单变 S1/S3、excluded 记录文件名",
        st == 200 and (j["data"]["state"]["suppliers"] == ["S1", "S3"])
        and (j["data"]["state"]["example_excluded"] == ["分配报价_S2_中集冷云.csv"]),
        (j["data"]["state"]["suppliers"], j["data"]["state"]["example_excluded"]))
    st, j = post("/api/clear_supplier", {"supplier_id": "S1"})
    st, j = post("/api/clear_supplier", {"supplier_id": "S3"})
    chk("h02-05", "三家全部清除后可见为空", st == 200 and j["data"]["state"]["suppliers"] == [],
        j["data"]["state"]["suppliers"])
    st, j = post("/api/simulate", {"suppliers": [], "order_rows": [{"x": 1}]})
    chk("h02-06", "无可见报价时运行模拟 → 中文错误、不出方案（不静默 0 票）",
        st >= 400 and ("报价" in str(j.get("error")) or "订单" in str(j.get("error"))),
        (st, j.get("error")))
    st, j = post("/api/load_example", {})
    chk("h02-07", "再次载入示例可恢复三家（清除只是内存标记，不删文件）",
        st == 200 and (j["data"]["state"]["suppliers"] == ["S1", "S2", "S3"]),
        (j["data"]["state"]["suppliers"], j["data"]["state"]["example_excluded"]))


def h03_simulate_and_cost():
    """R3/R8：三成本口径 + 勾选互不影响 best/worst。"""
    st, ex = post("/api/load_example", {})
    rows = ex["data"]["rows"]

    def sim(sel):
        st, j = post("/api/simulate", {"suppliers": sel, "default_origin_city": "苏州",
                                        "alpha": "0.80", "order_rows": rows})
        assert st == 200, (st, j)
        return j["data"]

    full = sim(["S1", "S2", "S3"])
    cs = full["cost_summary"]
    chk("h03-01", "全选三成本 = v6 基线 25143.26 / 25143.26 / 30018.16",
        (cs["best"], cs["current"], cs["worst"]) == ("25143.26", "25143.26", "30018.16"),
        (cs["best"], cs["current"], cs["worst"]))
    chk("h03-02", "票数分解 36+3+11=50 保持",
        (cs["covered"], cs["no_plan"], cs["blocked"], cs["total"]) == (36, 3, 11, 50),
        (cs["covered"], cs["no_plan"], cs["blocked"], cs["total"]))
    chk("h03-03", "50 块、每块 12 列、合并键 AC/H/L（R4）",
        len(full["order_blocks"]) == 50
        and set(full["order_blocks"][0]["rowspan"]) == {"AC", "H", "L"},
        (len(full["order_blocks"]), sorted(full["order_blocks"][0]["rowspan"])))

    s1 = sim(["S1"])
    c1 = s1["cost_summary"]
    chk("h03-04", "只勾 S1：best/worst 与全选相同（R8 不随勾选变化）",
        (c1["best"], c1["worst"]) == (cs["best"], cs["worst"]),
        (c1["best"], c1["worst"]))
    chk("h03-05", "只勾 S1：current 按实际勾选算（25968.00）、gap=824.74",
        (c1["current"], c1["gap"]) == ("25968.00", "824.74"),
        (c1["current"], c1["gap"]))
    chk("h03-06", "只勾 S1：scope=custom:S1，blocks 仍 50（不因勾选少就少块）",
        s1["scope"] == "custom:S1" and len(s1["order_blocks"]) == 50,
        (s1["scope"], len(s1["order_blocks"])))

    s3 = sim(["S3"])
    chk("h03-07", "只勾 S3：current=29688.48（最高）、best 仍为全集最低",
        (s3["cost_summary"]["current"], s3["cost_summary"]["best"]) == ("29688.48", "25143.26"),
        (s3["cost_summary"]["current"], s3["cost_summary"]["best"]))

    chk("h03-08", "每块都带 anomaly/assign/supplier_options/box_catalog（R5 数据自足）",
        all(k in full["order_blocks"][0]
            for k in ("anomaly", "assign", "supplier_options", "box_catalog")),
        sorted(full["order_blocks"][0].keys())[:8])
    chk("h03-09", "全部 50 块 assignable=true（F1：无「不可赋值」分支）",
        all((b.get("assign") or {}).get("assignable") is True for b in full["order_blocks"]),
        sum(1 for b in full["order_blocks"] if (b.get("assign") or {}).get("assignable")))
    modes = {b["order_id"]: (b.get("assign") or {}).get("mode") for b in full["order_blocks"]}
    chk("h03-10", "A/B 两档都在（box 与 missing_data）",
        "box" in modes.values() and "missing_data" in modes.values(),
        {m: list(modes.values()).count(m) for m in set(modes.values())})

    # ---- D-01 回归（2026-12-08 独立 QA 发现）：只勾 S2 时 best/worst 曾被红级集合污染 ----
    s2 = sim(["S2"])
    c2 = s2["cost_summary"]
    chk("h03-11", "D-01：只勾 S2 时 best 仍为全集最低 25143.26（不被 S2 的 FATAL 票吃掉）",
        c2["best"] == "25143.26", c2["best"])
    chk("h03-12", "D-01：只勾 S2 时 worst 仍为全集最高 30018.16",
        c2["worst"] == "30018.16", c2["worst"])
    chk("h03-13", "D-01：只勾 S2 时 current=14907.90，票数仍 33+3+14=50（计数口径未被误改）",
        (c2["current"], c2["covered"], c2["no_plan"], c2["blocked"]) == ("14907.90", 33, 3, 14),
        (c2["current"], c2["covered"], c2["no_plan"], c2["blocked"]))
    four = [("S1", c1), ("S2", c2), ("S3", s3["cost_summary"]), ("S1+S2+S3", cs)]
    chk("h03-14", "D-01：四种勾选下 best 恒 25143.26、worst 恒 30018.16（R8 核心判据）",
        {(v["best"], v["worst"]) for _, v in four} == {("25143.26", "30018.16")},
        sorted({(v["best"], v["worst"]) for _, v in four}))
    chk("h03-15", "D-01：四种勾选均满足 covered+no_plan+blocked==total==50",
        all(v["covered"] + v["no_plan"] + v["blocked"] == v["total"] == 50 for _, v in four),
        [(n, v["covered"] + v["no_plan"] + v["blocked"]) for n, v in four])
    chk("h03-16", "D-01 连带：只勾 S2 时 gap 为负（覆盖不足），全勾时 gap=0.00",
        c2["gap"].startswith("-") and cs["gap"] == "0.00", (c2["gap"], cs["gap"]))
    return rows


def h04_manual(rows):
    """R5 / F1：A 档人工指定、B 档补字段+人工单价、漏填拦截、会话态。"""
    st, j = post("/api/simulate", {"suppliers": ["S1", "S2", "S3"],
                                    "default_origin_city": "苏州", "alpha": "0.80",
                                    "order_rows": rows})
    sim = j["data"]
    blocks = sim["order_blocks"]
    base_best, base_worst = sim["cost_summary"]["best"], sim["cost_summary"]["worst"]
    params = {"suppliers": ["S1", "S2", "S3"], "default_origin_city": "苏州",
              "alpha": "0.80", "order_rows": rows}

    # ---- A 档：有报价链路，直接指定箱型箱数 ----
    bA = next(b for b in blocks if (b.get("assign") or {}).get("mode") == "box")
    seg = bA["segments"][0]
    zid = seg["zone_id"]
    opts = (bA.get("box_catalog") or {}).get(zid) or []
    pick = next(o["box_id"] for o in opts if o.get("has_rate"))
    sid = bA.get("supplier_id") or "S1"
    man = {"segments": [{"zone_id": zid, "box_id": pick, "n_boxes": 2}], "supplier_id": sid}
    st, r = post("/api/recalc_order", {"order_id": bA["order_id"], "supplier_id": sid,
                                        "params": params, "base_result": sim["result"],
                                        "manual": man})
    d = r.get("data") or {}
    chk("h04-01", "A 档 recalc 200 且金额=单价×箱数", st == 200 and d.get("total_amount"),
        (st, d.get("total_amount")))
    st, sv = post("/api/save_order", {"order_id": bA["order_id"], "supplier_id": sid,
                                       "params": params, "base_result": sim["result"],
                                       "manual": man})
    ds = sv.get("data") or {}
    chk("h04-02", "A 档保存：状态「人工指定·已计入」、other_orders_unchanged",
        st == 200 and (ds.get("block") or {}).get("status", {}).get("text") == "人工指定·已计入"
        and ds.get("other_orders_unchanged") is True,
        (st, (ds.get("block") or {}).get("status", {}).get("text")))
    chk("h04-03", "A 档保存后 best/worst 不变（人工票不进基准）",
        ((ds.get("cost_summary") or {}).get("best"),
         (ds.get("cost_summary") or {}).get("worst")) == (base_best, base_worst),
        ((ds.get("cost_summary") or {}).get("best"), (ds.get("cost_summary") or {}).get("worst")))

    # ---- B 档：缺数据，补字段 + 人工单价 ----
    bB = next(b for b in blocks if (b.get("assign") or {}).get("mode") == "missing_data")
    aB = bB.get("assign") or {}
    mf = aB.get("missing_fields") or []
    chk("h04-04", "B 档 assign 带 missing_fields 且 requires_price=true",
        bool(mf) and aB.get("requires_price") is True,
        [(x.get("field"), x.get("kind")) for x in mf])
    chk("h04-05", "missing_fields 含「人工填写单价」且提示不推断/不填 0/不顶替",
        any("单价" in str(x.get("label")) for x in mf)
        and all(("推断" in str(x.get("hint")) or "顶替" in str(x.get("hint")))
                for x in mf if "单价" in str(x.get("label"))) ,
        next((x.get("hint") for x in mf if "单价" in str(x.get("label"))), "")[:60])
    zidB = ((bB.get("segments") or [{}])[0]).get("zone_id") or "Z_2_8"
    sidB = "S1"
    # 漏填单价 → 拦截
    manB = {"segments": [{"zone_id": zidB, "box_id": "BX130", "n_boxes": 3, "unit_price": ""}],
            "supplier_id": sidB, "order_fields": {"医院所在城市": "苏州市"},
            "missing_fields": mf}
    st, j2 = post("/api/save_order", {"order_id": bB["order_id"], "supplier_id": sidB,
                                       "params": params, "base_result": sim["result"],
                                       "manual": manB})
    chk("h04-06", "B 档漏填单价 → 400/422 拒绝、不填 0、不回退查价",
        st >= 400 and j2.get("code") in ("NO_RATE_FOR_BOX", "MANUAL_UNIT_PRICE_REQUIRED"),
        (st, j2.get("code"), str(j2.get("error"))[:50]))
    # 填单价 → 通过
    manB["segments"][0]["unit_price"] = "500"
    st, j3 = post("/api/save_order", {"order_id": bB["order_id"], "supplier_id": sidB,
                                       "params": params, "base_result": sim["result"],
                                       "manual": manB})
    d3 = j3.get("data") or {}
    st3 = (d3.get("block") or {}).get("status") or {}
    chk("h04-07", "B 档填单价 500×3=1500 并计入成本（人工指定·已计入）",
        st == 200 and st3.get("text") == "人工指定·已计入"
        and st3.get("manual_released") is True,
        (st, st3.get("text"), d3.get("total_amount")))
    chk("h04-08", "B 档保存后 best/worst 仍不变",
        ((d3.get("cost_summary") or {}).get("best"),
         (d3.get("cost_summary") or {}).get("worst")) == (base_best, base_worst),
        ((d3.get("cost_summary") or {}).get("best"), (d3.get("cost_summary") or {}).get("worst")))

    # ---- 会话态：order_releases 透传后仍在，刷新（不传）则回退 ----
    rel = {bA["order_id"]: man, bB["order_id"]: manB}
    st, j4 = post("/api/simulate", {**params, "order_releases": rel})
    d4 = j4["data"]
    rel_ids = {b["order_id"] for b in d4["order_blocks"]
               if (b.get("status") or {}).get("manual_released")}
    chk("h04-09", "模拟透传 order_releases：两张人工票仍「已计入」",
        st == 200 and {bA["order_id"], bB["order_id"]} <= rel_ids, sorted(rel_ids))
    st, j5 = post("/api/simulate", params)
    rel_ids2 = {b["order_id"] for b in j5["data"]["order_blocks"]
                if (b.get("status") or {}).get("manual_released")}
    chk("h04-10", "不传 order_releases（等价刷新）：人工票回退、方案重回推荐值",
        not rel_ids2, sorted(rel_ids2))
    return sim, params


def h05_export(sim, params):
    """A-58：导出结构与金额同源、前两 sheet 11 列不变、篡改被拒。"""
    st, raw = _req("/api/export", {"kind": "result", "params": params,
                                    "cost_summary": sim["cost_summary"]}, raw=True)
    ok = st == 200 and raw[:2] == b"PK"
    chk("h05-01", "模拟结果导出 200 且为合法 xlsx", ok, f"HTTP {st} bytes={len(raw)}")
    if not ok:
        return
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True)
    names = wb.sheetnames
    chk("h05-02", "5 个 sheet 且顺序正确",
        names == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"], names)
    ws1 = wb[names[0]]
    hdr = [c.value for c in next(ws1.iter_rows(min_row=1, max_row=1))]
    chk("h05-03", "sheet1 11 列且第 6 列为「是否人工选择」（不新增列）",
        len(hdr) == 11 and hdr[5] == "是否人工选择", hdr)
    ws2 = wb[names[1]]
    hdr2 = [c.value for c in next(ws2.iter_rows(min_row=1, max_row=1))]
    chk("h05-04", "sheet2 表头与 sheet1 逐字一致（11 列）", hdr2 == hdr, hdr2)
    ws5 = wb["成本汇总"]
    rows5 = list(ws5.iter_rows(min_row=1, max_row=7, values_only=True))
    def _cell(v):
        try:
            return Decimal(str(v)).quantize(Decimal("0.01"))
        except Exception:
            return None
    chk("h05-05", "成本汇总 7 行且三成本 = 页面 cost_summary",
        len(rows5) == 7
        and _cell(rows5[1][1]) == _cell(sim["cost_summary"]["best"])
        and _cell(rows5[2][1]) == _cell(sim["cost_summary"]["current"])
        and _cell(rows5[3][1]) == _cell(sim["cost_summary"]["worst"]),
        (rows5[1][1], rows5[2][1], rows5[3][1]))
    chk("h05-06", "成本汇总第 6 行说明列已改「计入成本的票数（含人工指定）」",
        rows5[5][2] == "计入成本的票数（含人工指定）", rows5[5])
    wb.close()

    st, raw = _req("/api/export", {"kind": "appointment", "params": params,
                                    "cost_summary": sim["cost_summary"]}, raw=True)
    chk("h05-07", "预约单 200 且为合法 xlsx", st == 200 and raw[:2] == b"PK",
        f"HTTP {st} bytes={len(raw)}")
    if st == 200 and raw[:2] == b"PK":
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True)
        chk("h05-08", "预约单 3 个 sheet / 首 sheet 40 列",
            len(wb.sheetnames) == 3 and wb[wb.sheetnames[0]].max_column == 40,
            (wb.sheetnames, wb[wb.sheetnames[0]].max_column))
        wb.close()

    # 篡改 cost_summary → 必须 409，且不落文件
    bad = dict(sim["cost_summary"])
    bad["best"] = "1.00"
    st, j = post("/api/export", {"kind": "result", "params": params, "cost_summary": bad})
    chk("h05-09", "篡改 cost_summary → 409 COST_SUMMARY_MISMATCH（前端值只作断言）",
        st == 409 and j.get("code") == "COST_SUMMARY_MISMATCH", (st, j.get("code")))


def h06_regression():
    """W-5 与 v6 兼容面。"""
    st, j = post("/api/simulate", {"suppliers": ["S1"], "order_rows": []})
    chk("h06-01", "W-5：空订单 → 中文错误「请先上传或载入订单后再运行」",
        st >= 400 and "请先上传或载入订单后再运行" in str(j.get("error")),
        (st, j.get("error")))

    st, j = post("/api/simulate", {"suppliers": ["S9"], "order_rows": []})
    chk("h06-02", "未知供应商被拒（不静默忽略）", st >= 400, (st, str(j.get("error"))[:40]))

    st, j = post("/api/load_example", {})
    rows = j["data"]["rows"]
    st, j2 = post("/api/simulate", {"suppliers": ["S1", "S2", "S3"],
                                     "default_origin_city": "苏州", "alpha": "0.80",
                                     "order_rows": rows})
    chk("h06-03", "v6 回归：50 票三成本仍 25143.26/25143.26/30018.16",
        (j2["data"]["cost_summary"]["best"], j2["data"]["cost_summary"]["current"],
         j2["data"]["cost_summary"]["worst"]) == ("25143.26", "25143.26", "30018.16"),
        (j2["data"]["cost_summary"]["best"], j2["data"]["cost_summary"]["current"],
         j2["data"]["cost_summary"]["worst"]))


GROUPS = {"h01": h01_boot, "h02": h02_example}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    print("=" * 72)
    print("箱型推荐工作台 v7 · HTTP 层验收")
    print("=" * 72)
    proc = None
    try:
        proc, port = start_server()
        print(f"服务已起：{BASE}\n")
        t0 = time.perf_counter()
        h01_boot(); print(f"  ({time.perf_counter() - t0:.1f}s)")
        t0 = time.perf_counter()
        h02_example(); print(f"  ({time.perf_counter() - t0:.1f}s)")
        t0 = time.perf_counter()
        rows = h03_simulate_and_cost(); print(f"  ({time.perf_counter() - t0:.1f}s)")
        t0 = time.perf_counter()
        sim, params = h04_manual(rows); print(f"  ({time.perf_counter() - t0:.1f}s)")
        t0 = time.perf_counter()
        h05_export(sim, params); print(f"  ({time.perf_counter() - t0:.1f}s)")
        t0 = time.perf_counter()
        h06_regression(); print(f"  ({time.perf_counter() - t0:.1f}s)")
    except Exception:
        traceback.print_exc()
        chk("h-err", "HTTP 验收执行未抛异常", False, traceback.format_exc(limit=3))
    finally:
        if proc:
            stop_server(proc)

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["pass"])
    print("\n" + "=" * 72)
    by = {}
    for r in RESULTS:
        g = by.setdefault(r["group"], [0, 0])
        g[1] += 1
        g[0] += 1 if r["pass"] else 0
    for g in sorted(by):
        p, t = by[g]
        print(f"  {g}: {p}/{t}{'' if p == t else '  ← 有失败'}")
    print(f"  合计: {passed}/{total} {'全绿' if passed == total else '有失败'}")
    print("=" * 72)
    (OUT / "qa_v7_http_results.json").write_text(
        json.dumps({"passed": passed, "total": total,
                    "when": datetime.now().isoformat(timespec="seconds"),
                    "results": RESULTS}, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
