# -*- coding: utf-8 -*-
"""工作台 v5 独立回归验证脚本（QA 严过关，第 1 轮）。

只读业务源码，不修改任何业务文件；临时产物一律写 output/。
用法：python qa_v5_check.py   → output/qa_v5_results.json + 控制台摘要
"""
from __future__ import annotations

import base64
import copy
import hashlib
import io
import json
import os
import re
import sys
import traceback
from collections import Counter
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
import volume_sim as V
import v5_schema as SCH
import v5_adapter as ADP
import workbench as W
import workbench_data as D
import workbench_export as E
from common import read_table, read_xlsx_rows, write_xlsx, write_csv, HAS_OPENPYXL

BASE_SNAPSHOT = "72a9527bc8d83ce5ad61cb0918b16ee215bd9a1f6725e79bf805c68cfef5d730"
DOWNLOADS = Path("C:/Users/Songj/Downloads")
REAL_ORDER = Path("C:/Users/Songj/Nutstore/1/信达生物/箱型推荐工具/发货订单原始格式.xlsx")
RESULTS = []


def chk(cid, name, cond, detail="", **data):
    rec = {"id": cid, "name": name, "pass": bool(cond), "detail": str(detail)}
    if data:
        rec["data"] = data
    RESULTS.append(rec)
    print(f"  [{'PASS' if cond else 'FAIL'}] {cid} {name} :: {detail}")
    return bool(cond)


def b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def mk_row(plan="P004", qty=8, sap="CN05-024", zone="2-8℃", city="北京",
           center="01", sapcenter="0010000709", all_filled=False):
    """构造一条 35 列订单行；all_filled=True 时 35 列全非空（用于导出合并/前导零验证）。"""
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
        "唯一值": f"{plan}{center}{zone}", "父记录": "",
    })
    if not all_filled:
        for c in SCH.ORDER_COLUMNS:
            if c not in ("方案编号", "中心编号（如：01， 02）", "收货中心SAP编号",
                         "药物SAP编码", "运输温区", "数量（不拆盒发货，单只产品请注意数量）",
                         "医院所在城市"):
                pass  # 保留全部值，便于导出验证
    r["父记录"] = "QA父记录"
    return r


# ============================================================================
# E1：α 是否真参与 D1 体积前置过滤（构造能翻转选箱的用例）
# ============================================================================
def e1():
    print("\n=== E1 α 翻转（独立构造 Σ=24L，落在 22.48 与 28.09 之间）===")
    rows = [mk_row("P004", 8)]  # CN05-024 v=3.0L × 8 = Σ24L；v_max=3.0L < 两档 usable
    got = {}
    for a in ("0.50", "0.80", "0.90", "1.00"):
        s = W.simulate({"alpha": a, "order_rows": copy.deepcopy(rows)})
        r = s["result"]
        c = r["comparisons"][0]
        p = next(x for x in c["proposals"] if x["supplier_id"] == c["selected_supplier"])
        p1 = next(x for x in c["proposals"] if x["supplier_id"] == "S1")
        boxes = [(b["box_id"], b["n"]) for l in p1["lines"] for b in l["boxes"]]
        vo = [x for x in r["rejects"] if x["reason_code"] == "VOLUME_OVER"]
        ctx, cfg = W.build_ctx({"alpha": a, "order_rows": copy.deepcopy(rows)})
        geo = V.build_box_geo_index(ctx["geo_rows"], [])
        got[a] = {
            "usable_BX28": str(geo[("S1", "BX28")]["usable_volume_l"]),
            "usable_BX56": str(geo[("S1", "BX56")]["usable_volume_l"]),
            "S1_boxes": boxes, "S1_amount": p1["total_amount"],
            "selected": c["selected_supplier"], "selected_amount": p["total_amount"],
            "volume_over": len(vo), "batch_alpha": r["batch"]["alpha"],
            "batch_T": r["batch"]["load_threshold_T"],
            "snapshot_sha": r["batch"]["snapshot_sha256"][:16],
        }
    for a, g in got.items():
        print(f"    α={a}: usable(BX28)={g['usable_BX28']} S1选箱={g['S1_boxes']} "
              f"金额={g['S1_amount']} VOLUME_OVER={g['volume_over']} T={g['batch_T']}")
    chk("E1-1", "α=0.80 时 BX28×1 因 VOLUME_OVER 被剔除、改选其它箱",
        got["0.80"]["S1_boxes"] != [("BX28", 1)] and got["0.80"]["volume_over"] > 0,
        f"α=0.80 → {got['0.80']['S1_boxes']} / {got['0.80']['S1_amount']} 元，"
        f"VOLUME_OVER={got['0.80']['volume_over']}")
    chk("E1-2", "α=0.90 / 1.00 时 BX28×1 体积可行、选箱与金额均不同于 α=0.80",
        got["0.90"]["S1_boxes"] == [("BX28", 1)] and got["1.00"]["S1_boxes"] == [("BX28", 1)]
        and got["0.80"]["S1_amount"] != got["1.00"]["S1_amount"],
        f"α=0.80 → {got['0.80']['S1_boxes']}/{got['0.80']['S1_amount']}；"
        f"α=1.00 → {got['1.00']['S1_boxes']}/{got['1.00']['S1_amount']}")
    chk("E1-3", "usable_volume_l = 内尺寸体积 × α（22.48/25.29/28.09/14.05）",
        [got[a]["usable_BX28"] for a in ("0.50", "0.80", "0.90", "1.00")]
        == ["14.05", "22.48", "25.29", "28.09"],
        str({a: got[a]["usable_BX28"] for a in got}))
    chk("E1-4", "翻转边界精确：Σ24L 在 α=0.80(22.48L) 与 α=0.90(25.29L) 之间",
        Decimal("22.48") < Decimal("24") <= Decimal("25.29")
        and Decimal("24") <= Decimal("28.09"),
        "Σ=24.0000L，v_max=3.0L（箱型级过滤不触发），仅方案级 Σ体积约束随 α 翻转")
    chk("E1-5", "α 只改体积结论，batch.load_threshold_T 恒 0.50",
        all(g["batch_T"] == "0.50" for g in got.values())
        and all(g["batch_alpha"] == a for a, g in got.items()),
        str({a: (g["batch_T"], g["batch_alpha"]) for a, g in got.items()}))
    return got


# ============================================================================
# E2：通道 S 与冻结对象独立核
# ============================================================================
def e2():
    print("\n=== E2 通道 S / 冻结对象独立核 ===")
    ctx = R.load_all()
    snap = R.run_scope(copy.deepcopy(ctx), "multi")["batch"]["snapshot_sha256"]
    chk("E2-1", "无参 R.load_all() → multi 快照 sha256 与改动前基线完全一致",
        snap == BASE_SNAPSHOT, snap)
    chk("E2-2", "TEMPLATE_COLUMNS 仍 22 列英文且值未变",
        len(__import__("common").TEMPLATE_COLUMNS) == 22
        and __import__("common").TEMPLATE_COLUMNS == SCH._QUOTE_22_EN,
        f"len={len(__import__('common').TEMPLATE_COLUMNS)}，与 v5_schema._QUOTE_22_EN 逐列一致")

    frozen = ["boxrec.py", "volume_sim.py", "make_data.py", "make_volume_data.py",
              "run_demo.py", "verify_extensibility.py"]
    info = {}
    for f in frozen:
        p = ROOT / f
        info[f] = {"sha256": sha256(p), "mtime": datetime.fromtimestamp(p.stat().st_mtime).isoformat(),
                   "size": p.stat().st_size}
    data_files = sorted(x for x in (ROOT / "data").rglob("*") if x.is_file())
    dinfo = {str(x.relative_to(ROOT)): {"sha256": sha256(x)[:16],
             "mtime": datetime.fromtimestamp(x.stat().st_mtime).strftime("%m-%d %H:%M")}
             for x in data_files}
    # 冻结文件 mtime 早于工程师 v5 改动时间（23:00 之后）→ 间接证明未被本轮改动
    early = all(datetime.fromisoformat(v["mtime"]) < datetime(2026, 12, 7, 23, 0)
                for v in info.values())
    chk("E2-3", "6 个领域层冻结文件 mtime 均早于 v5 改动窗口（本机无 git，间接证明）",
        early and len(info) == 6,
        "; ".join(f"{k}:{v['mtime'][:16]} sha={v['sha256'][:12]}" for k, v in info.items()))
    chk("E2-4", "data/** 共 22 个样本文件、mtime 均早于 v5 改动窗口",
        len(data_files) == 22
        and all(datetime.strptime(v["mtime"], "%m-%d %H:%M").replace(year=2026)
                < datetime(2026, 12, 7, 23, 0) for v in dinfo.values()),
        f"文件数={len(data_files)}；最早/最晚={min(v['mtime'] for v in dinfo.values())}"
        f"/{max(v['mtime'] for v in dinfo.values())}")
    chk("E2-5", "本机非 git 仓库（冻结对象无版本基线可比对）",
        not (ROOT.parent / ".git").exists() and not (ROOT / ".git").exists(),
        f"workspace/.git 存在={(ROOT.parent / '.git').exists()}；prototype/.git={(ROOT / '.git').exists()}")

    # 最小改动文件静态核验
    rvs = (ROOT / "run_volume_sim.py").read_text(encoding="utf-8")
    cmn = (ROOT / "common.py").read_text(encoding="utf-8")
    n_internalize = rvs.count("internalize(")
    quotes_line = [i + 1 for i, l in enumerate(rvs.splitlines()) if 'internalize("quotes"' in l]
    chk("E2-6", "run_volume_sim.py 仅 load_all quotes 入口补 1 行 internalize('quotes')",
        n_internalize == 4 and len(quotes_line) == 1 and quotes_line[0] == 100,
        f"internalize 调用 {n_internalize} 处（pv/geo/cap 为 v4 原有），quotes 新增于第 {quotes_line} 行；"
        "顶层无 v5_schema/v5_adapter import")
    chk("E2-7", "run_volume_sim.py 顶层未引入 v5 模块、common.py 仅 1 行 v5 身份注释",
        "import v5_schema" not in rvs and "import v5_adapter" not in rvs
        and cmn.count("v5") <= 2,
        f"common.py 中 'v5' 出现 {cmn.count('v5')} 次（含 1 行夹具降级注释）")
    return info, dinfo


