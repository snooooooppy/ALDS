# -*- coding: utf-8 -*-
"""跑测试数据，验证 B1 / B2 / B3 / B5 四条拍板口径是否真正落地。

用法：python run_demo.py
产出：output/ 下的推荐结果、供应商比价、预约单、导入报告、未纳入清单、批次快照、验证断言。
所有测试数据均为模拟数据，仅用于验证功能可用性。
"""
from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from common import TEMPLATE_COLUMNS, read_table, write_csv, read_xlsx_rows
import boxrec as B

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
QUOTES = DATA / "quotes"
OUT = ROOT / "output"


# ---------------------------------------------------------------------------
# 加载（应用层 IO；领域层 boxrec.py 保持纯函数）
# ---------------------------------------------------------------------------
def load_all():
    cfg = B.RuleConfig()
    region_rows = read_table(DATA / "区域字典.csv")
    region_dict = {r["raw_city"]: r["standard_city"] for r in region_rows}

    zone_rows = read_table(DATA / "业务温区字典.csv")
    zone_registry = B.build_zone_registry(zone_rows)

    box_rows = read_table(DATA / "具名箱型目录.csv")
    box_ids = [r["box_id"] for r in box_rows]

    cap_rows = read_table(DATA / "项目箱型容量矩阵.csv")
    zb_rows = read_table(DATA / "温区允许箱型.csv")
    allowed_by_zone = {}
    for r in zb_rows:
        allowed_by_zone.setdefault(r["zone_id"], set()).add(r["box_id"])

    bvm_rows = read_table(DATA / "箱型体积档映射.csv")
    volume_map = {(r["supplier_id"], r["price_zone_group_id"], r["box_id"]):
                  r["volume_band_id"] for r in bvm_rows}

    band_rows = read_table(DATA / "体积档.csv")
    band_ids = {r["volume_band_id"] for r in band_rows}

    orders = read_table(DATA / "测试订单.csv")

    rates = []
    quote_headers = {}
    for f in sorted(list(QUOTES.glob("*.csv")) + list(QUOTES.glob("*.xlsx"))):
        rows = read_table(f)
        if f.suffix == ".xlsx":
            sheets = read_xlsx_rows(f)
            header = [str(x).strip() for x in sheets[0][0]] if sheets else []
        else:
            from common import read_csv_rows
            header = [str(x).strip() for x in read_csv_rows(f)[0]]
        quote_headers[f.name] = header
        for i, r in enumerate(rows, 2):
            r["_file"] = f.name
            r["_row"] = i
            rates.append(r)

    manual = []
    for i, r in enumerate(read_table(DATA / "人工补录费率.csv"), 2):
        r["_file"] = "人工补录费率.csv"
        r["_row"] = i
        manual.append(r)

    suppliers = sorted({r["supplier_id"] for r in rates} |
                       {r["supplier_id"] for r in manual})
    return dict(cfg=cfg, region_dict=region_dict, zone_registry=zone_registry,
                zone_rows=zone_rows, box_ids=box_ids, cap_rows=cap_rows,
                allowed_by_zone=allowed_by_zone, volume_map=volume_map,
                band_rows=band_rows, band_ids=band_ids, orders=orders,
                rates=rates, manual=manual, suppliers=suppliers,
                quote_headers=quote_headers)


def capacities_for(unit, ctx):
    allowed = ctx["allowed_by_zone"].get(unit["zone_id"], set())
    return {r["box_id"]: int(r["max_qty"]) for r in ctx["cap_rows"]
            if r["project_id"] == unit["project_id"] and r["box_id"] in allowed}


