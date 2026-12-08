# -*- coding: utf-8 -*-
"""验证 B5 扩展性 + B1 映射开关对新增供应商同样生效。

新增供应商 = 新增一份同模板报价文件，不改任何代码。
同时证明：只传报价但未补「具名箱型→体积档映射」的新供应商，按 B1 开关不出金额；
补齐映射后即正常纳入比价，并能成为最低价推荐。

临时文件在 finally 中清理，数据目录恢复原状。
"""
from __future__ import annotations

import csv as _csv
from pathlib import Path

from common import TEMPLATE_COLUMNS, write_csv, write_xlsx
from run_demo import load_all, run_pipeline, QUOTES


def _is_num(s):
    try:
        float(s)
        return True
    except Exception:
        return False


def _clean_s1_rows():
    """从 S1 报价复制一份干净主网格（剔除脏样本、重复行），作为新供应商底稿。"""
    src = (QUOTES / "统一模板_S1_生生物流.csv").read_text(encoding="utf-8-sig").splitlines()
    out, seen = [], set()
    for line in src[1:]:
        vals = next(_csv.reader([line]))
        if len(vals) != len(TEMPLATE_COLUMNS):
            continue
        d = dict(zip(TEMPLATE_COLUMNS, vals))
        if d["price_type"] != "per_band" or not _is_num(d["unit_price"]):
            continue
        key = (d["price_zone_group_id"], d["volume_band_id"],
               d["origin_city"], d["dest_city"])
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def main():
    csv_path = QUOTES / "统一模板_S4_临时新增供应商.csv"
    xlsx_path = QUOTES / "统一模板_S5_临时新增供应商.xlsx"
    made = []
    try:
        base = _clean_s1_rows()

        # S4：CSV，低价（系数 0.80），且稍后为其补齐箱型映射
        s4 = []
        for d in base:
            n = dict(d)
            n["supplier_id"] = "S4"
            n["supplier_name"] = "临时新增供应商S4"
            n["quote_version"] = "2026Q4-S4"
            n["unit_price"] = f"{float(n['unit_price']) * 0.8:.2f}"
            n["remark"] = "扩展性验证临时文件"
            s4.append([n[c] for c in TEMPLATE_COLUMNS])
        write_csv(csv_path, s4, header=TEMPLATE_COLUMNS)
        made.append(csv_path)

        # S5：XLSX 上传（验证「不同格式 + 新增供应商」），故意不补映射
        s5 = []
        for d in base[:20]:
            n = dict(d)
            n["supplier_id"] = "S5"
            n["supplier_name"] = "临时新增供应商S5(xlsx)"
            n["quote_version"] = "2026Q4-S5"
            n["remark"] = "扩展性验证临时文件(未补映射)"
            s5.append([n[c] for c in TEMPLATE_COLUMNS])
        write_xlsx(xlsx_path, [("报价", [TEMPLATE_COLUMNS] + s5)])
        made.append(xlsx_path)

        ctx = load_all()
        # 只为 S4 补齐箱型→体积档映射（复制 S1 的映射），S5 不补
        for (sid, grp, box), band in list(ctx["volume_map"].items()):
            if sid == "S1":
                ctx["volume_map"][("S4", grp, box)] = band
        r = run_pipeline(ctx)

        suppliers = ctx["suppliers"]
        print("=" * 68)
        print("扩展性验证：新增供应商无需改代码 + B1 映射开关")
        print("=" * 68)
        print(f"重新加载后供应商: {suppliers}")
        ok1 = {"S4", "S5"} <= set(suppliers)
        print(f"  [{'PASS' if ok1 else 'FAIL'}] 新增 S4(csv) / S5(xlsx) 自动进入供应商清单")

        sample = next(c for c in r["comparisons"] if c["order_id"] == "O005")
        shown = [p["supplier_id"] for p in sample["proposals"]]
        ok2 = {"S4", "S5"} <= set(shown)
        print(f"  [{'PASS' if ok2 else 'FAIL'}] O005 并列方案自动包含新供应商: {shown}")

        s4p = next(p for p in sample["proposals"] if p["supplier_id"] == "S4")
        s5p = next(p for p in sample["proposals"] if p["supplier_id"] == "S5")
        ok3 = s4p["complete"] and sample["recommended_supplier"] == "S4"
        print(f"  [{'PASS' if ok3 else 'FAIL'}] 补齐映射后最低价新供应商成为推荐: "
              f"推荐={sample['recommended_supplier']}  S4整票={s4p['total_amount']}")
        ok4 = (not s5p["complete"]) and any("MAPPING_MISSING" in x
                                            for x in s5p["incomplete_reasons"])
        print(f"  [{'PASS' if ok4 else 'FAIL'}] 未补映射的新供应商按 B1 开关不出金额: "
              f"{s5p['incomplete_reasons']}")

        headers_ok = all(h == TEMPLATE_COLUMNS for h in ctx["quote_headers"].values())
        print(f"  [{'PASS' if headers_ok else 'FAIL'}] 所有报价文件仍与统一模板一致")
        print("=" * 68)
        return 0 if (ok1 and ok2 and ok3 and ok4 and headers_ok) else 1
    finally:
        for p in made:
            if p.exists():
                p.unlink()
        print("临时报价文件已清理，数据目录恢复原状。")


if __name__ == "__main__":
    raise SystemExit(main())