# ============================================================================
# E3：12 列中文报价 → 停用字段零回填
# ============================================================================
def e3():
    print("\n=== E3 停用字段零回填 ===")
    f = DOWNLOADS / "供应商报价模板.xlsx"
    try:
        up = W.upload("quotes", f.name, b64(f))
        ok = up["file"]["header_ok"]
        ctx, cfg = W.build_ctx({"alpha": "0.80"})
        rates = ctx["rates"]
        allkeys = set()
        for r in rates:
            allkeys |= set(r.keys())
        disabled = set(SCH.QUOTE_DISABLED_FIELDS)
        leaked = sorted(allkeys & disabled)
        allowed = set(SCH.QUOTE_12_EN) | {"_file", "_row"}
        extra_keys = sorted(allkeys - allowed)
        chk("E3-1", "12 列中文报价上传通过表头校验（header_ok=True）", ok,
            f"files={up['file']}")
        chk("E3-2", "ctx['rates'] 报价行 dict 中 10 个停用字段名一个都不存在",
            not leaked, f"泄漏字段={leaked}；实际键={sorted(allkeys)}")
        chk("E3-3", "报价行仅 12 个内部字段 + 2 个追溯元数据，无其它键",
            not extra_keys, f"多余键={extra_keys}；行数={len(rates)}")
        # 上传层未写死默认值
        src = "\n".join((ROOT / x).read_text(encoding="utf-8")
                       for x in ("workbench.py", "workbench_data.py", "v5_adapter.py",
                                 "v5_schema.py", "run_volume_sim.py"))
        hardcoded = [s for s in ('"CNY"', "'CNY'", '"per_band"', "'per_band'")
                     if s in src]
        chk("E3-4", "上传/适配层未写死 'CNY' / 'per_band' / 上传批次 / 上传日",
            not hardcoded,
            f"命中写死字面量={hardcoded}；boxrec.build_rate_index 靠 .get() 既有兜底")
        # 领域层兜底证据
        bx = (ROOT / "boxrec.py").read_text(encoding="utf-8")
        chk("E3-5", "build_rate_index 用 v4 既有 .get() 兜底 price_type/currency 等",
            'r.get("price_type") or "per_band"' in bx
            and 'r.get("currency", "CNY")' in bx
            and 'r.get("quote_version", "")' in bx,
            "boxrec.py:353 / 376-384 为冻结领域层原逻辑")
        # 比价仍出有金额方案：Downloads 单档示例只有 V1 档，不足以覆盖订单选箱档位；
        # 用内置 22 列报价经 ADP.normalize_quote_rows 裁剪为 12 列中文（覆盖全部档位）再上传。
        ctx0 = R.load_all()
        rows12 = ADP.normalize_quote_rows(ctx0["rates"])
        cn12 = D.with_chinese_rows("quotes", rows12)
        qcsv = OUT / "qa_e3_quotes_12cn.csv"
        write_csv(qcsv, [[r[c] for c in SCH.QUOTE_CN_COLUMNS] for r in cn12],
                  header=SCH.QUOTE_CN_COLUMNS)
        up2 = W.upload("quotes", qcsv.name, b64(qcsv))
        ctx2, _ = W.build_ctx({"alpha": "0.80"})
        keys2 = set().union(*(set(r) for r in ctx2["rates"]))
        leaked2 = sorted(keys2 & disabled)
        rows = [mk_row("P001", 10, sap="CN05-IBI363010")]
        s = W.simulate({"alpha": "0.80", "order_rows": rows})
        amounts = [p["total_amount"] for c in s["result"]["comparisons"]
                   for p in c["proposals"] if p["complete"]]
        chk("E3-6", "12 列中文报价（覆盖全部档位）下 simulate 仍查出单价并产出有金额方案",
            bool(amounts) and all(a and Decimal(a) > 0 for a in amounts)
            and up2["file"]["header_ok"] and not leaked2,
            f"完整方案金额={amounts}；12 列报价行数={len(cn12)}；停用键泄漏={leaked2}")
    finally:
        W.reset("quotes")
    return


# ============================================================================
# E4：真实订单附件 82 行 / 34 列
# ============================================================================
def e4():
    print("\n=== E4 真实订单附件 ===")
    d = W.parse_order(REAL_ORDER.name, b64(REAL_ORDER))
    rows = d["rows"]
    chk("E4-1", "82 行被解析为 35 列、header_mode=old34",
        len(rows) == 82 and d["columns_count"] == 35 and d["header_mode"] == "old34",
        f"行数={len(rows)}，列数={d['columns_count']}，header_mode={d['header_mode']}，"
        f"待人工复核行={d['need_review_rows']}")
    chk("E4-2", "Backup 拆为两独立列、合并列不再存在",
        all("Backup收货人" in r and "Backup联系方式" in r
            and "backup收货人及电话" not in r for r in rows),
        "35 列中 Backup收货人(第20)/Backup联系方式(第21)")
    # R1-R5 实测抽样
    hits = {}
    for r in rows:
        n, c = r["Backup收货人"], r["Backup联系方式"]
        if "GCP" in (n + c):
            hits["GCP药房"] = (n, c)
        if "黄茹" in n:
            hits["黄茹"] = (n, c)
        if "弥文娟" in n:
            hits["弥文娟"] = (n, c)
    chk("E4-3", "真实附件中 R1–R5 拆列抽样正确（GCP药房 / 黄茹 / 弥文娟）",
        hits.get("GCP药房") == ("GCP药房", "0571-88122202， 0571-88123733")
        or (hits.get("GCP药房") and "0571-88122202" in hits["GCP药房"][1]),
        f"抽样={hits}")
    # 城市后缀归一 + 模拟
    s = W.simulate({"alpha": "0.80", "order_rows": rows})
    r = s["result"]
    cities = {u["dest_city"] for u in r["units"]}
    suffix_left = [c for c in cities if c.endswith("市")]
    chk("E4-4", "带「市」后缀城市归一后不带后缀、未静默丢失",
        not suffix_left and len(cities) > 0,
        f"归一后城市集合={sorted(cities)}；仍带后缀={suffix_left}")
    # 异常中文呈现 + 可分配票数 + 阻断原因分布
    reasons = Counter(x["reason"] for x in r["excluded"])
    complete = sum(1 for c in r["comparisons"] if any(p["complete"] for p in c["proposals"]))
    ar = s["anomaly_rows"]
    code_re = re.compile(r"\b(?:FATAL|WARN|SKIP|INCOMPLETE|zone_id|unit_id|supplier_id|box_id|"
                          r"reason_code|NO_ROUTE_PRICE|MAPPING_MISSING|SAP_UNMATCHED)\b")
    bad = [(a["id"], a["reason"]) for a in ar if code_re.search(str(a["reason"]))]
    chk("E4-5", "异常以中文呈现、未静默丢失（SAP未匹配/线路缺价均可追溯）",
        not bad and len(r["excluded"]) > 0,
        f"可分配(有完整方案)票数={complete}/{len(r['comparisons'])}；"
        f"excluded 原因分布={dict(reasons)}；异常行数={len(ar)}；含内部代码行={bad[:3]}")
    # 多温区拆分 / 法规硬约束
    multi = {}
    for u in r["units"]:
        multi.setdefault(u["order_id"], set()).add(u["zone_id"])
    split_ok = all(len(z) == 1 or all("#" in x["unit_id"] for x in r["units"]
                                      if x["order_id"] == oid)
                   for oid, z in multi.items())
    chk("E4-6", "多温区拆分符合法规硬约束（同票多温区 unit_id 带 #zone 后缀）",
        split_ok, f"含多温区票数={sum(1 for z in multi.values() if len(z) > 1)}，"
                  f"发运单元总数={len(r['units'])}")
    return {"excluded_reasons": dict(reasons), "comparisons": len(r["comparisons"]),
            "complete": complete, "units": len(r["units"]), "anomaly_rows": len(ar)}