# ---------------------------------------------------------------------------
# 主流程（每次调用都新建 issues，保证可复现）
# ---------------------------------------------------------------------------
def run_pipeline(ctx, manual_selection_map=None):
    cfg = ctx["cfg"]
    issues = []
    units, excluded = B.build_ship_units(ctx["orders"], cfg, ctx["region_dict"],
                                         issues, ctx["zone_registry"])
    rate_index = B.build_rate_index(ctx["rates"], ctx["manual"], issues)

    plans_by_unit = {}
    for u in units:
        plan = B.choose_boxes(u["qty"], capacities_for(u, ctx), cfg)
        if plan is None:
            issues.append(B.mkissue("box_capacity", u["unit_id"], "NO_FEASIBLE_BOX",
                                    "FATAL", u["qty"], "至少一个可行箱型方案",
                                    "红级阻断该发运单元"))
            continue
        plans_by_unit[u["unit_id"]] = plan

    by_order = {}
    for u in units:
        if u["unit_id"] in plans_by_unit:
            by_order.setdefault(u["order_id"], []).append(u)

    comparisons = []
    for oid in sorted(by_order):
        c = B.compare_suppliers(
            by_order[oid], plans_by_unit, ctx["suppliers"], ctx["volume_map"],
            rate_index, cfg, issues,
            manual_selection=(manual_selection_map or {}).get(oid),
            order_id=oid)
        comparisons.append(c)

    dispatch = []
    for c in comparisons:
        dispatch.extend(B.build_dispatch(c, cfg))

    inputs = {
        "region_dict": ctx["region_dict"],
        "zone_registry_keys": sorted(ctx["zone_registry"].keys()),
        "box_ids": ctx["box_ids"],
        "cap_rows": ctx["cap_rows"],
        "allowed_by_zone": {k: sorted(v) for k, v in ctx["allowed_by_zone"].items()},
        "volume_map": {str(k): v for k, v in ctx["volume_map"].items()},
        "orders": ctx["orders"],
        "rates": ctx["rates"],
        "manual": ctx["manual"],
        "manual_selection_map": manual_selection_map or {},
    }
    snapshot = B.freeze_snapshot(cfg, inputs, rate_index, issues)

    result = {
        "batch": snapshot,
        "units": [{k: str(v) if isinstance(v, Decimal) else v for k, v in u.items()}
                  for u in units],
        "plans": {k: {"boxes": v["boxes"], "n_boxes": v["n_boxes"],
                      "load_rate": str(v["load_rate"])}
                  for k, v in plans_by_unit.items()},
        "comparisons": comparisons,
        "dispatch": dispatch,
        "excluded": excluded,
        "issues": [asdict(i) for i in issues],
        "quote_headers": ctx["quote_headers"],
    }
    return result


