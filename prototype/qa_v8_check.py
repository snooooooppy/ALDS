# -*- coding: utf-8 -*-
"""工作台 v8 专项验收（后端 in-process，零网络、零第三方依赖）。

覆盖用户三条反馈对应的修复：
* 问题 1：多温区逐温区指定、候选箱型按供应商/订单城市计算；
* 问题 2：P132/P134 保存后块可读回、已放行票可再次修改（A/B 两档）；
* P143：一行两温区拆成多行、逐温区指定；
* W-2：无 comparison 的票块状态与成本汇总同源；
* 批量底层：多温区票按温区逐段重算、其他订单零触碰。

运行：``cd prototype && python qa_v8_check.py``
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

import boxrec as B
import v5_adapter as ADP
import workbench as W
import workbench_blocks as BL
import workbench_cost as CC

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
RESULTS = []


def chk(cid, name, cond, detail=""):
    RESULTS.append({"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)})
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def _base():
    rows = W.sample_orders_50()["rows"]
    params = {"suppliers": ["S1", "S2", "S3"], "default_origin_city": "苏州",
              "alpha": "0.80", "order_rows": rows}
    sim = W.simulate(params)
    return rows, params, sim


def _rec(base, params, oid, **kw):
    body = {"order_id": oid, "params": params, "base_result": base}
    body.update(kw)
    r = W.recalc_order(body)
    if r.get("result_comparisons") is not None:
        base["comparisons"] = copy.deepcopy(r["result_comparisons"])
    return r


def _segs(block):
    return [(s["zone_id"], s["box_id"], int(s["n_boxes"]), s["unit_price"])
            for s in block["segments"]]


def t01_blocks(sim):
    print("\n=== t01 块装配：多温区/候选/拆分/W-2 ===")
    blocks = {b["plan_no"]: b for b in sim["order_blocks"]}
    p132, p134, p143 = blocks["P132"], blocks["P134"], blocks["P143"]

    chk("t01-01", "P132 单温区无发运单元：候选箱型全部有报价（不再全「无报价」）",
        p132["segments"][0]["box_options"]
        and all(o["has_rate"] for o in p132["segments"][0]["box_options"]),
        [(o["box_id"], o["has_rate"]) for o in p132["segments"][0]["box_options"]])
    chk("t01-02", "P132 assign 按 S1 下发候选且 requires_price=false",
        p132["assign"]["mode"] == "box"
        and p132["assign"]["requires_price"] is False
        and all(o["has_rate"] for o in
                p132["assign"]["box_by_supplier"]["S1"]["Z_2_8"]),
        p132["assign"]["mode"])
    chk("t01-03", "P134 第二温区（15~25℃）保持原发运单元与金额",
        any(s["zone_id"] == "Z_15_25" and s["box_id"] == "BX28"
            and s["amount"] == "260.40" for s in p134["segments"]),
        _segs(p134))
    chk("t01-04", "P134 Z_2_8 占位段候选按订单城市（南京）计算、全部有报价",
        all(o["has_rate"] for o in p134["segments"][0]["box_options"]),
        [(o["box_id"], o["has_rate"]) for o in p134["segments"][0]["box_options"]])
    chk("t01-05", "P134 assign 两个温区都下发当前值",
        [c["zone_id"] for c in p134["assign"]["current"]] == ["Z_2_8", "Z_15_25"],
        p134["assign"]["current"])
    chk("t01-06", "P143 一行两温区拆成两行展示",
        len(p143["rows"]) == 2
        and [r["zone_label"] for r in p143["rows"]] == ["2-8℃", "15~25℃"],
        [(r["zone_label"], r["qty_text"]) for r in p143["rows"]])
    chk("t01-07", "P143 拆成两个可编辑段，候选都有报价",
        len(p143["segments"]) == 2
        and all(s["editable"] for s in p143["segments"])
        and all(all(o["has_rate"] for o in s["box_options"])
                for s in p143["segments"]),
        _segs(p143))
    chk("t01-08", "P143 异常说明明确「已拆成多行」",
        "拆成多行" in p143["anomaly"]["text"], p143["anomaly"]["text"])
    chk("t01-09", "W-2：P143 块状态=红级阻断（与成本汇总同源）",
        p143["status"]["text"] == "红级阻断", p143["status"]["text"])
    chk("t01-10", "P143 在成本汇总里计入 blocked",
        next(o for o in sim["cost_summary"]["orders"]
             if o["order_id"] == p143["order_id"])["reason_cn"] == "红级阻断",
        "blocked")
    chk("t01-11", "P115 普通多温区票仍是两行两段、状态完整",
        len(p115 := blocks["P115"]["rows"]) == 2
        and len(blocks["P115"]["segments"]) == 2
        and blocks["P115"]["status"]["text"] == "完整",
        len(blocks["P115"]["segments"]))


def t02_manual(rows, params, sim):
    print("\n=== t02 人工指定/已放行修改（P132/P134/P143/P145） ===")
    base = copy.deepcopy(sim["result"])
    best0, worst0 = sim["cost_summary"]["best"], sim["cost_summary"]["worst"]
    p132, p134 = "P132|1029|0010000032", "P134|1029|0010000034"
    p143, p145 = "P143|1032|0010000043", "P145|1032|0010000045"

    r = _rec(base, params, p132, manual={
        "segments": [{"zone_id": "Z_2_8", "box_id": "BX130", "n_boxes": 1,
                      "unit_price": ""}], "supplier_id": "S1"})
    chk("t02-01", "P132 首次人工指定：630.00 且块内段可读回",
        r["total_amount"] == "630.00"
        and _segs(r["block"]) == [("Z_2_8", "BX130", 1, "630.00")],
        (r["total_amount"], _segs(r["block"])))
    chk("t02-02", "P132 状态=人工指定·已计入、来源=人工指定",
        r["block"]["status"]["text"] == "人工指定·已计入"
        and (r.get("manual_quote") or {}).get("source") == "人工指定",
        r["block"]["status"]["text"])
    r2 = _rec(base, params, p132, segments=[
        {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 2}])
    chk("t02-03", "P132 已放行后内联改箱型/箱数：按真实报价重算且仍已计入",
        r2["total_amount"] == "600.00"
        and r2["block"]["status"]["text"] == "人工指定·已计入"
        and r2.get("released") is True,
        (r2["total_amount"], r2["block"]["status"]["text"]))
    r3 = W.save_order({"order_id": p132, "params": params, "base_result": base,
                       "segments": [{"zone_id": "Z_2_8", "box_id": "BX56",
                                     "n_boxes": 1}]})
    chk("t02-04", "P132 已放行后保存（只带段）：金额 390 且仍已计入",
        r3["amount"] == "390.00" and r3["released"] is True
        and _segs(r3["block"]) == [("Z_2_8", "BX56", 1, "390.00")],
        (r3["amount"], _segs(r3["block"])))
    chk("t02-05", "P132/P134 人工金额不污染 best/worst",
        r3["cost_summary"]["best"] == best0
        and r3["cost_summary"]["worst"] == worst0,
        (r3["cost_summary"]["best"], r3["cost_summary"]["worst"]))

    base2 = copy.deepcopy(sim["result"])
    r = _rec(base2, params, p134, manual={
        "segments": [
            {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": ""},
            {"zone_id": "Z_15_25", "box_id": "BX28", "n_boxes": 1, "unit_price": ""}],
        "supplier_id": "S2"})
    chk("t02-06", "P134 两温区分别指定：520.80（260.40×2）",
        r["total_amount"] == "520.80"
        and _segs(r["block"]) == [("Z_2_8", "BX28", 1, "260.40"),
                                  ("Z_15_25", "BX28", 1, "260.40")],
        (r["total_amount"], _segs(r["block"])))
    r2 = _rec(base2, params, p134, segments=[
        {"zone_id": "Z_2_8", "box_id": "BX56", "n_boxes": 2}])
    chk("t02-07", "P134 只改 Z_2_8：另一温区保留、金额=338.52×2+260.40",
        r2["total_amount"] == "937.44"
        and _segs(r2["block"]) == [("Z_2_8", "BX56", 2, "338.52"),
                                   ("Z_15_25", "BX28", 1, "260.40")],
        (r2["total_amount"], _segs(r2["block"])))
    r3 = W.save_order({"order_id": p134, "params": params, "base_result": base2,
                       "segments": [{"zone_id": "Z_2_8", "box_id": "BX56", "n_boxes": 2}]})
    chk("t02-08", "P134 已放行后保存仍保留两温区",
        r3["released"] is True and len(r3["block"]["segments"]) == 2
        and _segs(r3["block"])[1] == ("Z_15_25", "BX28", 1, "260.40"),
        _segs(r3["block"]))

    base3 = copy.deepcopy(sim["result"])
    r = _rec(base3, params, p143, manual={
        "segments": [
            {"zone_id": "Z_2_8", "box_id": "BX28", "n_boxes": 1, "unit_price": ""},
            {"zone_id": "Z_15_25", "box_id": "BX28", "n_boxes": 2, "unit_price": ""}],
        "supplier_id": "S1"})
    chk("t02-09", "P143 两温区分别指定：900.00（300+300×2）",
        r["total_amount"] == "900.00"
        and _segs(r["block"]) == [("Z_2_8", "BX28", 1, "300.00"),
                                  ("Z_15_25", "BX28", 2, "300.00")],
        (r["total_amount"], _segs(r["block"])))
    chk("t02-10", "P143 放行后 covered+1、blocked-1",
        r["cost_summary"]["covered"] == 37
        and r["cost_summary"]["blocked"] == 10,
        (r["cost_summary"]["covered"], r["cost_summary"]["blocked"]))
    r2 = _rec(base3, params, p143, segments=[
        {"zone_id": "Z_2_8", "box_id": "BX56", "n_boxes": 1}])
    chk("t02-11", "P143 已放行后只改一段：另一段保留",
        r2["total_amount"] == "990.00"
        and _segs(r2["block"]) == [("Z_2_8", "BX56", 1, "390.00"),
                                   ("Z_15_25", "BX28", 2, "300.00")],
        (r2["total_amount"], _segs(r2["block"])))

    base4 = copy.deepcopy(sim["result"])
    r = _rec(base4, params, p145, manual={
        "segments": [{"zone_id": "Z_2_8", "box_id": "BX130", "n_boxes": 2,
                      "unit_price": "400"}], "supplier_id": "S1",
        "order_fields": {"医院所在城市": "南京市"},
        "missing_fields": ["单价（元/箱）"]})
    chk("t02-12", "P145 未知温区补齐后块展示正确温区与人工单价",
        r["total_amount"] == "800.00"
        and r["block"]["rows"][0]["zone_label"] == "2-8℃"
        and _segs(r["block"]) == [("Z_2_8", "BX130", 2, "400.00")],
        (r["total_amount"], r["block"]["rows"], _segs(r["block"])))
    chk("t02-13", "P145 保存人工单价来源=人工填写单价",
        (r.get("manual_quote") or {}).get("source") == "人工填写单价",
        (r.get("manual_quote") or {}).get("source"))

    base5 = copy.deepcopy(sim["result"])
    r = _rec(base5, params, "P136|1030|0010000036", manual={
        "segments": [{"zone_id": "Z_2_8", "box_id": "BX130", "n_boxes": 3,
                      "unit_price": "500"}], "supplier_id": "S1",
        "order_fields": {"医院所在城市": "苏州市"}})
    chk("t02-14", "P136 省份城市补齐后块用修正城市、保留人工单价",
        r["block"]["assign"]["dest_city"] == "苏州"
        and (r["block"].get("manual") or {}).get("unit_price") == "500.00",
        r["block"]["assign"]["dest_city"])


def t03_batch_backend(rows, params, sim):
    print("\n=== t03 批量底层：按温区逐段重算、其他订单零触碰 ===")
    base = copy.deepcopy(sim["result"])
    blocks = {b["plan_no"]: b for b in sim["order_blocks"]}
    # P115/P116/P119 都是两温区完整票；把两段都改成该票候选里有报价的箱型
    cases = ["P115", "P116", "P119"]
    ok_all, other_ok = True, True
    details = []
    for plan in cases:
        b = blocks[plan]
        segs = []
        for s in b["segments"]:
            if not s["zone_id"]:
                continue
            pick = next((o["box_id"] for o in s["box_options"] if o["has_rate"]), "")
            segs.append({"zone_id": s["zone_id"], "box_id": pick,
                         "n_boxes": max(1, s["n_boxes"] or 1)})
        r = _rec(base, params, b["order_id"], segments=segs)
        ok_all = ok_all and r["block"]["status"]["text"] == "完整"
        other_ok = other_ok and r.get("other_orders_unchanged") is True
        details.append((plan, r["total_amount"], r["block"]["status"]["text"]))
    chk("t03-01", "多温区票两段一起批量改箱型：状态完整、金额重算",
        ok_all, details)
    chk("t03-02", "批量逐票重算不触碰其他订单", other_ok, other_ok)


def t04_frozen():
    print("\n=== t04 零回归：冻结文件哈希 ===")
    expect = {
        "volume_sim.py": "c88e5050476d04c0c5a570aa24941f91fab04fa39bce8589e62d52a73325629b",
        "boxrec.py": "bfc1681daa08f57f57e08ab7d4039b45487811aacb6de87bba28d6f370f427dc",
        "run_volume_sim.py": "adb13eafd22d46942b326688712fb795e42c660a589f585fc81a5fd2f322f101",
    }
    for name, want in expect.items():
        got = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
        chk("t04-" + name, f"{name} 字节未变", got == want, got[:16])


def main():
    rows, params, sim = _base()
    t01_blocks(sim)
    t02_manual(rows, params, sim)
    t03_batch_backend(rows, params, sim)
    t04_frozen()
    passed = sum(1 for r in RESULTS if r["pass"])
    total = len(RESULTS)
    print("\n" + "=" * 70)
    print(f"  v8 专项: {passed}/{total} 通过")
    print("=" * 70)
    OUT.mkdir(exist_ok=True)
    (OUT / "qa_v8_results.json").write_text(
        json.dumps({"passed": passed, "total": total, "results": RESULTS},
                   ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