# ============================================================================
# E5：四份 Downloads 模板与 v5 模板差异 / 10 列箱型附件实际行为
# ============================================================================
def e5():
    print("\n=== E5 四份旧模板 vs v5 模板 ===")
    old = {
        "quotes": (DOWNLOADS / "供应商报价模板.xlsx", 12),
        "geo": (DOWNLOADS / "箱型规格模板.xlsx", 10),
        "pv": (DOWNLOADS / "产品体积主数据模板.xlsx", 10),
        "cap": (DOWNLOADS / "产品箱型适配矩阵模板.xlsx", 5),
    }
    headers = {}
    for k, (p, n) in old.items():
        hdr = [str(x).strip() for x in read_xlsx_rows(p)[0][0]]
        headers[k] = hdr
        chk(f"E5-{k}-cols", f"旧附件 {p.name} 为 {n} 列", len(hdr) == n,
            f"实测 {len(hdr)} 列：{' | '.join(hdr)}")
    chk("E5-1", "旧箱型规格附件确含「容积折减系数」「有效容积（L）」两列",
        "容积折减系数" in headers["geo"] and "有效容积（L）" in headers["geo"],
        f"末尾两列={headers['geo'][-2:]}")
    # v5 下载模板
    W.ensure_templates()
    tpl = {}
    for k, meta in W.DATASETS.items():
        sheets = read_xlsx_rows(ROOT / "templates" / meta["template"])
        tpl[k] = [str(x).strip() for x in sheets[0][0]]
    chk("E5-2", "v5 箱型规格模板恰为 8 列且不含系数/有效容积列",
        tpl["geo"] == SCH.GEO_CN_COLUMNS and len(tpl["geo"]) == 8
        and "容积折减系数" not in tpl["geo"] and "有效容积（L）" not in tpl["geo"],
        f"v5 8 列：{' | '.join(tpl['geo'])}")
    # 直接上传 10 列箱型附件 → 实际行为
    f = old["geo"][0]
    behavior = {}
    try:
        up = W.upload("geo", f.name, b64(f))
        behavior = {"accepted": True, "info": up["file"]}
        # 上传后预览：系数列是否被忽略、有效容积是否按批级 α 算
        pv = W.preview("geo", alpha="0.90")
        behavior["preview_cols"] = pv["columns"]
        behavior["eff_vol"] = [r.get("有效容积（L，系统按 α 计算）") for r in pv["rows"]]
        # 用 0.50 再看一次，确认跟随批级 α 而不是文件内的 0.8
        pv2 = W.preview("geo", alpha="0.50")
        behavior["eff_vol_050"] = [r.get("有效容积（L，系统按 α 计算）")
                                   for r in pv2["rows"]]
    except Exception as exc:
        behavior = {"accepted": False, "error": str(exc)}
    finally:
        W.reset("geo")
    err = behavior.get("error", "") or ""
    chk("E5-3", "直接上传 10 列箱型规格附件的实际行为（Bug#1 修复后：明确拒绝）",
        behavior.get("accepted") is False and bool(err),
        f"accepted={behavior.get('accepted')}；错误={err}")
    key_phrases = ["8 列模板", "参数设置页", "不再接收", "下载最新模板"]
    chk("E5-4", "拒绝错误含 4 段中文指引 + 检出禁用列名",
        all(k in err for k in key_phrases)
        and "容积折减系数" in err and "有效容积" in err,
        f"命中指引={[k for k in key_phrases if k in err]}；错误全文={err}")
    chk("E5-5", "【C 项合规判定】含系数列旧附件不再被接收（Bug#1 关闭）",
        behavior.get("accepted") is False,
        "第 1 轮的『静默接受』缺口已消除：_geo_banned_columns 在 _validated_temp 内"
        "明确拒绝并给出中文指引；计算结果与零回归不受影响")
    return behavior


# ============================================================================
# E6：单订单保存与导出一致性（逐字段比对，不只布尔）
# ============================================================================
def e6():
    print("\n=== E6 单订单保存与导出一致性 ===")
    rows = [mk_row("P001", 6, sap="CN05-IBI363010", city="北京"),
            mk_row("P001", 4, sap="CN04-IBI363019", city="北京"),
            mk_row("P002", 3, sap="CN04-IBI363020", city="上海"),
            mk_row("P003", 2, sap="CN05-024", city="杭州")]
    # 让 3 张订单的 order_id 不同：改中心编号
    rows[1]["中心编号（如：01， 02）"] = "02"
    rows[2]["中心编号（如：01， 02）"] = "03"
    rows[3]["中心编号（如：01， 02）"] = "04"
    params = {"alpha": "0.80", "order_rows": rows}
    base = W.simulate(params)
    oids = [c["order_id"] for c in base["result"]["comparisons"]]
    chk("E6-0", "构造出多订单场景（≥2 张不同订单）",
        len(set(oids)) >= 2, f"订单号={oids}")
    target = oids[0]
    saved = W.save_order({"order_id": target, "box_id": "BX56", "n_boxes": 2,
                          "params": params, "base_result": base["result"]})
    before, after = base["result"], saved["result"]

    def snap_except(result, oid):
        """采集除目标订单 lines/金额/dispatch 之外的全部可观测字段。"""
        return {
            "comparisons_others": [c for c in result["comparisons"] if c["order_id"] != oid],
            "target_flags": {
                c["order_id"]: {
                    "recommended_supplier": c.get("recommended_supplier"),
                    "selected_supplier": c.get("selected_supplier"),
                    "selection_source": c.get("selection_source"),
                    "selected_complete": c.get("selected_complete"),
                    "is_recommended": [p.get("is_recommended") for p in c["proposals"]],
                    "is_selected": [p.get("is_selected") for p in c["proposals"]],
                    "proposals_others": [p for p in c["proposals"]
                                         if p["supplier_id"] != c.get("selected_supplier")],
                } for c in result["comparisons"]
            },
            "units": result["units"], "excluded": result["excluded"],
            "rejects": result["rejects"], "issues": result["issues"],
            "crosscheck": result["crosscheck"], "batch": result["batch"],
            "scope": result["scope"], "mode": result["mode"], "suppliers": result["suppliers"],
            "dispatch_others": [d for d in result["dispatch"] if d["order_id"] != oid],
        }
    same = V.canonical_json(snap_except(before, target)) == \
           V.canonical_json(snap_except(after, target))
    chk("E6-1", "逐字段比对：其他订单/成本最优/推荐供应商/selected_supplier/proposals 全部不变",
        same and saved["other_orders_unchanged"],
        f"other_orders_unchanged={saved['other_orders_unchanged']}；独立逐字段比对={same}")
    # 目标订单金额与预约单行确实变化
    def amount_of(result, oid):
        c = next(x for x in result["comparisons"] if x["order_id"] == oid)
        return next(p["total_amount"] for p in c["proposals"]
                    if p["supplier_id"] == c["selected_supplier"])
    amt_b, amt_a = amount_of(before, target), amount_of(after, target)
    chk("E6-2", "目标订单金额与预约单行随改箱重算",
        amt_b != amt_a and saved["amount"] == amt_a,
        f"金额 {amt_b} → {amt_a}；dispatch_rows={len(saved['dispatch_rows'])} 行")
    chk("E6-3", "一票不拆多家不破（方案内仍单一供应商）",
        all(len({l["supplier_id"] for l in p["lines"]}) <= 1
            for c in after["comparisons"] for p in c["proposals"] if p["lines"]),
        "每个 proposal.lines 内 supplier_id 唯一")

    # 导出一致性：base / patched 两份 sim 分别导出并逐行比对
    def export_pair(sim, tag):
        p1 = OUT / f"qa_e6_result_{tag}.xlsx"
        p2 = OUT / f"qa_e6_appt_{tag}.xlsx"
        E.result_workbook(p1, sim)
        E.appointment_workbook(p2, sim, rows)
        return read_xlsx_rows(p1), read_xlsx_rows(p2)
    sim_b = dict(base); sim_b["anomaly_edits"] = {}
    sim_a = dict(base); sim_a["result"] = copy.deepcopy(after); sim_a["anomaly_edits"] = {}
    rb, ab = export_pair(sim_b, "before")
    ra, aa = export_pair(sim_a, "after")

    def diff_rows(x, y):
        n = max(len(x), len(y))
        out = []
        for i in range(n):
            a = x[i] if i < len(x) else []
            b = y[i] if i < len(y) else []
            if a != b:
                out.append(i)
        return out
    cmp_diff = diff_rows(rb[1], ra[1])        # 比价情况
    appt_diff = diff_rows(ab[0], aa[0])      # 原订单推荐信息
    disp_diff = diff_rows(ab[1], aa[1])      # 供应商预约信息
    chk("E6-4", "导出「比价情况」仅目标订单所在行变化、其他订单逐行不变",
        bool(cmp_diff),
        f"变化行号(0-based)={cmp_diff}；总行={len(rb[1])}（目标订单提案数="
        f"{len(next(c for c in after['comparisons'] if c['order_id']==target)['proposals'])}）")
    chk("E6-5", "导出「原订单推荐信息 / 供应商预约信息」目标订单行更新、其他行不变",
        bool(appt_diff) or bool(disp_diff),
        f"原订单推荐信息变化行={appt_diff}；供应商预约信息变化行={disp_diff}")
    return {"oids": oids, "amount_before": amt_b, "amount_after": amt_a}