# ---------------------------------------------------------------------------
# 验证断言
# ---------------------------------------------------------------------------
def verify(ctx, result, result2):
    checks = []

    def chk(name, cond, detail=""):
        checks.append({"name": name, "pass": bool(cond), "detail": detail})

    cmps = {c["order_id"]: c for c in result["comparisons"]}
    units = result["units"]
    issues = result["issues"]
    codes = {i["code"] for i in issues}
    dispatch = result["dispatch"]

    # --- A 组：模板与多供应商接入（B5 前置） ---
    headers_ok = all(h == TEMPLATE_COLUMNS for h in ctx["quote_headers"].values())
    chk("A1 所有供应商报价表头与统一模板完全一致（含 .xlsx 上传）", headers_ok,
        f"报价文件 {len(ctx['quote_headers'])} 份：{list(ctx['quote_headers'])}")
    chk("A2 供应商 >= 3 家且含新增供应商 S3", len(ctx["suppliers"]) >= 3
        and "S3" in ctx["suppliers"], f"供应商={ctx['suppliers']}")

    # --- B1：具名箱型建模 + 体积档字段保留 + 映射开关 ---
    all_box_ok = all(b["box_id"] in ctx["box_ids"]
                     for c in result["comparisons"] for p in c["proposals"]
                     for ln in p["lines"] for b in ln["boxes"])
    chk("B1-1 选箱结果全部是具名箱型目录中的 box_id", all_box_ok,
        f"具名箱型={ctx['box_ids']}")
    priced = [ln for c in result["comparisons"] for p in c["proposals"]
              for ln in p["lines"] if ln["amount"] is not None]
    band_ok = all(ln["band_id"] and set(ln["band_id"].split(",")) <= ctx["band_ids"]
                  for ln in priced)
    chk("B1-2 有金额的行同时保留体积档字段 band_id", band_ok,
        f"有金额行数={len(priced)}")
    s2_o001 = next(p for p in cmps["O001"]["proposals"] if p["supplier_id"] == "S2")
    chk("B1-3 box_volume_map 缺失 -> 不出金额、方案不完整",
        (not s2_o001["complete"]) and any("MAPPING_MISSING" in r
                                          for r in s2_o001["incomplete_reasons"]),
        f"S2/O001 原因={s2_o001['incomplete_reasons']}")
    s2_in_dispatch = [d for d in dispatch if d["supplier_id"] == "S2"
                      and d["order_id"] == "O001"]
    chk("B1-4 映射缺失的方案不出预约单", len(s2_in_dispatch) == 0)

    # --- B2：逐温区 + 法规禁混合 + 单票多温区拆分 ---
    u1 = next(u for u in units if u["order_id"] == "O001")
    u2 = next(u for u in units if u["order_id"] == "O002")
    chk("B2-1 同报价组(G1)同价但不同温区 -> zone_id 必须不同",
        u1["group_id"] == u2["group_id"] and u1["zone_id"] != u2["zone_id"],
        f"O001={u1['zone_id']}/{u1['group_id']}, O002={u2['zone_id']}/{u2['group_id']}")
    raised = False
    try:
        B.try_merge(u1, u2)
    except B.CrossZoneMergeForbidden as e:
        raised = "不可人工放行" in str(e)
    chk("B2-2 跨温区合并抛法规级异常且不可人工放行", raised)
    chk("B2-3 can_merge 对不同温区返回 False", not B.can_merge(u1, u2))
    o004_units = [u for u in units if u["order_id"] == "O004"]
    chk("B2-4 单票多温区拆成多个独立发运单元",
        len(o004_units) == 2 and len({u["zone_id"] for u in o004_units}) == 2,
        f"O004 单元={[u['unit_id'] + ':' + u['zone_id'] for u in o004_units]}")
    chk("B2-5 预约单每行都带 zone_id（逐温区为不可关闭的分组键）",
        all(d["zone_id"] for d in dispatch))
    chk("B2-6 MULTI_ZONE_SPLIT 显式告警", "MULTI_ZONE_SPLIT" in codes)

    # --- B3：默认苏州 + 逐票 override + 人工补录 ---
    chk("B3-1 未指定起点时默认苏州且留痕 default",
        u1["origin_city"] == "苏州" and u1["origin_source"] == "default")
    u3 = next(u for u in units if u["order_id"] == "O003")
    u10 = next(u for u in units if u["order_id"] == "O010")
    chk("B3-2 逐票修改起点生效且留痕 override",
        u3["origin_city"] == "上海" and u3["origin_source"] == "override"
        and u10["origin_city"] == "宁波" and u10["origin_source"] == "override",
        f"O003={u3['origin_city']}, O010={u10['origin_city']}")
    manual_lines = [p for c in result["comparisons"] for pr in c["proposals"]
                    for ln in pr["lines"] for p in ln["parts"]
                    if p["rate_source"] == "manual"]
    chk("B3-3 线路缺价时人工补录费率被纳入且留痕", len(manual_lines) >= 2,
        f"人工补录命中行={len(manual_lines)}")
    chk("B3-4 报价表没有的起点类别(宁波)也能人工补录后纳入",
        any(d["order_id"] == "O010" and d["origin_city"] == "宁波" for d in dispatch))

    # --- B5：多供应商并列 + 推荐最低价 + 人工选定 + 一票不拆 ---
    all_three = all(len(c["proposals"]) == len(ctx["suppliers"])
                    for c in result["comparisons"])
    chk("B5-1 每票都并列展示全部供应商方案（含不完整方案）", all_three,
        f"每票方案数={len(ctx['suppliers'])}")
    rec_ok = True
    for c in result["comparisons"]:
        elig = [p for p in c["proposals"] if p["complete"]]
        if elig:
            best = min(elig, key=lambda p: (Decimal(p["total_amount"]),
                                            p["supplier_id"]))["supplier_id"]
            rec_ok &= (c["recommended_supplier"] == best)
    chk("B5-2 推荐供应商 = 完整方案中总运费最低者", rec_ok)
    o004 = cmps["O004"]
    chk("B5-3 人工选定可覆盖推荐且留痕 manual",
        o004["selection_source"] == "manual"
        and o004["selected_supplier"] != o004["recommended_supplier"],
        f"O004 推荐={o004['recommended_supplier']} 人工选定={o004['selected_supplier']}")
    one_supplier = all(len({ln["supplier_id"] for ln in p["lines"]}) == 1
                       for c in result["comparisons"] for p in c["proposals"])
    chk("B5-4 一票订单不拆给不同供应商（每个方案单一 supplier_id）", one_supplier)
    disp_by_order = {}
    for d in dispatch:
        disp_by_order.setdefault(d["order_id"], set()).add(d["supplier_id"])
    chk("B5-5 预约单中同一订单只出现一家供应商",
        all(len(v) == 1 for v in disp_by_order.values()))
    incomplete_shown = any((not p["complete"]) and p["incomplete_reasons"]
                           for c in result["comparisons"] for p in c["proposals"])
    chk("B5-6 不完整方案仍并列展示并标注原因、不参与推荐", incomplete_shown)

    # --- 零静默 / 显式报错 ---
    for code in ("NON_NUMERIC_PRICE", "DUPLICATE_RATE", "SURCHARGE_NOT_CONSUMED",
                 "PROVINCE_LEVEL_NOT_CITY", "CITY_UNMAPPED", "NO_ROUTE_PRICE",
                 "MAPPING_MISSING"):
        chk(f"零静默-{code} 显式报错", code in codes)
    zero_price = [ln for c in result["comparisons"] for p in c["proposals"]
                  for ln in p["lines"] if ln["amount"] is not None
                  and Decimal(ln["amount"]) <= 0]
    chk("零静默-文本占位没有被当成 0 或相邻值", len(zero_price) == 0)
    chk("零静默-省级/未登记城市红级阻断且不进任何方案",
        {"O011", "O012"} <= {e["order_id"] for e in result["excluded"]}
        and not any(ln["order_id"] in ("O011", "O012")
                    for c in result["comparisons"] for p in c["proposals"]
                    for ln in p["lines"]))

    # --- 可复现 ---
    chk("可复现-同输入两次运行 canonical_json 字节级一致",
        B.canonical_json(result) == B.canonical_json(result2))
    chk("可复现-冻结快照含 rule_version/rate_id_list/inputs_sha256",
        all(k in result["batch"] for k in
            ("rule_version", "engine_version", "rate_id_list",
             "inputs_sha256", "snapshot_sha256")))
    chk("可复现-法规硬约束写进快照且为 True",
        result["batch"]["cross_zone_merge_forbidden"] is True
        and result["batch"]["one_order_one_supplier"] is True)

    # --- 交付物非空 ---
    chk("交付-预约单有输出且每行都有金额", len(dispatch) > 0
        and all(d["amount"] for d in dispatch), f"预约单行数={len(dispatch)}")
    return checks


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------
def export(ctx, result, checks):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "推荐结果.json").write_text(B.canonical_json(result), encoding="utf-8")
    (OUT / "批次快照.json").write_text(
        json.dumps(result["batch"], ensure_ascii=False, indent=2), encoding="utf-8")

    cmp_rows = []
    for c in result["comparisons"]:
        for p in c["proposals"]:
            cmp_rows.append([
                c["order_id"], p["supplier_id"],
                "完整" if p["complete"] else "不完整",
                p["total_amount"] or "",
                "是" if p["is_recommended"] else "",
                "是" if p["is_selected"] else "",
                c["selection_source"], ";".join(p["incomplete_reasons"]),
            ])
    write_csv(OUT / "供应商比价.csv", cmp_rows,
              header=["订单号", "供应商", "方案状态", "整票总价", "推荐", "选定",
                      "选定来源", "不完整原因"])

    write_csv(OUT / "预约单.csv",
              [[d["order_id"], d["supplier_id"], d["business_date"], d["zone_id"],
                d["origin_city"], d["dest_city"], d["unit_id"], d["box_id"],
                d["n_boxes"], d["band_id"], d["amount"], d["origin_source"]]
               for d in result["dispatch"]],
              header=["订单号", "供应商", "业务日期", "温区", "始发城市", "目的城市",
                      "发运单元", "具名箱型", "箱数", "体积档", "金额", "起点来源"])

    write_csv(OUT / "发运单元.csv",
              [[u["unit_id"], u["order_id"], u["zone_id"], u["group_id"],
                u["project_id"], u["qty"], u["origin_city"], u["origin_source"],
                u["dest_city"], str(result["plans"].get(u["unit_id"], {}).get("boxes", "")),
                result["plans"].get(u["unit_id"], {}).get("n_boxes", "")]
               for u in result["units"]],
              header=["发运单元", "订单号", "温区", "报价组", "项目", "数量",
                      "始发城市", "起点来源", "目的城市", "选箱", "箱数"])

    write_csv(OUT / "未纳入清单.csv",
              [[e["order_id"], e["reason"], e["raw"]] for e in result["excluded"]],
              header=["订单号", "原因码", "原始值"])

    sev = {}
    for i in result["issues"]:
        sev[i["severity"]] = sev.get(i["severity"], 0) + 1
    lines = [
        "导入报告（模拟测试数据）", "=" * 60,
        f"报价文件数        : {len(ctx['quote_headers'])}",
        f"报价数据行数      : {len(ctx['rates'])}",
        f"人工补录行数      : {len(ctx['manual'])}",
        f"供应商            : {', '.join(ctx['suppliers'])}",
        f"订单数            : {len(ctx['orders'])}",
        f"发运单元数        : {len(result['units'])}",
        f"预约单行数        : {len(result['dispatch'])}",
        f"未纳入订单数      : {len(result['excluded'])}",
        f"ImportIssue 总数  : {len(result['issues'])}  {sev}",
        "", "零静默：所有被跳过的行/格均列出原因码，不用 0 / 相邻值 / 默认区域代填。",
        "", "ImportIssue 明细", "-" * 60,
    ]
    lines += [i.line() for i in (B.Issue(**x) for x in result["issues"])]
    (OUT / "导入报告.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    passed = sum(1 for c in checks if c["pass"])
    vlines = [
        "验证断言（四条拍板口径 + 通用约束）", "=" * 60,
        f"通过 {passed} / {len(checks)}", "-" * 60,
    ]
    vlines += [f"[{'PASS' if c['pass'] else 'FAIL'}] {c['name']}"
               + (f"  | {c['detail']}" if c["detail"] else "") for c in checks]
    (OUT / "验证断言.txt").write_text("\n".join(vlines) + "\n", encoding="utf-8")
    return passed, len(checks)


def main():
    ctx = load_all()
    # 演示「人工选定」：O004 人工改选 S1（推荐是运费最低的 S2）
    manual_selection_map = {"O004": "S1"}
    result = run_pipeline(ctx, manual_selection_map)
    result2 = run_pipeline(ctx, manual_selection_map)
    checks = verify(ctx, result, result2)
    passed, total = export(ctx, result, checks)

    print("=" * 68)
    print("临床冷链箱型智能推荐工具 · 功能可用性验证（模拟测试数据）")
    print("=" * 68)
    print(f"供应商       : {', '.join(ctx['suppliers'])}")
    print(f"订单 {len(ctx['orders'])} 票 -> 发运单元 {len(result['units'])} 个 "
          f"-> 预约单 {len(result['dispatch'])} 行")
    print(f"未纳入       : {len(result['excluded'])} 票（红级阻断，见未纳入清单.csv）")
    print("-" * 68)
    print("逐票比价（并列展示 / 推荐最低价 / 人工选定）:")
    for c in result["comparisons"]:
        opts = "  ".join(
            f"{p['supplier_id']}={p['total_amount'] or '不完整'}"
            for p in c["proposals"])
        print(f"  {c['order_id']}: [{opts}]  推荐={c['recommended_supplier']} "
              f"选定={c['selected_supplier']}({c['selection_source']})")
    print("-" * 68)
    failed = [c for c in checks if not c["pass"]]
    print(f"断言结果: 通过 {passed}/{total}")
    for c in failed:
        print(f"  [FAIL] {c['name']}  | {c['detail']}")
    print("-" * 68)
    print(f"批次快照 sha256: {result['batch']['snapshot_sha256']}")
    print(f"输出目录: {OUT}")
    print("=" * 68)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
