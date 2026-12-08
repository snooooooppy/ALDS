# -*- coding: utf-8 -*-
"""工作台 v6 独立验收脚本（工程师自检 + QA 复用）。

用法::

    python qa_v6_check.py               # 跑完全部 6 组（t00..t06）
    python qa_v6_check.py --group t01   # 只跑某一组
结果：output/qa_v6_results.json + 控制台摘要。

**首行硬断言（V6-04）**：``volume_sim.py`` / ``boxrec.py`` / ``run_volume_sim.py``
三个冻结文件的 sha256 必须与 v5 基线逐字节一致，不一致直接 ``SystemExit``——
这是「零回归」的第一道闸门，任何 v6 改动都不得触碰领域层。

与 ``qa_v5_check.py`` / ``qa_v5_http.py`` 分离：v5 的既有断言原样保留、
零修改，v6 的口径（5 sheet、段级重算、三成本、14 列块、50 条示例）在本脚本里验。
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import io
import json
import os
import sys
import threading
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

import boxrec as B
import run_volume_sim as R
import v5_schema as SCH
import v5_adapter as ADP
import workbench as W
import workbench_blocks as BL
import workbench_cost as CC
import workbench_export as E
import workbench_samples as SM

# ---- 冻结基线（v5 交付，任一变化即阻断） ----
FROZEN_SHA256 = {
    "volume_sim.py": "c88e5050476d04c0c5a570aa24941f91fab04fa39bce8589e62d52a73325629b",
    "boxrec.py": "bfc1681daa08f57f57e08ab7d4039b45487811aacb6de87bba28d6f370f427dc",
    "run_volume_sim.py": "adb13eafd22d46942b326688712fb795e42c660a589f585fc81a5fd2f322f101",
}
# ---- v5 的 35 列（逐项硬编码：任何增删改列都会在这里红） ----
EXPECTED_COLUMNS = (
    "提交人", "方案编号", "中心编号（如：01， 02）", "物流部审核修改项", "收货中心SAP编号",
    "药物名称", "药物SAP编码", "运输温区", "最小包装单位",
    "数量（不拆盒发货，单只产品请注意数量）", "指定包装批次（AP开头）",
    "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）", "到货时间",
    "特殊要求（无特殊要求就不填）", "医院所在城市", "医院名称", "医院地址",
    "第一收货人（收货人名字）", "第一收货人电话", "Backup收货人", "Backup联系方式",
    "申请单附件（需上传已批准版本--PDF）", "医院是否要求药物编码连号",
    "医院对药物效期要求", "提交时间", "更新时间", "创建人", "创建人.部门",
    "创建人.部门树", "创建人.直属上级", "创建人.职位", "创建人.邮箱", "更新人",
    "唯一值", "父记录",
)
DATA_FREEZE_TS = datetime(2026, 12, 8, 0, 0, 0)   # v6 开工时刻（data/** 必须早于此）

RESULTS = []


def chk(cid, name, cond, detail=""):
    """记录一条断言（``cid`` 形如 ``t01-01``，便于按组统计）。"""
    rec = {"id": cid, "group": cid.split("-")[0], "name": name,
           "pass": bool(cond), "detail": str(detail)}
    RESULTS.append(rec)
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def frozen_gate():
    """零回归首闸：三个领域层文件字节未变。"""
    ok = True
    for name, expect in FROZEN_SHA256.items():
        got = sha256(ROOT / name)
        ok = ok and got == expect
        chk(f"t00-frozen-{name}", f"{name} sha256 与 v5 基线一致", got == expect, got)
    if not ok:
        print("！！领域层文件被改动，阻断交付（V6-04）")
        raise SystemExit(2)


def ctx_and_sim(params=None):
    """取一份 (ctx, rate_index, sim) 三元组，供各组复用（内置样本）。"""
    p = params or {"alpha": "0.80"}
    ctx, _cfg = W.build_ctx(p)
    ri = B.build_rate_index(ctx["rates"], [], [])
    sim = W.simulate(dict(p))
    return ctx, ri, sim


def zone_units(sim, oid):
    """``{zone_id: unit_id}``——跨度/段配对只许用映射，禁止下标或字符串排序。"""
    return {u["zone_id"]: u["unit_id"] for u in sim["result"]["units"]
            if u["order_id"] == oid}


# ======================================================================
# t00 — 零回归前置
# ======================================================================
def t00():
    frozen_gate()
    chk("t00-01", "ORDER_COLUMNS 仍为 35 列且逐项与 v5 一致",
        tuple(SCH.ORDER_COLUMNS) == EXPECTED_COLUMNS,
        f"n={len(SCH.ORDER_COLUMNS)}")
    files = [p for p in (ROOT / "data").rglob("*") if p.is_file()]
    newest = max((p.stat().st_mtime for p in files), default=0)
    chk("t00-02", "prototype/data/** 未被改动（mtime 全部早于 v6 开工）",
        len(files) == 22 and datetime.fromtimestamp(newest) < DATA_FREEZE_TS,
        f"files={len(files)} newest={datetime.fromtimestamp(newest).isoformat()}")
    sel = W.selftest()
    chk("t00-03", "selftest 29/29 未降", sel["passed"] == 29 and sel["total"] == 29,
        f"{sel['passed']}/{sel['total']}")
    chk("t00-04", "demo 回归 35/35 未降",
        (sel["demo"]["passed"], sel["demo"]["total"]) == (35, 35), sel["demo"])
    chk("t00-05", "扩展性 5/5 未降",
        (sel["extensibility"]["passed"], sel["extensibility"]["total"]) == (5, 5),
        sel["extensibility"])
    chk("t00-06", "backup 解析 7/7 未降",
        sel["backup_passed"] == sel["backup_total"] == 7,
        f"{sel['backup_passed']}/{sel['backup_total']}")
    chk("t00-07", "快照 sha256 前 16 位仍为 72a9527bc8d83ce5",
        sel["snapshot_sha256"][:16] == "72a9527bc8d83ce5", sel["snapshot_sha256"][:16])
    chk("t00-08", "selftest 增 v6 分组且四组齐备",
        set(sel.get("v6") or {}) == {"coverage", "segments", "cost", "blocks"},
        sorted((sel.get("v6") or {}).keys()))
    for k, v in (sel.get("v6") or {}).items():
        chk(f"t00-v6-{k}", f"selftest.v6.{k} 全绿",
            all(x["pass"] for x in v) and bool(v), f"{sum(1 for x in v if x['pass'])}/{len(v)}")


# ======================================================================
# t01 — 段级重算（D1/A-01~A-08）
# ======================================================================
def t01():
    ctx, ri, sim = ctx_and_sim()
    result = sim["result"]
    c0 = result["comparisons"][0]
    oid = c0["order_id"]
    zmap = zone_units(sim, oid)
    segs = [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 1},
            {"unit_id": zmap["Z_15_25"], "box_id": "BX28", "n_boxes": 1}]

    r0 = json.loads(json.dumps(result, ensure_ascii=False))
    o0 = ADP.reprice_order_segments(r0, oid, segs, ri, ctx["volume_map"],
                                    R.B.RuleConfig(), supplier_id="S2")
    chk("t01-01", "P001 两温区基线 = 864.90（585.90 + 279.00）",
        o0.total_amount == "864.90", o0.total_amount)
    chk("t01-02", "段金额逐段等于 单价×箱数 的四舍五入",
        {s.zone_id: (s.amount, s.unit_price) for s in o0.segments}
        == {"Z_2_8": ("585.90", "585.90"), "Z_15_25": ("279.00", "279.00")},
        [(s.zone_id, s.amount, s.unit_price) for s in o0.segments])

    r1 = json.loads(json.dumps(result, ensure_ascii=False))
    o1 = ADP.reprice_order_segments(
        r1, oid, [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3}],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
    chk("t01-03", "只改 2-8℃ 箱数 3 → 2036.70（≠ 两段都乘 3 的 2594.7）",
        o1.total_amount == "2036.70", o1.total_amount)
    chk("t01-04", "未指定段保持原值只参与求和（15~25℃ 仍 279.00）",
        [s.amount for s in o1.segments if s.zone_id == "Z_15_25"] == ["279.00"],
        [(s.zone_id, s.amount) for s in o1.segments])

    r2 = json.loads(json.dumps(result, ensure_ascii=False))
    o2 = ADP.reprice_order_segments(
        r2, oid, [{"unit_id": zmap["Z_15_25"], "box_id": "BX56", "n_boxes": 1}],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
    chk("t01-05", "只改 15~25℃ 箱型 → 2-8℃ 段金额不变、整票 948.60",
        [s.amount for s in o2.segments if s.zone_id == "Z_2_8"] == ["585.90"]
        and o2.total_amount == "948.60", o2.total_amount)

    r3 = json.loads(json.dumps(result, ensure_ascii=False))
    o3 = ADP.reprice_order_segments(
        r3, oid,
        [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3},
         {"unit_id": zmap["Z_15_25"], "box_id": "BX56", "n_boxes": 2}],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
    chk("t01-06", "两段同改 → 两段独立求和（1757.70 + 725.40）",
        o3.total_amount == "2483.10", o3.total_amount)

    before = B.canonical_json(result)
    try:
        ADP.reprice_order_segments(
            result, oid, [{"unit_id": zmap["Z_15_25"], "box_id": "BX290",
                           "n_boxes": 1}],
            ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
        chk("t01-07", "无报价箱型 → 抛 RecalcRejected", False, "未抛异常")
    except ADP.RecalcRejected as exc:
        chk("t01-07", "无报价箱型 → RecalcRejected(NO_RATE_FOR_BOX)",
            exc.code == "NO_RATE_FOR_BOX", f"{exc.code}/{exc.message}")
        chk("t01-08", "失败零写入：canonical_json(result) 前后逐字节相同",
            B.canonical_json(result) == before, "changed")
        chk("t01-09", "对外文案统一为「该箱型在 15~25℃ 无报价」",
            exc.message == "该箱型在 15~25℃ 无报价", exc.message)
        chk("t01-10", "成因写入 detail.cause（NO_BAND_MAPPING）",
            exc.detail.get("cause") == "NO_BAND_MAPPING", exc.detail.get("cause"))

    bad = [0, -1, "abc", "3.5", "", None]
    codes = []
    for v in bad:
        try:
            ADP.reprice_order_segments(
                json.loads(json.dumps(result, ensure_ascii=False)), oid,
                [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": v}],
                ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
            codes.append("OK")
        except ADP.RecalcRejected as exc:
            codes.append(exc.code)
    chk("t01-11", "箱数非法 6 种变体全部 N_BOXES_INVALID",
        set(codes) == {"N_BOXES_INVALID"}, codes)

    r4 = json.loads(json.dumps(result, ensure_ascii=False))
    o4 = ADP.reprice_order_segments(
        r4, oid, [{"zone_id": "Z_15_25", "box_id": "BX28", "n_boxes": 1}],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2")
    chk("t01-12", "只给 zone_id 也能反查到段（B1 兜底）", o4.total_amount == "864.90",
        o4.total_amount)

    r5 = json.loads(json.dumps(result, ensure_ascii=False))
    patch = ADP.reprice_single_order(r5, oid, "BX56", 2, ri, ctx["volume_map"],
                                     R.B.RuleConfig())
    chk("t01-13", "v5 兼容包装仍返回 OrderPatch（六字段集合不变）",
        set(patch.__dataclass_fields__) == {"order_id", "amount", "dispatch_rows",
                                            "manually_adjusted", "saved_at",
                                            "other_orders_unchanged"},
        sorted(patch.__dataclass_fields__))
    chk("t01-14", "包装语义 = 每段同箱型同箱数（BX56×2 逐段求和）",
        patch.amount == "1560.00", patch.amount)

    # A-06：只改箱数时该票全部完整方案都要重算
    before_amts = {p["supplier_id"]: p["total_amount"] for p in c0["proposals"]
                   if p["complete"]}
    r6 = json.loads(json.dumps(result, ensure_ascii=False))
    o6 = ADP.reprice_order_segments(
        r6, oid, [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 3}],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id=c0["selected_supplier"])
    after_amts = {p.supplier_id: p.total_amount for p in o6.proposals if p.complete}
    chk("t01-15", "A-06 只改箱数 → 该票全部完整方案金额都变",
        set(after_amts) == set(before_amts)
        and all(after_amts[k] != before_amts[k] for k in after_amts),
        f"{before_amts} → {after_amts}")
    chk("t01-16", "A-06 best/worst = 重算后逐方案 min/max",
        Decimal(o6.best) == min(Decimal(v) for v in after_amts.values())
        and Decimal(o6.worst) == max(Decimal(v) for v in after_amts.values()),
        (o6.best, o6.worst))
    chk("t01-17", "改箱数后其他订单逐字节不变",
        ADP._others_snapshot(r6, oid) == ADP._others_snapshot(result, oid), "changed")

    # 三成本真源自证（P001 + 全无方案构造）
    one = CC.summarize_costs(result, sim["order_ids"])
    chk("t01-18", "summarize_costs: best=810.00 / worst=954.00 / covered=1",
        (one.best, one.worst, one.covered, one.total) == ("810.00", "954.00", 1, 1),
        (one.best, one.worst, one.covered, one.total))
    empty = {"comparisons": [{"order_id": "X1", "proposals": [
        {"supplier_id": "S1", "complete": False, "total_amount": None}],
        "selected_supplier": "S1"}], "rejects": [], "excluded": []}
    ce = CC.summarize_costs(empty, ["X1"])
    chk("t01-19", "全无完整方案 → comparable=False 且 best 归零",
        ce.comparable is False and ce.best == "0.00" and ce.no_plan == 1,
        (ce.comparable, ce.best, ce.no_plan))
    rows = CC.summary_rows(one)
    chk("t01-20", "summary_rows 7 行、第 2 列表头「金额（元）／票数」",
        len(rows) == 7 and rows[0][1] == "金额（元）／票数", rows[0])
    chk("t01-21", "summary_rows 接受 dict 形态（导出端同源）",
        CC.summary_rows(json.loads(json.dumps(dataclasses.asdict(one),
                                              ensure_ascii=False)))[1][1] == one.best, "")


# ======================================================================
# t02 — 14 列块装配 + 50 条示例（D5/D7）
# ======================================================================
def t02():
    ctx, ri, sim = ctx_and_sim()
    result = sim["result"]
    blocks = sim["order_blocks"]
    # v7 更新（R4）：结果页去掉「方案编号」「中心编号」，块改为 12 列，
    # 本断言随之由 14 改 12；块结构其余断言（跨度/配对/单价/金额）一律不动。
    chk("t02-01", "BLOCK_COLUMNS 恰为 12 列（v7 R4 去掉方案编号/中心编号）",
        len(BL.BLOCK_COLUMNS) == 12, BL.BLOCK_COLUMNS)
    chk("t02-02", "块数 == 订单数", len(blocks) == len(result["comparisons"]),
        (len(blocks), len(result["comparisons"])))
    b0 = blocks[0]
    chk("t02-03", "首块段跨度合计 == 行数（P001 为 [2,1]）",
        sum(s["row_span"] for s in b0["segments"]) == len(b0["rows"])
        and [s["row_span"] for s in b0["segments"]] == [2, 1],
        [s["row_span"] for s in b0["segments"]])
    chk("t02-04", "段 row_start 指向的行温区与段一致（映射配对，非下标排序）",
        all(b0["rows"][s["row_start"] - 1]["zone_label"] == s["zone_label"]
            for s in b0["segments"]),
        [(s["zone_label"], s["row_start"]) for s in b0["segments"]])
    chk("t02-05", "温区首现顺序：2-8℃ 在前、15~25℃ 在后（禁字典序）",
        [s["zone_id"] for s in b0["segments"]] == ["Z_2_8", "Z_15_25"],
        [s["zone_id"] for s in b0["segments"]])
    # v7 更新（R4）：12 列下合并键由 {AE,J,N} 改为 {AC,H,L}
    chk("t02-06", "合并列 AC/H/L 的 rowspan 都等于行数",
        all(b0["rowspan"][k] == len(b0["rows"]) for k in ("AC", "H", "L")),
        b0["rowspan"])
    chk("t02-07", "H 列保留原始中文温区（不做内部码替换）",
        [r["zone_label"] for r in b0["rows"]] == ["2-8℃", "2-8℃", "15~25℃"],
        [r["zone_label"] for r in b0["rows"]])
    chk("t02-08", "整票金额 = 选中方案金额（A-10）",
        b0["total_amount"] == next(p["total_amount"] for p in result["comparisons"][0]
                                   ["proposals"]
                                   if p["supplier_id"] == b0["supplier_id"]),
        b0["total_amount"])
    chk("t02-09", "段单箱金额与 rate_index 逐段相等（A-09）",
        all(Decimal(s["amount"]) == (Decimal(s["unit_price"])
                                    * Decimal(s["n_boxes"])).quantize(Decimal("0.01"))
            for s in b0["segments"] if s["n_boxes"]),
        [(s["box_id"], s["unit_price"], s["amount"]) for s in b0["segments"]])
    chk("t02-10", "box_options 含 has_rate / reason 字段",
        all({"box_id", "has_rate", "reason"} <= set(o)
            for s in b0["segments"] for o in s["box_options"]),
        "")
    # v7 更新：v7 块新增 assign/box_catalog 等字段，其取值依赖「可见供应商」与
    # 「人工放行集合」，因此这里与生产调用点一样传入这两项参数。
    chk("t02-11", "build_one_block 与 build_order_blocks 逐字节同值",
        B.canonical_json(BL.build_one_block(
            b0["order_id"], result, ctx["raw_orders"], W._names_from_ctx(ctx),
            ctx["zone_registry"], ctx["geo_index"], ctx["volume_map"], ri,
            ctx["allowed_by_zone"], ctx["capacity_source_map"],
            region_dict=ctx.get("region_dict") or {},
            default_origin=ctx.get("default_origin") or "苏州",
            released=CC.released_orders(result),
            visible_suppliers=ctx["suppliers"]))
        == B.canonical_json(b0), "diff")

    data = SM.build_sample_orders50()
    rep = SM.coverage_report()
    chk("t02-12", "50 条示例：50 票 / 64 行 / 11 类 / 每类条数与 PRD 一致",
        len(data["tags"]) == 50 and len(data["rows"]) == 64
        and rep["ok"] is True and len(rep["actual"]) == 11, rep["actual"])
    chk("t02-13", "50 条表头严格等于 ORDER_COLUMNS（标签不入 35 列）",
        tuple(data["rows"][0].keys()) == EXPECTED_COLUMNS
        and all("场景标签" not in r for r in data["rows"]),
        len(data["rows"][0]))
    chk("t02-14", "50 条订单号唯一",
        len({SCH.order_key(r) for r in data["rows"]}) == 50,
        len({SCH.order_key(r) for r in data["rows"]}))
    checks = SM.assert_coverage(behavior=True)
    chk("t02-15", "assert_coverage(behavior=True) 12/12 全绿",
        all(c["pass"] for c in checks) and len(checks) == 12,
        f"{sum(1 for c in checks if c['pass'])}/{len(checks)}"
        + ("" if all(c["pass"] for c in checks)
           else " FAIL=" + ",".join(c["name"] for c in checks if not c["pass"])))


# ======================================================================
# t03 — HTTP 接口层（起服务实测）
# ======================================================================
def _start_server():
    """在 18765 起不来时自动顺延（与 workbench.main 同策略）。"""
    for port in range(18765, 18785):
        try:
            srv = W.Server(("127.0.0.1", port), W.Handler)
        except OSError:
            continue
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv, port
    raise RuntimeError("18765–18784 端口均不可用")


def _http(port, path, body=None, raw=False):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=None if body is None else json.dumps(body, ensure_ascii=False).encode(),
        headers={} if body is None else {"Content-Type": "application/json"},
        method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            blob = r.read()
            return (r.status, blob) if raw else (r.status, json.loads(blob))
    except urllib.error.HTTPError as exc:
        blob = exc.read()
        if raw:
            return exc.code, blob
        try:
            return exc.code, json.loads(blob)
        except Exception:
            return exc.code, {"ok": False, "error": blob[:200].decode("utf-8", "replace")}


def t03():
    srv, port = _start_server()
    try:
        st, j = _http(port, "/api/ping")
        chk("t03-01", "GET /api/ping → version=6",
            st == 200 and j["data"]["version"] == 6, j.get("data"))
        st, j = _http(port, "/api/simulate", {"alpha": "0.80"})
        sim = j["data"]
        res = sim["result"]
        oid = res["comparisons"][0]["order_id"]
        zmap = {u["zone_id"]: u["unit_id"] for u in res["units"] if u["order_id"] == oid}
        segs = [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 1},
                {"unit_id": zmap["Z_15_25"], "box_id": "BX28", "n_boxes": 1}]
        chk("t03-02", "/api/simulate 增 order_blocks / cost_summary / order_ids",
            len(sim["order_blocks"]) == len(res["comparisons"])
            and "best" in sim["cost_summary"] and len(sim["order_ids"]) >= 1,
            (len(sim["order_blocks"]), len(res["comparisons"])))

        # 切供应商 → 前端把 base_result 的 selected_supplier 改掉
        st, j = _http(port, "/api/recalc_order",
                      {"order_id": oid, "supplier_id": "S2", "base_result": res})
        sw = j["data"]
        chk("t03-03", "recalc 切供应商 → switched=True / state=clean / 其他票零触碰",
            st == 200 and sw["switched"] is True
            and sw["block"]["status"]["state"] == "clean"
            and sw["other_orders_unchanged"] is True,
            (st, sw.get("switched"), sw["block"]["status"]["state"]))
        res2 = json.loads(json.dumps(res, ensure_ascii=False))
        for c in res2["comparisons"]:
            if c["order_id"] == oid:
                c["selected_supplier"] = "S2"
                for p in c["proposals"]:
                    p["is_selected"] = p["supplier_id"] == "S2"

        # A-11 快路径
        elapsed = []
        for _ in range(3):
            st, j = _http(port, "/api/recalc_order",
                          {"order_id": oid, "base_result": res2, "segments": segs})
            rc = j["data"]
            elapsed.append(int(rc["elapsed_ms"]))
        chk("t03-04", "A-11 带 base_result：段级金额 864.90、无 slow_path",
            st == 200 and rc["total_amount"] == "864.90" and "slow_path" not in rc,
            (st, rc.get("total_amount"), rc.get("slow_path")))
        chk("t03-05", "A-11 快路径 elapsed_ms < 50（3 次取最小值）",
            min(elapsed) < 50, elapsed)

        # A-11 慢路径
        st, j = _http(port, "/api/recalc_order", {"order_id": oid, "segments": segs})
        sl = j["data"]
        chk("t03-06", "A-11 无 base_result → slow_path=true（S1 的 BX130+BX28 = 930.00）",
            st == 200 and sl.get("slow_path") is True
            and sl["total_amount"] == "930.00",
            (st, sl.get("slow_path"), sl.get("total_amount")))

        # A-12 无报价箱型
        st, j = _http(port, "/api/recalc_order",
                      {"order_id": oid, "base_result": res2,
                       "segments": [{"unit_id": zmap["Z_15_25"], "box_id": "BX290",
                                     "n_boxes": 1}]})
        chk("t03-07", "A-12 无报价箱型 → 422 / NO_RATE_FOR_BOX / 含「无报价」与温区",
            st == 422 and j.get("code") == "NO_RATE_FOR_BOX"
            and "无报价" in str(j.get("error")) and "15~25" in str(j.get("error")),
            (st, j.get("code"), j.get("error")))
        chk("t03-08", "A-12 成因写 data.cause（NO_BAND_MAPPING）",
            (j.get("data") or {}).get("cause") == "NO_BAND_MAPPING", j.get("data"))

        # 其余 400 错误码
        cases = [
            ("t03-09", "N_BOXES_INVALID（0）", "N_BOXES_INVALID",
             {"order_id": oid, "base_result": res2,
              "segments": [{"unit_id": zmap["Z_2_8"], "box_id": "BX130", "n_boxes": 0}]}),
            ("t03-10", "N_BOXES_INVALID（'abc'）", "N_BOXES_INVALID",
             {"order_id": oid, "base_result": res2,
              "segments": [{"unit_id": zmap["Z_2_8"], "box_id": "BX130",
                            "n_boxes": "abc"}]}),
            ("t03-11", "ORDER_NOT_FOUND", "ORDER_NOT_FOUND",
             {"order_id": "NOPE-999", "base_result": res2}),
            ("t03-12", "PROPOSAL_NOT_FOUND", "PROPOSAL_NOT_FOUND",
             {"order_id": oid, "supplier_id": "S9", "base_result": res2}),
            ("t03-13", "UNIT_NOT_FOUND", "UNIT_NOT_FOUND",
             {"order_id": oid, "base_result": res2,
              "segments": [{"unit_id": "ghost#Z_9_9", "box_id": "BX130", "n_boxes": 1}]}),
        ]
        for cid, label, code, payload in cases:
            st, j = _http(port, "/api/recalc_order", payload)
            chk(cid, f"{label} → 400 / {code}",
                st == 400 and j.get("code") == code, (st, j.get("code")))

        # A-15 save_order 两形态
        st, j = _http(port, "/api/save_order",
                      {"order_id": oid, "base_result": res2, "segments": segs})
        sv = j["data"]
        chk("t03-14", "A-15 save_order(segments) → 864.90 且其他订单零触碰",
            st == 200 and sv["amount"] == "864.90"
            and sv["other_orders_unchanged"] is True, (st, sv.get("amount")))
        st, j = _http(port, "/api/save_order",
                      {"order_id": oid, "base_result": res2, "box_id": "BX56",
                       "n_boxes": 2})
        sv5 = j["data"]
        chk("t03-15", "v5 兼容形态 {box_id, n_boxes} 仍可用（S2 BX56×2 → 1450.80）",
            st == 200 and sv5["amount"] == "1450.80", (st, sv5.get("amount")))

        # 50 条示例上传口径 + 导出 5 sheet
        st, j = _http(port, "/api/sample_orders_50")
        rows50 = j["data"]["rows"]
        chk("t03-16", "/api/sample_orders_50 = 50 票 / 64 行", len(rows50) == 64,
            len(rows50))
        st, blob = _http(port, "/api/export", {"params": {"alpha": "0.80"}}, raw=True)
        chk("t03-17", "POST /api/export 产出 xlsx", st == 200 and blob[:2] == b"PK",
            (st, len(blob)))
        if blob[:2] == b"PK":
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
            chk("t03-18", "导出 5 sheet 且顺序正确",
                wb.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差",
                                  "成本汇总"], wb.sheetnames)
            wb.close()
        bad = dict(sim["cost_summary"])
        bad["best"] = "1.00"
        st, j = _http(port, "/api/export",
                      {"params": {"alpha": "0.80"}, "cost_summary": bad})
        chk("t03-19", "页面汇总与服务端不一致 → 409 COST_SUMMARY_MISMATCH",
            st == 409 and j.get("code") == "COST_SUMMARY_MISMATCH",
            (st, j.get("code")))
        st, j = _http(port, "/api/selftest", {})
        chk("t03-20", "/api/selftest 经 HTTP 仍 29/29 且带 v6 分组",
            st == 200 and j["data"]["passed"] == 29
            and set(j["data"].get("v6") or {}) == {"coverage", "segments", "cost",
                                                   "blocks"},
            (j["data"].get("passed"), sorted((j["data"].get("v6") or {}).keys())))
    finally:
        srv.shutdown()
        srv.server_close()


# ======================================================================
# t04 — 导出 5 sheet（D8/A-19）
# ======================================================================
def t04():
    import openpyxl
    import tempfile

    sim = W.simulate({"alpha": "0.80"})
    summary = sim["cost_summary"]
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "r.xlsx"
        E.result_workbook(p, sim)
        wb = openpyxl.load_workbook(p, data_only=True)
        chk("t04-01", "模拟结果 5 sheet（异常内容/比价情况/成本最优/成本最差/成本汇总）",
            wb.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"],
            wb.sheetnames)
        s3 = list(wb["成本最优"].iter_rows(values_only=True))
        s4 = list(wb["成本最差"].iter_rows(values_only=True))
        s5 = list(wb["成本汇总"].iter_rows(values_only=True))
        chk("t04-02", "sheet3 表尾合计 = summary.best（不对明细求和）",
            s3[-1][0] == "合计" and Decimal(str(s3[-1][2])) == Decimal(summary["best"]),
            (s3[-1], summary["best"]))
        chk("t04-03", "sheet4 表尾合计 = summary.worst",
            s4[-1][0] == "合计" and Decimal(str(s4[-1][2])) == Decimal(summary["worst"]),
            (s4[-1], summary["worst"]))
        chk("t04-04", "sheet5 = 7 行 6 指标",
            len(s5) == 7 and [r[0] for r in s5][1:] == [
                "最优选择成本", "当前方案成本", "最差选择成本", "当前与最优差额",
                "覆盖票数", "无可用方案票数"], [r[0] for r in s5])
        chk("t04-05", "sheet5 第 2 列表头「金额（元）／票数」",
            s5[0][1] == "金额（元）／票数", s5[0])
        chk("t04-06", "sheet5 金额三行 = summary.best/current/worst",
            [Decimal(str(s5[i][1])) for i in (1, 2, 3)]
            == [Decimal(summary[k]) for k in ("best", "current", "worst")],
            [s5[i][1] for i in (1, 2, 3)])
        chk("t04-07", "sheet5 覆盖票数行文案「覆盖 N/M 票」",
            s5[5][1] == f"覆盖 {summary['covered']}/{summary['total']} 票", s5[5][1])
        chk("t04-08", "sheet5 无可用方案行文案「N 票」",
            s5[6][1] == f"{summary['no_plan']} 票", s5[6][1])
        wb.close()

        # 预约单 3 sheet 仍零改动 + order_segments 生效
        p2 = Path(td) / "a.xlsx"
        E.appointment_workbook(p2, sim, sim["raw_orders"])
        wb2 = openpyxl.load_workbook(p2, data_only=True)
        chk("t04-09", "预约单仍 3 sheet",
            wb2.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"],
            wb2.sheetnames)
        hdr = [c.value for c in wb2["原订单推荐信息"][1]]
        chk("t04-10", "预约单表头 35 列 + 5 扩展列 = 40 列",
            len(hdr) == 40, len(hdr))
        wb2.close()


# ======================================================================
# t05 — 结果页重构（workbench.html 静态口径）
# ======================================================================
def t05():
    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    must = ["initBlocks(", "segMapFromBlock(", "orderBlockHtml(", "segCellsHtml(",
            "kpiHtml(", "costCard(", "renderCosts(", "renderResult(",
            "bindResultEvents(", "onSegBoxChange(", "onSegNChange(", "recalcOrder(",
            "switchSupplier(", "saveOneOrder(", "pendList(", "renderPendBar(",
            "interceptSave(", "savedSegList(", "stateTagHtml("]  # v7：R1 取消单独「载入 50 条」，改 loadExample(
    missing = [m for m in must if m not in html]
    chk("t05-01", "结果页重构所需函数全部存在（12 列块 + 成本卡 + 四态）",
        not missing, missing)
    gone = ["orderOverrides", "adjBar", "boxPlanTable", "selectPlan", "adjGet",
            "availableBoxes", "参数留痕", "箱型方案表"]
    left = [g for g in gone if g in html]
    chk("t05-02", "v5 的参数留痕卡 / 比价明细表 / 箱型方案表 / adjBar 已移除",
        not left, left)
    chk("t05-03", "S.recalcSeq 存在（过期响应按序号丢弃）", "recalcSeq" in html, "")
    chk("t05-04", "savedSegments 与四态字符串齐备（clean/dirty/saved/blocked）",
        "savedSegments" in html and all(s in html for s in
                                       ("'clean'", "'dirty'", "'saved'", "'blocked'")), "")
    chk("t05-05", "导出请求带 order_segments + cost_summary（三成本同源 & 409 前置）",
        "order_segments" in html and "cost_summary" in html, "")
    # v7 更新（R1/R3）：50 条示例并入唯一「载入示例」入口；320ms 防抖已按 R3 删除
    chk("t05-06", "唯一「载入示例」入口在（数据准备 + 参数页两处触发同一函数）",
        "data-load-example" in html and "function loadExample" in html
        and "/api/load_example" in html, "")
    chk("t05-07", "v5 既有交互保留（隐藏列 key / 默认 α=0.80）+ v7 取消自动重算（无 320ms 防抖）",
        "boxrec_v5_hidden_cols" in html and "0.80" in html
        and "markStale" in html and "function schedule" not in html, "")
    chk("t05-08", "页面无内部码直出风险字段（boxOptions 由后端给 has_rate）",
        "has_rate" in html, "")


# ======================================================================
# t06 — 收口
# ======================================================================
def t06():
    rows50 = SM.build_sample_orders50()["rows"]
    sim50 = W.simulate({"alpha": "0.80", "order_rows": rows50})
    cs = sim50["cost_summary"]
    chk("t06-01", "50 条三成本：total=50 / covered=36 / no_plan=3 / blocked=11",
        (cs["total"], cs["covered"], cs["no_plan"], cs["blocked"]) == (50, 36, 3, 11),
        (cs["total"], cs["covered"], cs["no_plan"], cs["blocked"]))
    chk("t06-02", "50 条 best=25143.26 / current=25143.26 / worst=30018.16",
        (cs["best"], cs["current"], cs["worst"])
        == ("25143.26", "25143.26", "30018.16"),
        (cs["best"], cs["current"], cs["worst"]))
    chk("t06-03", "36+3+11 恰好等于 50（三分类互斥且穷尽）",
        cs["covered"] + cs["no_plan"] + cs["blocked"] == 50, "")
    chk("t06-04", "覆盖度 11 类标签条数全部命中",
        SM.coverage_report()["ok"] is True, SM.coverage_report()["missing"])
    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    chk("t06-05", "README.md 已写 v6 变更说明",
        "v6" in (ROOT / "README.md").read_text(encoding="utf-8"), "")
    chk("t06-06", "页面标题为 v7", "工作台 v7" in html, "")
    chk("t06-07", "冻结文件二次校验（跑完全部用例后再验一次）",
        all(sha256(ROOT / n) == h for n, h in FROZEN_SHA256.items()), "")


GROUPS = {"t00": t00, "t01": t01, "t02": t02, "t03": t03,
          "t04": t04, "t05": t05, "t06": t06}


def main():
    ap = argparse.ArgumentParser(description="工作台 v6 独立验收")
    ap.add_argument("--group", default="", help="t00..t06，留空跑全部")
    ap.add_argument("--quiet", action="store_true", help="只打印失败项")
    args = ap.parse_args()
    names = [args.group] if args.group else list(GROUPS)
    t0 = time.perf_counter()
    for name in names:
        if name not in GROUPS:
            raise SystemExit(f"未知分组：{name}（可选 {list(GROUPS)}）")
        print(f"\n=== {name} ===")
        try:
            GROUPS[name]()
        except Exception:
            chk(f"{name}-fatal", f"{name} 组执行未抛异常", False,
                traceback.format_exc(limit=3).splitlines()[-1])
            traceback.print_exc()
    used = time.perf_counter() - t0
    p = sum(1 for r in RESULTS if r["pass"])
    payload = {"generated_at": datetime.now().isoformat(),
               "python": sys.version.split()[0], "elapsed_s": round(used, 2),
               "groups": {g: {"passed": sum(1 for r in RESULTS
                                            if r["group"] == g and r["pass"]),
                              "total": sum(1 for r in RESULTS if r["group"] == g)}
                          for g in GROUPS if any(r["group"] == g for r in RESULTS)},
               "passed": p, "total": len(RESULTS), "results": RESULTS,
               "frozen_sha256": {n: sha256(ROOT / n) for n in FROZEN_SHA256}}
    (OUT / "qa_v6_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 78)
    print(f"分组: " + "  ".join(f"{g}={v['passed']}/{v['total']}"
                               for g, v in payload["groups"].items()))
    print(f"汇总: {p}/{len(RESULTS)} 通过（{used:.1f}s）")
    for r in RESULTS:
        if not r["pass"]:
            print(f"  [FAIL] {r['id']} {r['name']} :: {r['detail']}")
    print(f"结果文件: {OUT / 'qa_v6_results.json'}")
    print("=" * 78)
    return 0 if p == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