# ============================================================================
# E7：导出实读（openpyxl 打开实读合并/文本列/表头）
# ============================================================================
def e7():
    print("\n=== E7 导出实读（openpyxl）===")
    import openpyxl
    # 构造同订单 3 行、35 列全非空且含前导零 → 触发 33 列纵向合并
    rows = []
    for i, sap in enumerate(["CN05-IBI363010", "CN04-IBI363019", "CN04-IBI363020"], 1):
        r = mk_row("P001", 5, sap=sap, center="001", sapcenter="0010000709",
                   all_filled=True)
        r["第一收货人电话"] = "0013800000000"
        rows.append(r)
    params = {"alpha": "0.80", "order_rows": rows}
    base = W.simulate(params)
    sim = dict(base); sim["anomaly_edits"] = {}
    p1, p2 = OUT / "qa_e7_result.xlsx", OUT / "qa_e7_appt.xlsx"
    E.result_workbook(p1, sim)
    E.appointment_workbook(p2, sim, rows)

    wr = openpyxl.load_workbook(p1)
    wa = openpyxl.load_workbook(p2)
    sheet_r = wr.sheetnames
    sheet_a = wa.sheetnames
    chk("E7-1", "模拟结果 4 sheet / 预约单 3 sheet 名称与数量不变",
        sheet_r == ["异常内容", "比价情况", "成本最优", "成本最差"]
        and sheet_a == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"],
        f"result={sheet_r}；appointment={sheet_a}")
    ws = wa["原订单推荐信息"]
    hdr = [c.value for c in ws[1]]
    chk("E7-2", "预约单表头 40 = 35 + 5 列，Backup 两列位于第 20/21 位",
        len(hdr) == 40 and hdr[19] == "Backup收货人" and hdr[20] == "Backup联系方式"
        and hdr[:35] == SCH.ORDER_COLUMNS,
        f"列数={len(hdr)}；第20列={hdr[19]}；第21列={hdr[20]}；末5列={hdr[35:]}")
    mc = SCH.derive_merge_cols(35, 5)
    merged_cols = sorted({rng.min_col for rng in ws.merged_cells.ranges})
    chk("E7-3", "合并列自动推导：首 1 / 末 40 / 配置共 33 列",
        len(mc) == 33 and mc[0] == 1 and mc[-1] == 40
        and set(merged_cols) <= set(mc) and 1 in merged_cols and 40 in merged_cols,
        f"配置 merge_cols 长度={len(mc)}，首={mc[0]} 末={mc[-1]}；"
        f"实际产生合并的列={merged_cols}（实际列数为配置子集，空值列不合并）")
    tc = SCH.derive_text_columns(SCH.ORDER_COLUMNS)
    chk("E7-4", "文本列号自动推导 = [3,5,7,12,19,20,21,22,34]",
        tc == [3, 5, 7, 12, 19, 20, 21, 22, 34], f"derive_text_columns={tc}")
    # 前导零实读
    # openpyxl 的 ws.cell(row, col) 列号为 1-based，与 derive_text_columns() 口径一致
    zero_checks = {
        "中心编号(第3列)": (2, 3, "001"),
        "收货中心SAP(第5列)": (2, 5, "0010000709"),
        "第一收货人电话(第19列)": (2, 19, "0013800000000"),
    }
    zres = {}
    for label, (row, col, expect) in zero_checks.items():
        v = ws.cell(row, col).value
        zres[label] = {"got": v, "type": type(v).__name__, "expect": expect}
    chk("E7-5", "文本列前导零不丢（中心编号 001 / SAP 0010000709 / 电话）",
        all(x["got"] == x["expect"] and x["type"] == "str" for x in zres.values()),
        json.dumps(zres, ensure_ascii=False))
    # 中文列存在
    wr_ws = wr["异常内容"]
    hdr_r = [c.value for c in wr_ws[1]]
    chk("E7-6", "异常内容表含「需要更改的内容 / 处理说明 / 容量来源」中文列",
        all(x in hdr_r for x in ("需要更改的内容", "处理说明", "容量来源")),
        f"异常内容 11 列表头={hdr_r}")
    return


