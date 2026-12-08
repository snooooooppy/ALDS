# -*- coding: utf-8 -*-
"""工作台 v7 独立验收脚本（工程师自检 + QA 复用）。

用法::

    python qa_v7_check.py               # 跑完全部组
    python qa_v7_check.py --group t01   # 只跑某一组（t01..t12）
    python qa_v7_check.py --quiet       # 只打印汇总

结果：``output/qa_v7_results.json`` + 控制台摘要。

**首行硬闸（T01）**：``volume_sim.py`` / ``boxrec.py`` / ``run_volume_sim.py``
三个冻结文件的 sha256 必须与 v6 交付基线逐字节一致，不一致直接 ``SystemExit``。
第二道闸是 ``data/**`` 22 个文件与 35 列定义——v7 全部改动都在
``prototype/`` 的适配层与界面层，任何一条越界都必须在这里红。

与 ``qa_v6_check.py`` / ``qa_v6_*.py`` **完全分离**：v6 四套脚本原样保留、
零修改；v7 的口径（12 列块、人工指定/人工填写单价、示例可见性、
``_universe`` 三成本、取消自动重算、批量）在本脚本里验。

T01（基线钉死）只做**只读取证**，不改任何产品代码：本组 12 条断言全部
记录「v6 交付态」的具体数字，后续任何一组只要把这些数字挪动就会红。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import sys
import time
import traceback
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
OUT.mkdir(exist_ok=True)
os.chdir(ROOT)

import boxrec as B                                        # noqa: E402
import run_volume_sim as R                                 # noqa: E402
import v5_adapter as ADP                                   # noqa: E402
import v5_schema as SCH                                    # noqa: E402
import workbench as W                                      # noqa: E402
import workbench_blocks as BL                              # noqa: E402
import workbench_cost as CC                                # noqa: E402
import workbench_samples as SM                             # noqa: E402

# ---- 冻结基线（v6 交付，任一变化即阻断） ----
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
DATA_FILE_COUNT = 22
DATA_FREEZE_TS = datetime(2026, 12, 9, 0, 0, 0)   # v7 开工时刻（data/** 必须早于此）
# ---- v6 交付态的三个硬数字（v7 第一优先级：一条不得下降） ----
V6_COSTS = {"best": "25143.26", "current": "25143.26", "worst": "30018.16"}
V6_COUNTS = {"covered": 36, "no_plan": 3, "blocked": 11, "total": 50}
V6_SNAPSHOT_PREFIX = "72a9527bc8d83ce5"
V6_SERVER_VERSION = 6
V6_BLOCK_COLUMNS = ["选择", "供应商", "申请人", "方案编号", "中心编号",
                    "SAP编码", "药品名称", "温区", "数量", "状态",
                    "推荐箱型", "箱数", "单箱金额", "整票金额"]
V7_BLOCK_COLUMNS = ["选择", "供应商", "申请人", "SAP编码", "药品名称", "温区",
                    "数量", "状态", "推荐箱型", "箱数", "单箱金额", "整票金额"]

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
    """零回归首闸：三个领域层文件字节未变（不一致直接终止）。"""
    bad = []
    for name, expect in FROZEN_SHA256.items():
        got = sha256(ROOT / name)
        if got != expect:
            bad.append(f"{name}={got[:16]}≠{expect[:16]}")
    if bad:
        print("！！领域层文件被改动，阻断交付：" + "；".join(bad))
        raise SystemExit(2)


def _sim50():
    """50 条示例全批模拟（v7 各组复用；纯内存，不写盘）。"""
    rows = SM.build_sample_orders50()["rows"]
    return W.simulate({"alpha": "0.80", "order_rows": rows}), rows


# ======================================================================
# t01 — 基线钉死（12 条，只读取证，不改产品代码）
# ======================================================================
def t01():
    frozen_gate()

    for name, expect in FROZEN_SHA256.items():
        got = sha256(ROOT / name)
        chk(f"t01-{list(FROZEN_SHA256).index(name) + 1:02d}",
            f"冻结文件 {name} sha256 与 v6 基线逐字节一致", got == expect, got[:16])

    files = [p for p in (ROOT / "data").rglob("*") if p.is_file()]
    newest = max((p.stat().st_mtime for p in files), default=0)
    chk("t01-04", f"data/** 仍为 {DATA_FILE_COUNT} 个文件且 mtime 早于 v7 开工",
        len(files) == DATA_FILE_COUNT
        and datetime.fromtimestamp(newest) < DATA_FREEZE_TS,
        f"files={len(files)} newest={datetime.fromtimestamp(newest).isoformat()}")

    chk("t01-05", "订单列定义仍为 35 列且逐项与 v5 一致",
        tuple(SCH.ORDER_COLUMNS) == EXPECTED_COLUMNS,
        f"n={len(SCH.ORDER_COLUMNS)}")
    chk("t01-06", f"SERVER_VERSION 仍为 {V6_SERVER_VERSION}（v7 不改号）",
        W.SERVER_VERSION == V6_SERVER_VERSION, W.SERVER_VERSION)
    # t01-07 / t01-08 是「基线闸门」：只允许两种合法状态——**完整 v6 基线**或
    # **完整 v7 目标态**。任何第三种（如列删了但合并键没改名、或键改了但列没删）
    # 都说明改动做了一半，必须红。这样 T01 在开工前后跑都有意义。
    cur_cols = list(BL.BLOCK_COLUMNS)
    v7_cols_ok = cur_cols == V7_BLOCK_COLUMNS
    v6_cols_ok = cur_cols == V6_BLOCK_COLUMNS
    chk("t01-07", "BLOCK_COLUMNS 为完整 v6 基线(14 列)或完整 v7 目标态(12 列)，无半成品",
        v6_cols_ok or v7_cols_ok,
        f"n={len(cur_cols)} · {'v7 已落地' if v7_cols_ok else ('v6 基线' if v6_cols_ok else '半成品!')}")

    sim, rows = _sim50()
    blocks = sim["order_blocks"]
    cur_keys = set(blocks[0]["rowspan"]) if blocks else set()
    v6_keys, v7_keys = {"AE", "J", "N"}, {"AC", "H", "L"}
    chk("t01-08", "块合并键为完整 v6 {AE,J,N} 或完整 v7 {AC,H,L}，无 undefined 残留",
        bool(blocks) and cur_keys in (v6_keys, v7_keys),
        f"{sorted(cur_keys)} · {'v7 已落地' if cur_keys == v7_keys else ('v6 基线' if cur_keys == v6_keys else '半成品!')}")

    cs = sim["cost_summary"]
    chk("t01-09", "50 条三成本保持 25143.26 / 25143.26 / 30018.16",
        (cs["best"], cs["current"], cs["worst"])
        == (V6_COSTS["best"], V6_COSTS["current"], V6_COSTS["worst"]),
        (cs["best"], cs["current"], cs["worst"]))
    chk("t01-10", "50 条票数分解保持 covered 36 / no_plan 3 / blocked 11 = 50",
        (cs["covered"], cs["no_plan"], cs["blocked"], cs["total"])
        == (V6_COUNTS["covered"], V6_COUNTS["no_plan"],
            V6_COUNTS["blocked"], V6_COUNTS["total"]),
        (cs["covered"], cs["no_plan"], cs["blocked"], cs["total"]))

    sel = W.selftest()
    ok_all = (sel["passed"] == sel["total"] == 29
              and sel["backup_passed"] == sel["backup_total"] == 7
              and sel["demo"]["passed"] == sel["demo"]["total"] == 35
              and sel["extensibility"]["passed"] == sel["extensibility"]["total"] == 5)
    chk("t01-11", "四条原断言保持 29/29 + 7/7 + 35/35 + 5/5 全绿", ok_all,
        f"{sel['passed']}/{sel['total']} · {sel['backup_passed']}/{sel['backup_total']}"
        f" · {sel['demo']['passed']}/{sel['demo']['total']}"
        f" · {sel['extensibility']['passed']}/{sel['extensibility']['total']}")

    v6 = sel.get("v6") or {}
    groups_ok = bool(v6) and all(all(x["pass"] for x in v) for v in v6.values() if v)
    chk("t01-12", f"快照 sha256 前 16 位仍为 {V6_SNAPSHOT_PREFIX}，selftest.v6 四组全绿",
        sel["snapshot_sha256"][:16] == V6_SNAPSHOT_PREFIX and groups_ok,
        f"{sel['snapshot_sha256'][:16]} · v6组={sorted(v6)}")


# ======================================================================
# t02 — 三成本 v7 口径（全集 best/worst + 人工票）
# ======================================================================
def t02():
    sim, rows = _sim50()
    result, cs = sim["result"], sim["cost_summary"]
    ids = sim["order_ids"]

    uni = result.get("_universe") or {}
    chk("t02-01", "simulate 回传 _universe（只含 comparisons/excluded/rejects 三键）",
        set(uni) == {"comparisons", "excluded", "rejects"}, sorted(uni))
    chk("t02-02", "_universe 逐票供应商数 = 全集（不因勾选收缩）",
        all(len(c["proposals"]) == 3 for c in uni["comparisons"]),
        {len(c["proposals"]) for c in uni["comparisons"]})
    chk("t02-03", "_universe 不含人工单价/人工指定的任何字段",
        all("manual_quote" not in p for c in uni["comparisons"] for p in c["proposals"]),
        "无 manual_quote")

    # R8：只勾 S1 时 best/worst 仍是全集口径（不随勾选变化）
    s1 = W.simulate({"alpha": "0.80", "order_rows": rows, "suppliers": ["S1"]})
    chk("t02-04", "只勾 S1 → current 变、best/worst 仍为全集口径 25143.26 / 30018.16",
        (s1["cost_summary"]["best"], s1["cost_summary"]["worst"])
        == ("25143.26", "30018.16")
        and s1["cost_summary"]["current"] != "25143.26",
        (s1["cost_summary"]["best"], s1["cost_summary"]["current"],
         s1["cost_summary"]["worst"]))
    chk("t02-05", "只勾 S1 时 _universe 仍含三家（勾选只影响 current）",
        all(len(c["proposals"]) == 3 for c in s1["result"]["_universe"]["comparisons"]),
        "三家齐备")

    a = CC.summarize_costs(result, ids, result["_universe"])
    b = CC.summarize_costs(result, ids)
    chk("t02-06", "第三参缺省退化为 result：与传 _universe 的差异仅 best/worst 口径",
        (a.covered, a.total, a.no_plan, a.blocked) == (b.covered, b.total, b.no_plan, b.blocked),
        (a.covered, b.covered))
    chk("t02-07", "summary 恒等式 covered + no_plan + blocked = total",
        a.covered + a.no_plan + a.blocked == a.total == 50,
        (a.covered, a.no_plan, a.blocked, a.total))
    chk("t02-08", "SUMMARY_FIELDS 未新增字段（仍 8 项、不含 manual_released）",
        CC.SUMMARY_FIELDS == ("best", "current", "worst", "gap", "covered",
                              "total", "no_plan", "blocked"),
        CC.SUMMARY_FIELDS)
    rows5 = CC.summary_rows(a)
    chk("t02-09", "成本汇总 7 行、第 2 列表头「金额（元）／票数」",
        len(rows5) == 7 and rows5[0][1] == "金额（元）／票数", rows5[0])
    chk("t02-10", "第 5 行说明列 =「计入成本的票数（含人工指定）」",
        rows5[5][2] == "计入成本的票数（含人工指定）", rows5[5])
    chk("t02-11", "第 5 行取值仍为「覆盖 N/M 票」（A-58 不改行结构）",
        rows5[5][1] == f"覆盖 {a.covered}/{a.total} 票", rows5[5][1])
    chk("t02-12", "manual_released 字段存在且无人工票时为 0",
        a.manual_released == 0 and "manual_released" in
        [f.name for f in __import__("dataclasses").fields(CC.CostSummary)],
        a.manual_released)

    # 人工票：进 current/covered，不进 best/worst
    ctx, _c = W.build_ctx({"alpha": "0.80", "order_rows": s1["raw_orders"]})
    ri = B.build_rate_index(ctx["rates"], [], [])
    r2 = json.loads(json.dumps(result, ensure_ascii=False))
    oid = "P132|1029|0010000032"
    rec = ADP.reprice_manual_order(
        r2, oid, [ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                                 n_boxes=2, unit_id=oid, origin_city="苏州",
                                 dest_city="北京")],
        ri, ctx["volume_map"], R.B.RuleConfig(), supplier_id="S2", order_ids=ids)
    c2 = CC.summarize_costs(r2, ids, result["_universe"])
    chk("t02-13", "人工票 covered 36→37、manual_released=1",
        (c2.covered, c2.manual_released) == (37, 1), (c2.covered, c2.manual_released))
    chk("t02-14", "人工票不进 best/worst：best 仍 25143.26、current 增加 1171.80",
        c2.best == "25143.26" and Decimal(c2.current) == Decimal("25143.26") + Decimal("1171.80"),
        (c2.best, c2.current))
    chk("t02-15", "人工票的 OrderCost.manual=True 且 reason 为「人工指定，金额不计入最优/最差」",
        next(o for o in c2.orders if o.order_id == oid).manual is True
        and next(o for o in c2.orders if o.order_id == oid).reason_cn
        == "人工指定，金额不计入最优/最差", "manual=True")
    chk("t02-16", "人工后恒等式仍成立 37+3+10=50",
        c2.covered + c2.no_plan + c2.blocked == 50,
        (c2.covered, c2.no_plan, c2.blocked))
    chk("t02-17", "released_orders 只含该票、is_blocked 对被放行票返回 False",
        CC.released_orders(r2) == {oid}
        and CC.is_blocked(oid, *CC.blocked_orders(r2), CC.released_orders(r2), False) is False,
        CC.released_orders(r2))
    chk("t02-18", "manual_ok：released 但金额为空 / 来源不明 → 不算已计费",
        CC.manual_ok({"total_amount": "", "manual_quote": {"released": True,
                                                           "source": "人工指定"}}) is False
        and CC.manual_ok({"total_amount": "1.00", "manual_quote": {"released": True,
                                                                   "source": "其他"}}) is False,
        "两例均 False")

    # ---- D-01 连带：差额「可比 / 不可比」判定（2026-12-08 独立 QA 发现） ----
    # best_scope = 有 best 值的票数；只有 covered == best_scope 时 gap 才是同一票集差额。
    chk("t02-19", "best_scope 数的是「有 best 值」的票数（人工 B 档无全集价不计入）",
        CC.best_scope(c2) == sum(1 for o in c2.orders if o.best not in (None, "")),
        CC.best_scope(c2))
    rows_ok = CC.summary_rows(c2)
    chk("t02-20", "覆盖票数 ≥ 最优基准时（人工票会多覆盖），差额行仍给数字、不误判为不可比",
        c2.covered >= CC.best_scope(c2) and "不可比" not in str(rows_ok[4][1]),
        (c2.covered, CC.best_scope(c2), rows_ok[4][1]))
    # 构造「只勾 S2」口径：当前覆盖 33 票、最优基准 36 票 → 差额必须走不可比
    c_short = CC.CostSummary(
        best="25143.26", current="14907.90", worst="30018.16", gap="-10235.36",
        covered=33, total=50, no_plan=3, blocked=14,
        incomplete_selected=0, comparable=True,
        orders=tuple(CC.OrderCost(f"X{i}", "2.50", "3.00", "2.25", True, "", True, 1, False)
                     for i in range(36)), manual_released=0)
    rows_short = CC.summary_rows(c_short)
    chk("t02-21", "覆盖 33 < 最优基准 36 时，差额行显示「不可比」而非负数字",
        "不可比" in str(rows_short[4][1]) and "-10235.36" not in str(rows_short[4][1]),
        rows_short[4][1])
    chk("t02-22", "不可比时第 5 行说明列同步改写（不再是「负值表示异常」）",
        rows_short[4][2] == "当前方案覆盖票数少于最优基准，差额不可直接比较",
        rows_short[4][2])


# ======================================================================
# t03 — 人工计价内核（A 档 / B 档 / 拒绝码 / 零写入）
# ======================================================================
def t03():
    sim, rows = _sim50()
    result = sim["result"]
    ids = sim["order_ids"]
    ctx, _c = W.build_ctx({"alpha": "0.80", "order_rows": rows})
    ri = B.build_rate_index(ctx["rates"], [], [])
    vm = ctx["volume_map"]

    def fresh():
        return json.loads(json.dumps(result, ensure_ascii=False))

    oid_a = "P132|1029|0010000032"       # A 档：SAP 未匹配，城市/温区有效
    oid_b = "P140|1031|0010000040"       # B 档：宁波无任何报价
    spec_a = ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                            n_boxes=2, unit_id=oid_a, origin_city="苏州",
                            dest_city="北京")
    r = fresh()
    before = B.canonical_json(r)
    rec = ADP.reprice_manual_order(r, oid_a, [spec_a], ri, vm,
                                   R.B.RuleConfig(), supplier_id="S2", order_ids=ids)
    chk("t03-01", "A 档：2 箱 × 585.90 = 1171.80（真实报价链路）",
        rec.total_amount == "1171.80", rec.total_amount)
    chk("t03-02", "A 档 manual_quote.source = 人工指定、released=True、单价留空",
        rec.manual_quote["source"] == "人工指定"
        and rec.manual_quote["released"] is True
        and rec.manual_quote["unit_price"] == "", rec.manual_quote["source"])
    chk("t03-03", "A 档段明细：unit_price 585.90 / amount 1171.80 / zone 2-8℃",
        rec.segments[0].unit_price == "585.90" and rec.segments[0].amount == "1171.80"
        and rec.segments[0].zone_label == "2-8℃",
        (rec.segments[0].unit_price, rec.segments[0].amount))
    chk("t03-04", "A 档写入后该票出现在 comparisons 里（合成最小壳，保序）",
        any(c["order_id"] == oid_a for c in r["comparisons"]), len(r["comparisons"]))
    chk("t03-05", "合成壳 complete 仍为 False（不改领域层结论）",
        next(p for p in next(c for c in r["comparisons"]
                             if c["order_id"] == oid_a)["proposals"]
             if p["supplier_id"] == "S2")["complete"] is False, False)
    chk("t03-06", "人工票 under_constraint=True 且 total_amount 非空",
        next(p for p in next(c for c in r["comparisons"]
                             if c["order_id"] == oid_a)["proposals"]
             if p["supplier_id"] == "S2")["under_constraint"] is True
        and next(p for p in next(c for c in r["comparisons"]
                                 if c["order_id"] == oid_a)["proposals"]
                 if p["supplier_id"] == "S2")["total_amount"] == "1171.80", "ok")
    chk("t03-07", "只重建该票预约单行（dispatch 出现该票 1 行、金额 1171.80）",
        [d for d in r["dispatch"] if d["order_id"] == oid_a]
        and Decimal(str(sum(Decimal(str(d["amount"]))
                            for d in r["dispatch"]
                            if d["order_id"] == oid_a))) == Decimal("1171.80"),
        [(d["box_id"], d["n_boxes"], d["amount"]) for d in r["dispatch"]
         if d["order_id"] == oid_a])
    chk("t03-08", "其他订单逐字节不变（other_orders_unchanged=True）",
        rec.other_orders_unchanged is True, rec.other_orders_unchanged)

    # B 档：人工填写单价
    r2 = fresh()
    spec_b = ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                            n_boxes=3, unit_id=oid_b, unit_price="500",
                            origin_city="苏州", dest_city="宁波")
    rec2 = ADP.reprice_manual_order(r2, oid_b, [spec_b], ri, vm,
                                    R.B.RuleConfig(), supplier_id="S2",
                                    order_ids=ids, missing_fields=["单价（元/箱）"])
    chk("t03-09", "B 档：人工单价 500 × 3 箱 = 1500.00（不查 rate_index）",
        rec2.total_amount == "1500.00", rec2.total_amount)
    chk("t03-10", "B 档 manual_quote.source = 人工填写单价 且留痕 missing_fields",
        rec2.manual_quote["source"] == "人工填写单价"
        and rec2.manual_quote["missing_fields"] == ["单价（元/箱）"],
        rec2.manual_quote["source"])
    chk("t03-11", "B 档 band_id / rate_id 为空（不伪造报价索引）",
        rec2.segments[0].band_id == "" and rec2.segments[0].rate_id == "",
        (rec2.segments[0].band_id, rec2.segments[0].rate_id))

    # 拒绝码与零写入
    cases = [
        ("MANUAL_ZONE_UNKNOWN", ADP.ManualSpec(group_id="", box_id="BX130",
                                               n_boxes=1, unit_id=oid_a)),
        ("MANUAL_BOX_REQUIRED", ADP.ManualSpec(zone_id="Z_2_8", group_id="G1",
                                               box_id="", n_boxes=1, unit_id=oid_a)),
        ("N_BOXES_INVALID", ADP.ManualSpec(zone_id="Z_2_8", group_id="G1",
                                           box_id="BX130", n_boxes=0, unit_id=oid_a)),
        ("MANUAL_UNIT_PRICE_INVALID", ADP.ManualSpec(zone_id="Z_2_8", group_id="G1",
                                                     box_id="BX130", n_boxes=1,
                                                     unit_id=oid_a, unit_price="-5")),
    ]
    got = []
    for code, sp in cases:
        rr = fresh()
        snap = B.canonical_json(rr)
        try:
            ADP.reprice_manual_order(rr, oid_a, [sp], ri, vm, R.B.RuleConfig(),
                                     supplier_id="S2")
            got.append("OK")
        except ADP.RecalcRejected as exc:
            got.append(exc.code)
            chk(f"t03-{12 + len(got)}_zero", f"{code} 拒绝时零写入",
                B.canonical_json(rr) == snap, code)
    chk("t03-12", "四种非法入参全部按码拒绝（温区/箱型/箱数/单价）",
        got == [c for c, _ in cases], got)

    rr = fresh()
    snap = B.canonical_json(rr)
    try:
        ADP.reprice_manual_order(
            rr, oid_b, [ADP.ManualSpec(zone_id="Z_2_8", group_id="G1", box_id="BX130",
                                       n_boxes=1, unit_id=oid_b, unit_price="")],
            ri, vm, R.B.RuleConfig(), supplier_id="S2")
        chk("t03-17", "B 档漏填单价 → NO_RATE_FOR_BOX（不填 0、不回退查价）", False, "未抛")
    except ADP.RecalcRejected as exc:
        chk("t03-17", "B 档漏填单价 → NO_RATE_FOR_BOX（不填 0、不回退查价）",
            exc.code == "NO_RATE_FOR_BOX" and B.canonical_json(rr) == snap,
            f"{exc.code}/{exc.message}")
    chk("t03-18", "manual_need_text 四个错误码都有中文且含中文标点/汉字",
        all(len(ADP.manual_need_text(c)) > 8
            and any("\u4e00" <= ch <= "\u9fff" for ch in ADP.manual_need_text(c))
            for c in ("MANUAL_ZONE_UNKNOWN", "MANUAL_SEGMENT_INCOMPLETE",
                      "MANUAL_UNIT_PRICE_REQUIRED", "CITY_INVALID")), "四码齐备")

    # 多段（双温区票）：箱型/线路一律取该票**已有选中方案**的真实箱型，保证有报价
    multi = [c for c in result["comparisons"]
             if len([u for u in result["units"] if u["order_id"] == c["order_id"]]) == 2
             and len(CC._priced(c["proposals"])) > 0]
    cm = multi[0]
    oid_m = cm["order_id"]
    units_m = [u for u in result["units"] if u["order_id"] == oid_m]
    zm = {u["zone_id"]: u for u in units_m}
    line_by_unit = {str(ln.get("unit_id")): ln
                    for p in cm["proposals"] if p.get("supplier_id") == cm["selected_supplier"]
                    for ln in (p.get("lines") or [])}
    segs_m = []
    for u in units_m:
        ln = line_by_unit.get(u["unit_id"]) or {}
        box = (ln.get("boxes") or [{}])[0].get("box_id") or ""
        segs_m.append(ADP.ManualSpec(zone_id=u["zone_id"], group_id=ln.get("group_id") or "",
                                     box_id=box, n_boxes=1, unit_id=u["unit_id"],
                                     origin_city=ln.get("origin_city") or "苏州",
                                     dest_city=ln.get("dest_city") or "北京"))
    r3 = fresh()
    rec3 = ADP.reprice_manual_order(
        r3, oid_m, segs_m, ri, vm, R.B.RuleConfig(),
        supplier_id=cm["selected_supplier"], order_ids=ids)
    chk("t03-19", "双温区票两段独立计价后求和（段数=2、金额=段金额之和）",
        len(rec3.segments) == 2
        and Decimal(rec3.total_amount) == sum(Decimal(s.amount) for s in rec3.segments),
        (len(rec3.segments), rec3.total_amount))
    chk("t03-20", "双温区票 dispatch 出现两行且 zone 各不相同",
        len({d["zone_id"] for d in rec3.dispatch_rows}) == 2,
        [d["zone_id"] for d in rec3.dispatch_rows])
    rr = fresh()
    # 两段同温区 Z_2_8：**必须都带 origin/dest**，否则第一段就会因缺线路
    # 先抛 NO_RATE_FOR_BOX，走不到重复检测（本用例验的是重复温区，不是缺价）。
    _dup_ok = dict(zone_id="Z_2_8", group_id="G1", unit_id=zm["Z_2_8"],
                   origin_city="苏州", dest_city="北京")
    try:
        ADP.reprice_manual_order(
            rr, oid_m,
            [ADP.ManualSpec(box_id="BX130", n_boxes=1, **_dup_ok),
             ADP.ManualSpec(box_id="BX28", n_boxes=1, **_dup_ok)],
            ri, vm, R.B.RuleConfig(), supplier_id="S2")
        chk("t03-21", "同一温区重复赋值 → MANUAL_DUPLICATE_ZONE", False, "未抛")
    except ADP.RecalcRejected as exc:
        chk("t03-21", "同一温区重复赋值 → MANUAL_DUPLICATE_ZONE",
            exc.code == "MANUAL_DUPLICATE_ZONE", exc.code)
    chk("t03-22", "OrderRecalc 保留 v6 全部字段并新增 manual_quote/released",
        set(ADP.OrderRecalc.__dataclass_fields__) == {
            "order_id", "supplier_id", "segments", "total_amount", "proposals",
            "best", "worst", "constraint_incomplete", "dispatch_rows",
            "manually_adjusted", "saved_at", "other_orders_unchanged",
            "manual_quote", "released"}, sorted(ADP.OrderRecalc.__dataclass_fields__))
    chk("t03-23", "v6 的 reprice_order_segments / reprice_single_order 签名未变",
        "supplier_id" in ADP.reprice_order_segments.__code__.co_varnames
        and ADP.reprice_single_order.__code__.co_argcount == 7, "签名稳定")


GROUPS = {"t01": t01, "t02": t02, "t03": t03}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", default="", help="只跑某一组，如 t01")
    ap.add_argument("--quiet", action="store_true", help="只打印汇总")
    a = ap.parse_args()
    names = [a.group] if a.group else list(GROUPS)
    print("=" * 72)
    print("箱型推荐工作台 v7 独立验收")
    print("=" * 72)
    for n in names:
        fn = GROUPS.get(n)
        if fn is None:
            print(f"  !! 未知分组 {n}")
            continue
        print(f"\n--- {n} ---")
        t0 = time.perf_counter()
        try:
            fn()
        except SystemExit:
            raise
        except Exception:
            traceback.print_exc()
            chk(f"{n}-err", f"{n} 执行未抛异常", False, traceback.format_exc(limit=2))
        print(f"  ({time.perf_counter() - t0:.1f}s)")

    total = len(RESULTS)
    passed = sum(1 for r in RESULTS if r["pass"])
    print("\n" + "=" * 72)
    by_group = {}
    for r in RESULTS:
        g = by_group.setdefault(r["group"], [0, 0])
        g[1] += 1
        g[0] += 1 if r["pass"] else 0
    for g in sorted(by_group):
        p, t = by_group[g]
        print(f"  {g}: {p}/{t}{'' if p == t else '  ← 有失败'}")
    print(f"  合计: {passed}/{total} {'全绿' if passed == total else '有失败'}")
    print("=" * 72)
    (OUT / "qa_v7_results.json").write_text(
        json.dumps({"passed": passed, "total": total,
                    "when": datetime.now().isoformat(timespec="seconds"),
                    "results": RESULTS}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