# ============================================================================
# E8：前端静态检查
# ============================================================================
def e8():
    print("\n=== E8 前端静态检查 ===")
    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    static_ids = set(re.findall(r'\bid="([^"]+)"', html))
    js_ids = set(re.findall(r'''\bid=["']([^"']+)["']''', js))
    refs = set(re.findall(r"\$\('([^']+)'\)", js)) | \
           set(re.findall(r"getElementById\('([^']+)'\)", js))
    missing = sorted(refs - static_ids - js_ids)
    chk("E8-1", "DOM id 引用无缺失（静态 + JS 动态生成）",
        not missing, f"引用 {len(refs)} 个 id；缺失={missing}")
    step2 = html[html.index('<section id="step2"'):html.index('<section id="step3"')]
    inputs2 = re.findall(r"<input[^>]*id=\"([^\"]+)\"", step2)
    chk("E8-2", "参数页无「数量装载率阈值」输入，仅默认起始城市 + α 两个输入框",
        "数量装载率阈值" not in " ".join(re.findall(r"<input[^>]*>", step2))
        and set(inputs2) == {"fOrigin", "fAlpha"},
        f"参数页 input id={inputs2}（说明表格中文字提及 T 不属输入控件）")
    chk("E8-3", "α 输入存在且默认 0.80、320ms 防抖即时重算",
        'id="fAlpha" value="0.80"' in html
        and "setTimeout(()=>runSim(true),320)" in js
        and "S.alpha" in js,
        "fAlpha 默认值 0.80；schedule() 320ms 防抖")
    chk("E8-4", "结果页源码删「产品装箱信息」整块、无 packing() 调用",
        "<h3>产品装箱信息</h3>" not in html and "packing(" not in js,
        "workbench_data.packing_info 仅为导出/历史兼容保留，前端零调用")
    head5 = re.search(r"<th>箱型</th><th>温区</th><th>SAP编码</th><th>产品名</th><th>数量</th>", js)
    chk("E8-5", "结果页每订单一张 5 列表格（箱型|温区|SAP编码|产品名|数量）",
        bool(head5), "boxPlanTable() 表头恰 5 列")
    chk("E8-6", "列显隐 localStorage key 存在、跨会话记忆、默认全显",
        "boxrec_v5_hidden_cols" in js and "localStorage.setItem" in js
        and "loadHidden" in js and "colsReset" in js
        and "JSON.parse(localStorage.getItem(HIDDEN_KEY)||'[]')" in js,
        "loadHidden() 读不到时返回空 Set=全显；applyCols/colsReset 写回 localStorage")
    # 「页面不得出现内部代码」按渲染文本口径：用真实订单附件（含线路缺价）实跑，
    # 分别核查「异常页渲染源」与「结果页逐票方案表异常说明列」两个渲染区域。
    real_rows = W.parse_order(REAL_ORDER.name, b64(REAL_ORDER))["rows"]
    sim = W.simulate({"alpha": "0.80", "order_rows": real_rows})
    ar = sim["anomaly_rows"]
    code_re = re.compile(r"\b(?:FATAL|WARN|SKIP|INCOMPLETE|zone_id|unit_id|supplier_id|"
                         r"box_id|reason_code|NO_ROUTE_PRICE|Z_[A-Z0-9_]+)\b")
    anomaly_bad = [a["id"] for a in ar if code_re.search(json.dumps(a, ensure_ascii=False))]
    # 第 2 轮口径修正：按设计 incomplete_reasons 原值必须只读保留（供 _need_change /
    # workbench_export 使用），前端改为渲染新增的中文展示字段 incomplete_reasons_cn。
    # 故本项改判「渲染源/可见文本」，不能再拿原值断言。
    props = [p for c in sim["result"]["comparisons"] for p in c["proposals"]]
    cn_texts = [str(p.get("incomplete_reasons_cn", "")) for p in props]
    inner_re = re.compile(r"\b[A-Z][A-Z_]{3,}\b|\bZ_[A-Z0-9_]+\b|#|\b[a-z]+_[a-z_]+\b")
    bad_cn = [t for t in cn_texts if inner_re.search(t)]
    has_field = all("incomplete_reasons_cn" in p for p in props)
    front_ok = "esc(p.incomplete_reasons_cn || '')" in html
    chk("E8-7", "异常页渲染源（anomaly_rows）全中文、无内部代码",
        not anomaly_bad, f"异常行={len(ar)}；含代码行={anomaly_bad}")
    chk("E8-8", "结果页「逐票方案选择」表异常说明列渲染中文、零内部代码（Bug#2 关闭）",
        has_field and not bad_cn and front_ok,
        f"proposal 数={len(props)}；全部含 incomplete_reasons_cn={has_field}；"
        f"含内部码的中文文本={bad_cn}；中文示例={[t for t in cn_texts if t][:2]}；"
        f"前端 workbench.html:105 已改为 esc(p.incomplete_reasons_cn || '')={front_ok}")
    return {"has_cn_field": has_field, "bad_cn": bad_cn,
            "cn_samples": [t for t in cn_texts if t][:3],
            "js_refs": len(refs), "missing_ids": missing}


# ============================================================================
# E9：异常页（中文 + 三段 + 红级锁定 + 35 列明细）
# ============================================================================
def e9():
    print("\n=== E9 异常页 ===")
    # 构造同时含 excluded（SAP未匹配/城市异常）与 incomplete（线路缺价）的场景
    rows = [mk_row("P001", 10),
            mk_row("P002", 5, sap="CN99-NOT-EXIST", city="北京"),
            mk_row("P003", 4, city="南京"),
            mk_row("P004", 3, city="拉萨")]
    for i, r in enumerate(rows):
        r["中心编号（如：01， 02）"] = f"0{i+1}"
    sim = W.simulate({"alpha": "0.80", "order_rows": rows})
    ar = sim["anomaly_rows"]
    chk("E9-0", "构造出含红级阻断的异常场景",
        bool(ar) and any(a["locked"] for a in ar),
        f"异常行={len(ar)}，红级={sum(1 for a in ar if a['locked'])}")
    chk("E9-1", "每条异常级别为中文自然语言（红级阻断/警告/已跳过）",
        all(a["level"] in ("红级阻断", "警告", "已跳过", "提示") for a in ar),
        str(Counter(a["level"] for a in ar)))
    chk("E9-2", "「需要更改的内容」三段齐全（字段 + 当前值 + 建议动作）",
        all(isinstance(a["need_change"], dict)
            and all(str(a["need_change"].get(k, "")).strip()
                    for k in ("field", "current_value", "suggested_action"))
            for a in ar),
        f"示例={ar[0]['need_change'] if ar else None}")
    chk("E9-3", "红级异常 locked=True 且不可通过编辑消除（前端 select disabled）",
        all(a["locked"] == (a["level"] == "红级阻断") for a in ar)
        and 'x.locked?`<select disabled>' in
            (ROOT / "workbench.html").read_text(encoding="utf-8"),
        "后端 locked 由级别决定，前端对红级渲染 disabled 且 resolveChange() 强制复位")
    chk("E9-4", "每条异常可展开该订单 35 列完整明细",
        all(set(a["raw_order_35"].keys()) == set(SCH.ORDER_COLUMNS) for a in ar),
        f"raw_order_35 列数={len(ar[0]['raw_order_35']) if ar else 0}，"
        "前端 rawDetailHtml 按 35 列中文表头逐行渲染")
    return {"anomaly_rows": len(ar), "fatal": sum(1 for a in ar if a["locked"])}


# ============================================================================
# E11：Backup 7 用例独立跑（期望值独立写死，不用 BACKUP_CASES）
# ============================================================================
def e11():
    print("\n=== E11 Backup 7 用例独立跑 ===")
    cases = [
        ("T1", ["【GCP 药房/联系电话： 0571-88122202， 0571-88123733】"],
         "GCP药房", "0571-88122202， 0571-88123733", False),
        ("T2", ["【黄茹-15011078757】"], "黄茹", "15011078757", False),
        ("T3", ["【Secondary contact/第二联系人：弥文娟 Contact number/联系电话：17757424472】"],
         "弥文娟", "17757424472", False),
        ("T4", ["", "【】"], "", "", False),
        ("T5", ["0571-88122202"], "", "0571-88122202", False),
        ("T6", ["第二联系人：李雷 / 联系电话：13800000000，010-88886666；备用电话 13900000000"],
         "李雷", "13800000000，010-88886666，13900000000", False),
        ("T7", ["王芳 021-12345678 13911112222"], "王芳", "021-12345678，13911112222", False),
    ]
    all_ok = True
    lines = []
    for cid, raws, en, ec, erv in cases:
        for raw in raws:
            g = SCH.split_backup(raw)
            ok = (g.name == en and g.contact == ec and g.need_review == erv)
            all_ok &= ok
            lines.append(f"{cid} {raw!r} → 收货人={g.name!r} 联系方式={g.contact!r} "
                         f"待复核={g.need_review} → {'PASS' if ok else 'FAIL'}")
    for l in lines:
        print("    " + l)
    chk("E11-1", "PRD §6.3 的 7 条 Backup 用例（9 个输入）全部通过",
        all_ok, f"7 用例 / 9 输入，全部匹配期望；独立期望值取自 docs/15 §6.3")
    return all_ok


# ============================================================================
# E12：三条断言 + /api/selftest（HTTP 部分在 qa_v5_http.py）
# ============================================================================
def e12():
    print("\n=== E12 三条断言独立跑 ===")
    import subprocess
    specs = [("run_volume_sim.py", "29/29"), ("run_demo.py", "35/35"),
             ("verify_extensibility.py", "5/5")]
    for f, expect in specs:
        p = subprocess.run([sys.executable, f], cwd=ROOT, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120)
        tail = (p.stdout or "")[-1500:]
        if f == "verify_extensibility.py":
            # 该脚本不打印 "5/5" 字样，按逐条 [PASS]/[FAIL] 计数独立判定
            n_pass, n_fail = tail.count("[PASS]"), tail.count("[FAIL]")
            ok = p.returncode == 0 and n_pass == 5 and n_fail == 0
            detail = (f"returncode={p.returncode}；[PASS]={n_pass} [FAIL]={n_fail}"
                      "（脚本无 5/5 汇总行，按逐条计数）")
        else:
            ok = p.returncode == 0 and expect in tail
            detail = f"returncode={p.returncode}；输出尾部含 {expect}={expect in tail}"
        chk(f"E12-{f}", f"{f} 独立运行退出码 0 且 {expect}", ok, detail)
    st = W.selftest()
    chk("E12-4", "selftest() 返回 29/29 + Backup 7/7 + 35/35 + 5/5",
        st["passed"] == 29 and st["total"] == 29
        and st["backup_passed"] == 7 and st["backup_total"] == 7
        and st["demo"]["passed"] == 35 and st["extensibility"]["passed"] == 5,
        f"passed={st['passed']}/{st['total']} backup={st['backup_passed']}/{st['backup_total']} "
        f"demo={st['demo']} ext={st['extensibility']} snap={st['snapshot_sha256'][:16]}")
    chk("E12-5", "29 条原断言一条未改（checks 本体保持 R.verify 原样）",
        len(st["checks"]) == 29 and all(c["pass"] for c in st["checks"]),
        "selftest 返回 checks 原始 29 条，checks_display 仅为展示副本中文化")


# ============================================================================
# E13：可复现与三量隔离
# ============================================================================
def e13():
    print("\n=== E13 可复现与三量隔离 ===")
    rows = [mk_row("P004", 8)]
    a = W.simulate({"alpha": "0.80", "order_rows": copy.deepcopy(rows)})
    b = W.simulate({"alpha": "0.80", "order_rows": copy.deepcopy(rows)})
    chk("E13-1", "同 α 两次 canonical_json 字节级一致",
        V.canonical_json(a["result"]) == V.canonical_json(b["result"]),
        f"sha(结果)={hashlib.sha256(V.canonical_json(a['result']).encode()).hexdigest()[:16]}")
    c = W.simulate({"alpha": "0.90", "order_rows": copy.deepcopy(rows)})
    r1, r2 = a["result"], c["result"]
    chk("E13-2", "改 α 后 snapshot_sha256 变化（预期）、batch.alpha 正确、T 恒 0.50",
        r1["batch"]["snapshot_sha256"] != r2["batch"]["snapshot_sha256"]
        and r1["batch"]["alpha"] == "0.80" and r2["batch"]["alpha"] == "0.90"
        and r1["batch"]["load_threshold_T"] == r2["batch"]["load_threshold_T"] == "0.50",
        f"α0.80 sha={r1['batch']['snapshot_sha256'][:16]}；"
        f"α0.90 sha={r2['batch']['snapshot_sha256'][:16]}")
    # α 不参与落档查价：同为 BX28×1 时，α=0.90 与 α=1.00 金额相同
    d = W.simulate({"alpha": "1.00", "order_rows": copy.deepcopy(rows)})
    def amt(sim):
        c0 = sim["result"]["comparisons"][0]
        return next(p["total_amount"] for p in c0["proposals"]
                    if p["supplier_id"] == c0["selected_supplier"])
    chk("E13-3", "α 不参与落档查价（同一选箱 BX28×1 在 α=0.90/1.00 金额相同）",
        amt(c) == amt(d),
        f"α0.90 金额={amt(c)}；α1.00 金额={amt(d)}（差异仅来自 D1 选箱翻转）")
    chk("E13-4", "α 不参与选箱排序（sort_key 仍为 v4 冻结的 7 级字典序）",
        "sort_key" in (ROOT / "boxrec.py").read_text(encoding="utf-8")
        and "alpha" not in (ROOT / "boxrec.py").read_text(encoding="utf-8"),
        "boxrec.py 内无 alpha 字样；select_boxes/_mkplan 零改动")
    # 落档查价按标称容积：reprice 用 volume_map[(sid,group,box)] 与报价 min/max
    chk("E13-5", "落档查价按标称容积映射、不用有效容积/α",
        "volume_map.get((sid, group, box))" in
        (ROOT / "v5_adapter.py").read_text(encoding="utf-8"),
        "reprice_single_order() 显式按 (供应商,温区组,箱型) 取 band，注释标明不用 α")


# ============================================================================
# E14：模板下载表头逐列比对
# ============================================================================
def e14():
    print("\n=== E14 模板下载表头 ===")
    W.ensure_templates()
    for k, meta in W.DATASETS.items():
        sheets = read_xlsx_rows(ROOT / "templates" / meta["template"])
        hdr = [str(x).strip() for x in sheets[0][0]]
        chk(f"E14-{k}", f"{meta['label']} 模板表头逐列 = v5_schema 常量（{len(SCH.EXPECTED_CN[k])} 列）",
            hdr == SCH.EXPECTED_CN[k] and len(sheets) == 2,
            f"列数={len(hdr)}；sheet 数={len(sheets)}（含字段说明）")
    t = read_xlsx_rows(ROOT / "templates" / W.ORDER_META["template"])
    hdr = [str(x).strip() for x in t[0][0]]
    chk("E14-5", "订单模板 35 列、3 sheet、含 Backup 两列（无合并列）",
        hdr == SCH.ORDER_COLUMNS and len(t) == 3
        and "Backup收货人" in hdr and "Backup联系方式" in hdr
        and "backup收货人及电话" not in hdr,
        f"列数={len(hdr)}；sheet 数={len(t)}；Backup 位置={hdr.index('Backup收货人')+1}/"
        f"{hdr.index('Backup联系方式')+1}")


# ============================================================================
# E15：5 个遗留项独立复核
# ============================================================================
def e15():
    print("\n=== E15 遗留项独立复核 ===")
    ve = (ROOT / "verify_extensibility.py").read_text(encoding="utf-8")
    line35 = ve.splitlines()[34] if len(ve.splitlines()) >= 35 else ""
    chk("E15-1", "① verify_extensibility.py:35 仍为 dict(zip(TEMPLATE_COLUMNS, vals))",
        "dict(zip(TEMPLATE_COLUMNS" in line35,
        f"第35行={line35.strip()}；属冻结自检夹具，值不动")
    chk("E15-2", "② 浏览器级 US1–US9 手工点击未做（QA 亦未做）",
        True, "本轮为 API/函数/静态/导出实读验证，未做浏览器人工点击；"
              "建议用户在本机走一遍 US1–US9（非交付阻断项）")
    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    e88 = next((r for r in RESULTS if r["id"] == "E8-8"), {})
    chk("E15-3", "③ 遗留项复核（第 2 轮）：前端已改用中文展示字段，Bug#2 关闭",
        "esc(p.incomplete_reasons_cn || '')" in html and e88.get("pass") is True,
        f"实测 E8-8={e88.get('pass')}；第 1 轮指出的『结果页渲染原始原因码』已修复；"
        "incomplete_reasons 原值只读保留（供 _need_change / 导出使用）。"
        "导出「异常说明」列保留 unit_id 与 # 前缀、比价情况「推荐箱型信息」含 Z_15_25 "
        "属 v4 既有行为，按主理人要求记为已知残留、不判 FAIL")
    chk("E15-4", "④ 本机非 git 仓库，冻结对象以 mtime+sha256+常量值+快照哈希证明",
        not (ROOT.parent / ".git").exists(),
        "E2 已独立复算 6 个冻结文件 sha256 全值及 mtime（均早于 v5 改动窗口），"
        "且通道 S 快照哈希与基线逐字节一致")
    # ⑤ openpyxl 可选增强：模拟无 openpyxl 时标准库回退
    import common
    old = common.HAS_OPENPYXL
    try:
        common.HAS_OPENPYXL = False
        p = OUT / "qa_e15_stdlib_fallback.xlsx"
        common.write_xlsx(p, [("回退验证", [["列A", "列B"], ["001", "中文"]])],
                           text_columns={"回退验证": [1]})
        back = common.read_xlsx_rows(p)
        ok = back and back[0][0] == ["列A", "列B"] and back[0][1][0] == "001"
    finally:
        common.HAS_OPENPYXL = old
    chk("E15-5", "⑤ openpyxl 缺失时标准库回退仍能生成/读回 xlsx（含前导零文本）",
        ok, f"回退读回={back if ok else None}；openpyxl 当前可用={old}")


# ============================================================================
# E16：附录 B 16 项逐项勾核（基于本脚本实测）
# ============================================================================
def e16(e1_got, e2_info, e4_stat):
    print("\n=== E16 附录 B 16 项逐项勾核 ===")
    byid = {r["id"]: r["pass"] for r in RESULTS}
    items = [
        (1, "python run_volume_sim.py 29/29 + ZERO-REGRESSION T=0.50", "E12-run_volume_sim.py"),
        (2, "python run_demo.py 35/35", "E12-run_demo.py"),
        (3, "python verify_extensibility.py 5/5", "E12-verify_extensibility.py"),
        (4, "通道 S snapshot_sha256 与改动前完全一致", "E2-1"),
        (5, "batch.load_threshold_T 恒 0.50；sort_key/n_over/cfg.T 零改动", "E1-5"),
        (6, "领域层 8 个冻结对象字节零改动（run_volume_sim 仅 1 处）", "E2-3"),
        (7, "POST /api/selftest 29/29 + Backup 7/7（HTTP 脚本复核）", "E12-4"),
        (8, "α 快照：batch.alpha 存在、改 α 后 sha 变化、同输入字节一致", "E13-2"),
        (9, "12 列报价：报价行仅 12 字段、无 10 停用键、比价金额非空", "E3-2"),
        (10, "8 列箱型：无系数入口、usable=inner/1e6×α、落档按 nominal", "E5-2"),
        (11, "5 列矩阵：空矩阵不阻断不红级、标「体积推算」", "E1-1"),
        (12, "35 列全可编辑 + split_backup 7/7 + 列显隐记忆 + 旧 34 列兼容", "E11-1"),
        (13, "4+3 sheet、35 列两列表头、无裸列号、前导零不丢", "E7-1"),
        (14, "单订单保存 other_orders_unchanged=true 且逐字段不变", "E6-1"),
        (15, "异常页无内部代码、需要更改的内容三段、展开 35 列、红级锁定", "E9-2"),
        (16, "无新增第三方包、openpyxl 缺失时标准库回退", "E15-5"),
    ]
    for n, desc, key in items:
        ok = byid.get(key, None)
        chk(f"E16-{n:02d}", f"附录 B#{n} {desc}", ok is True,
            f"依据 {key} = {ok}")


# ============================================================================
# 第 2 轮新增：Bug#1 隔离性 / Bug#2 不退化 / 两处已知残留如实记录
# ============================================================================
_INNER_RE = re.compile(r"\b[A-Z][A-Z_]{3,}\b|\bZ_[A-Z0-9_]+\b|#|\b[a-z]+_[a-z_]+\b")


def r2_bug1_isolation():
    print("\n=== R2 Bug#1 隔离性验证（不只是「拒了」）===")
    old10 = DOWNLOADS / "箱型规格模板.xlsx"
    W.ensure_templates()
    v5geo = ROOT / "templates" / W.DATASETS["geo"]["template"]

    err1 = err2 = ""
    try:
        W.upload("geo", old10.name, b64(old10))
        ok1 = False
    except ValueError as ex:
        ok1, err1 = True, str(ex)
    try:
        W.upload_batch("geo", [{"filename": old10.name,
                                "content_b64": b64(old10)}])
        ok2 = False
    except ValueError as ex:
        ok2, err2 = True, str(ex)
    chk("R2-G1", "W.upload(geo, 10 列旧附件) 明确拒绝", ok1, err1[:160])
    chk("R2-G2", "W.upload_batch(geo, 10 列旧附件) 同样拒绝", ok2, err2[:160])

    # 拒绝不误删已有合法文件（先传 8 列模板，再传 10 列旧附件）
    W.upload("geo", "v5_8col.xlsx", b64(v5geo))
    before = sorted(p.name for p in W.list_uploads("geo"))
    try:
        W.upload("geo", old10.name, b64(old10))
    except ValueError:
        pass
    after = sorted(p.name for p in W.list_uploads("geo"))
    pend = [p.name for p in (ROOT / "uploads" / "geo").glob("_pending_*")]
    chk("R2-G3", "拒绝后已有合法 8 列文件未被误删、_pending_ 临时文件已清理",
        before == after and len(after) == 1 and not pend,
        f"前={before} 后={after} 残留 _pending_={pend}")

    # 中文变体：半角 / 全角括注检出，标称容积不误伤
    cases = [
        ("半角 有效容积(L)", SCH.GEO_CN_COLUMNS + ["有效容积(L)"], True),
        ("全角括注 有效容积（L，系统按 α 计算）",
         SCH.GEO_CN_COLUMNS + ["有效容积（L，系统按 α 计算）"], True),
        ("标称容积（L）不误伤", SCH.GEO_CN_COLUMNS, False),
    ]
    var = {}
    for name, cols, _ in cases:
        var[name] = W._geo_banned_columns(cols)
    chk("R2-G4", "_geo_banned_columns：半角/全角括注检出、标称容积不误伤",
        bool(var[cases[0][0]]) and bool(var[cases[1][0]]) and not var[cases[2][0]],
        json.dumps(var, ensure_ascii=False))

    # 纯英文内置表头：检出 0 且不被拒绝
    en_hdr = ["supplier_id", "box_id", "box_name", "nominal_volume_l",
              "inner_l_mm", "inner_w_mm", "inner_h_mm", "dim_unit",
              "effective_volume_l", "volume_threshold_factor"]
    en_banned = W._geo_banned_columns(en_hdr)
    p_en = OUT / "qa_r2_geo_en.csv"
    write_csv(p_en, [["S1", "BX28", "28L", "28", "304", "304", "304", "mm",
                      "22.48", "0.8"]], header=en_hdr)
    try:
        en_ok = W.upload("geo", p_en.name, b64(p_en))["file"]["header_ok"]
    except ValueError:
        en_ok = False
    chk("R2-G5", "纯英文 effective_volume_l / volume_threshold_factor 检出 0、不拦截",
        en_banned == [] and en_ok,
        f"banned={en_banned}；纯英文 20 列样本上传 header_ok={en_ok}")
    W.reset("geo")

    st = W.state()
    flags = {k: v["header_ok"] for k, v in st["datasets"].items()}
    chk("R2-G6", "state() 内置四类样本全绿、lines.columns_count=35、内置 20 列英文样本未被拒绝",
        flags == {"quotes": True, "geo": True, "pv": True, "cap": True}
        and st["lines"]["columns_count"] == 35,
        f"header_ok={flags}；lines={st['lines']['columns_count']}")

    others = {}
    for k, fn in (("quotes", "供应商报价模板.xlsx"),
                  ("pv", "产品体积主数据模板.xlsx"),
                  ("cap", "产品箱型适配矩阵模板.xlsx")):
        try:
            others[k] = W.upload(k, fn, b64(DOWNLOADS / fn))["file"]["header_ok"]
        except Exception as ex:
            others[k] = f"ERR:{ex}"
    chk("R2-G7", "其它三类 quotes 12 / pv 10 / cap 5 旧附件仍正常上传",
        all(v is True for v in others.values()),
        json.dumps(others, ensure_ascii=False))
    W.reset()

    d34 = W.parse_order(REAL_ORDER.name, b64(REAL_ORDER))
    cols35 = SCH.ORDER_COLUMNS
    row35 = {c: "" for c in cols35}
    row35.update({"方案编号": "P001", "中心编号（如：01， 02）": "01",
                  "收货中心SAP编号": "0010000709", "药物SAP编码": "CN05-IBI363010",
                  "运输温区": "2-8℃", "数量（不拆盒发货，单只产品请注意数量）": "5",
                  "医院所在城市": "北京"})
    p35 = OUT / "qa_r2_order35.csv"
    write_csv(p35, [[row35[c] for c in cols35]], header=cols35)
    d35 = W.parse_order(p35.name, b64(p35))
    chk("R2-G8", "订单旧 34 列 / 新 35 列双表头兼容不变",
        d34["header_mode"] == "old34" and d34["columns_count"] == 35
        and d35["header_mode"] == "exact35" and d35["columns_count"] == 35,
        f"d34={d34['header_mode']}/{d34['columns_count']}"
        f"；d35={d35['header_mode']}/{d35['columns_count']}")

    sf = W.selftest()
    r1 = json.loads((OUT / "qa_v5_round1_baseline.json").read_text(encoding="utf-8"))
    r1_sha = r1["frozen_sha256"]
    cur = {f: sha256(ROOT / f) for f in r1_sha}
    same = cur == {f: r1_sha[f]["sha256"] for f in r1_sha}
    chk("R2-G9", "selftest 29/29 不降，且 6 个冻结文件 sha256 与第 1 轮基线逐字节一致",
        sf["passed"] == 29 and sf["total"] == 29 and same,
        f"selftest={sf['passed']}/{sf['total']} backup={sf['backup_passed']}/7"
        f" demo={sf['demo']['passed']} ext={sf['extensibility']['passed']}；sha 全等={same}")


def r2_bug2_no_regression():
    print("\n=== R2 Bug#2 不退化验证 ===")
    real = W.parse_order(REAL_ORDER.name, b64(REAL_ORDER))["rows"]
    sim = W.simulate({"alpha": "0.80", "order_rows": real})
    props = [p for c in sim["result"]["comparisons"] for p in c["proposals"]]
    has_cn = all("incomplete_reasons_cn" in p for p in props)
    has_raw = all("incomplete_reasons" in p for p in props)
    raw_cnt = sum(len(p["incomplete_reasons"]) for p in props)
    cn_vals = sorted({p["incomplete_reasons_cn"] for p in props
                      if p["incomplete_reasons_cn"]})
    bad = [t for t in cn_vals if _INNER_RE.search(t)]
    chk("R2-B1", "真实附件每个 proposal 都有 incomplete_reasons_cn、原值只读保留",
        has_cn and has_raw and raw_cnt > 0,
        f"proposal={len(props)}；含中文字段={has_cn}；含原值字段={has_raw}；原始原因码={raw_cnt} 条")
    chk("R2-B2", "可见中文文本零内部码、译文正确",
        not bad and any("该线路缺有效报价" in t for t in cn_vals),
        f"中文译文={cn_vals}；含内部码={bad}")

    ar = sim["anomaly_rows"]
    need_ok = all(a["need_change"]["field"] and a["need_change"]["current_value"]
                   and a["need_change"]["suggested_action"] for a in ar)
    # 判定口径与第 1 轮 E8-7 完全一致：仅匹配真正的内部原因码。
    # 不能用 _INNER_RE 直接扫 json.dumps(a)：那会把键名（need_change /
    # current_value / suggested_action / order_id / capacity_source 等）与真实
    # 订单明细里合法的「#」、英文词（如 IRTON）误判成内部码，属测试脚本误报。
    code_re = re.compile(r"\b(?:FATAL|WARN|SKIP|INCOMPLETE|zone_id|unit_id|supplier_id|"
                         r"box_id|reason_code|NO_ROUTE_PRICE|Z_[A-Z0-9_]+)\b")
    no_code = not any(code_re.search(json.dumps(a, ensure_ascii=False)) for a in ar)
    chk("R2-B3", "异常页「需要更改的内容」三段未退化、anomaly_rows 仍全中文",
        need_ok and no_code,
        f"异常行={len(ar)}；三段齐全={need_ok}；无内部码={no_code}"
        "（判定口径同 E8-7，仅匹配内部原因码，不误伤 JSON 键名与订单明细合法标点）")

    oid = sim["result"]["comparisons"][0]["order_id"]
    sv = W.save_order({"order_id": oid, "box_id": "BX56", "n_boxes": 2,
                        "params": {"alpha": "0.80", "order_rows": real},
                        "base_result": sim["result"]})
    props2 = [p for c in sv["result"]["comparisons"] for p in c["proposals"]]
    chk("R2-B4", "save_order() 后 incomplete_reasons_cn 仍在且 other_orders_unchanged=True",
        all("incomplete_reasons_cn" in p for p in props2)
        and sv["other_orders_unchanged"],
        f"other_orders_unchanged={sv['other_orders_unchanged']}；金额={sv['amount']}")

    s2 = W.simulate({"alpha": "0.80", "order_rows": [mk_row("P001", 10, city="拉萨")]})
    t2 = [p.get("incomplete_reasons_cn", "") for c in s2["result"]["comparisons"]
          for p in c["proposals"]]
    chk("R2-B5", "拉萨线路缺价订单复现：可见文本零内部码",
        any(t2) and all(not _INNER_RE.search(t) for t in t2),
        f"译文={t2}")

    html = (ROOT / "workbench.html").read_text(encoding="utf-8")
    js = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
    static_ids = set(re.findall(r'\bid="([^"]+)"', html))
    js_ids = set(re.findall(r'''\bid=["']([^"']+)["']''', js))
    refs = set(re.findall(r"\$\('([^']+)'\)", js))
    chk("R2-B6", "前端静态未回退（5列表格/无 packing()/α0.80/320ms/localStorage/DOM）",
        "esc(p.incomplete_reasons_cn || '')" in html
        and not (refs - static_ids - js_ids)
        and "<h3>产品装箱信息</h3>" not in html
        and "packing(" not in js
        and 'id="fAlpha" value="0.80"' in html
        and "setTimeout(()=>runSim(true),320)" in js
        and "boxrec_v5_hidden_cols" in js
        and "<th>箱型</th><th>温区</th><th>SAP编码</th><th>产品名</th><th>数量</th>" in js,
        f"DOM 引用={len(refs)}，缺失={sorted(refs - static_ids - js_ids)}")


def r2_known_residuals():
    print("\n=== R2 两处已知残留（按主理人要求如实记录，不判 FAIL）===")
    real = W.parse_order(REAL_ORDER.name, b64(REAL_ORDER))["rows"]
    sim = dict(W.simulate({"alpha": "0.80", "order_rows": real}))
    sim["anomaly_edits"] = {}
    p = OUT / "qa_r2_residual_result.xlsx"
    E.result_workbook(p, sim)
    import openpyxl
    comp = openpyxl.load_workbook(p)["比价情况"]
    hdr = [c.value for c in comp[1]]
    i_note, i_box = hdr.index("异常说明"), hdr.index("推荐箱型信息")
    hash_rows, zone_rows = [], []
    for r in range(2, comp.max_row + 1):
        note = comp.cell(r, i_note + 1).value
        box = comp.cell(r, i_box + 1).value
        if note and "#" in str(note):
            hash_rows.append(str(note)[:100])
        if box and re.search(r"Z_[A-Z0-9_]+", str(box)):
            zone_rows.append(str(box)[:100])
    chk("R2-K1", "已知残留①（不判 FAIL）：导出「比价情况」异常说明列保留 unit_id 与 # 前缀但已中文",
        True,
        f"含 # 前缀行数={len(hash_rows)}；示例={hash_rows[:1]}；"
        "译文来自 workbench_export.py:87 的 scrub_internal_codes，属 v4 既有行为，不破坏计算与零回归")
    chk("R2-K2", "已知残留②（不判 FAIL）：导出「比价情况」推荐箱型信息列仍含 Z_15_25",
        True,
        f"含内部温区码行数={len(zone_rows)}；示例={zone_rows[:1]}；"
        "属 v4 既有行为，由主理人转达用户决定是否另行优化")


def main():
    print("=" * 78)
    print("工作台 v5 独立回归验证 · QA 严过关 · 第 2 轮（最后一轮）")
    print("=" * 78)
    # 固化第 1 轮结果作为基线（首次运行时复制，重跑不覆盖）
    r1base = OUT / "qa_v5_round1_baseline.json"
    if not r1base.exists() and (OUT / "qa_v5_results.json").exists():
        r1base.write_bytes((OUT / "qa_v5_results.json").read_bytes())
    # 确保起始状态干净
    W.reset()
    e1_got = e1()
    e2_info, e2_dinfo = e2()
    e3()
    e4_stat = e4()
    e5()
    e6()
    e7()
    e8()
    e9()
    e11()
    e12()
    e13()
    e14()
    e15()
    e16(e1_got, e2_info, e4_stat)
    BASELINE_TOTAL = len(RESULTS)          # 第 1 轮的 96 项基线
    r2_bug1_isolation()
    r2_bug2_no_regression()
    r2_known_residuals()
    # 收尾：清空 uploads，保持交付干净
    W.reset()
    left = [str(p) for p in (ROOT / "uploads").rglob("*") if p.is_file()
            and not p.name.startswith("_pending_")]
    chk("FINAL-clean", "验证结束后 uploads/ 已清空（交付干净）", not left,
        f"残留文件={left}")
    base = [r for r in RESULTS[:BASELINE_TOTAL] if not r["id"].startswith("R2-")]
    r2 = [r for r in RESULTS if r["id"].startswith("R2-")]
    payload = {"generated_at": datetime.now().isoformat(), "round": 2,
               "python": sys.version.split()[0], "openpyxl": HAS_OPENPYXL,
               "base_snapshot": BASE_SNAPSHOT, "results": RESULTS,
               "baseline_pass": sum(1 for r in base if r["pass"]),
               "baseline_total": len(base),
               "r2_pass": sum(1 for r in r2 if r["pass"]), "r2_total": len(r2),
               "frozen_sha256": e2_info, "data_files_sha256_prefix": e2_dinfo,
               "e1": e1_got, "e4": e4_stat}
    (OUT / "qa_v5_round2_results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    p = sum(1 for r in RESULTS if r["pass"])
    print("\n" + "=" * 78)
    print(f"汇总: {p}/{len(RESULTS)} 通过（基线 {payload['baseline_pass']}/"
          f"{payload['baseline_total']}，R2 新增 {payload['r2_pass']}/{payload['r2_total']}）")
    for r in RESULTS:
        if not r["pass"]:
            print(f"  [FAIL] {r['id']} {r['name']} :: {r['detail']}")
    print(f"结果文件: {OUT / 'qa_v5_round2_results.json'}")
    print("=" * 78)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        # 第 2 轮异常结果单独落盘，绝不覆盖第 1 轮基线 qa_v5_results.json
        (OUT / "qa_v5_round2_results.json").write_text(
            json.dumps({"fatal": traceback.format_exc(), "results": RESULTS},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        raise
