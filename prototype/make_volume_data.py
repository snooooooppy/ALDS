# -*- coding: utf-8 -*-
"""生成 A18 / A19 / A20 模拟数据 + F12 / F13 两份独立上传模板。

全部为【模拟测试数据、非真实】，仅用于让本轮拍板的 D1–D5 与
「单供应商 / 多家供应商（金额维度）分配模拟」跑通验证。

零回归保护：本文件不改动 make_data.py 已验证的 B1/B2/B3/B5 任何数据，
新增数据一律放在 data/ 下的新文件、报价放 data/quotes_v2/。
真实数据由项目方（A18）/ 供应商（A19）按模板重报后替换。

用法：python make_volume_data.py
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from common import TEMPLATE_COLUMNS, write_csv, write_xlsx

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
QV2 = DATA / "quotes_v2"

Q2 = Decimal("0.01")
Q4 = Decimal("0.0001")

# ---------------------------------------------------------------------------
# F12 产品体积主数据模板（09 号 §二 字段清单；A18）
# ---------------------------------------------------------------------------
PV_COLUMNS = [
    "sap_code",             # 主键（D4）：药物 SAP 编码
    "drug_name",            # 药品名称（真实订单 F 列）
    "project_id",           # 仅作容量矩阵键（A20：与 sap_code 无映射关系，不互推）
    "length_mm",            # 最小发货包装外尺寸
    "width_mm",
    "height_mm",
    "dim_unit",             # mm / cm
    "dim_volume_l_calc",    # 只读推导 = L*W*H/1e6（Q4）
    "volume_l_per_unit",    # 生效单件体积（L，Q4）；默认取推导值
    "volume_source",        # calc / manual
    "override_reason",      # volume_source=manual 时必填
    "packaging_spec",       # 包装规格
    "unit",                 # 盒/瓶/支
    "data_version",         # 版本号，必填
    "effective_from",
    "effective_to",
    "source",               # 供应商/项目方/实测/申报
    "status",               # 生效/停用/待核实
    "remark",
]

# ---------------------------------------------------------------------------
# F13 箱型几何规格模板（09 号 §三 + 10 号 box_geo_spec；A19）
# 有效容积 D2：内尺寸体积 × 系数；缺内尺寸才退化「标称容积 × 系数」并标注
# ---------------------------------------------------------------------------
GEO_COLUMNS = [
    "supplier_id",          # 箱型按供应商区分（支持「只用某一家供应商的箱型」）
    "box_id",
    "box_name",
    "nominal_volume_l",     # 标称容积（L）——B1 落档查价只用它
    "inner_l_mm",           # 箱内尺寸（正方体模拟）
    "inner_w_mm",
    "inner_h_mm",
    "dim_unit",
    "effective_volume_l",   # 只读推导（Q2）= 内尺寸体积 × 系数；技术列 usable_volume_l
    "volume_threshold_factor",  # 系数 alpha（0<f<=1，模拟值，须供应商书面确认）
    "alpha_source",
    "alpha_confirmed_by",
    "alpha_confirmed_at",
    "load_threshold_T",     # 沿用批级 RuleConfig.T，不按箱型重复设置（留空）
    "data_version",
    "effective_from",
    "effective_to",
    "source",
    "status",
    "remark",
]

# A20 / D4：订单品规明细（一行一品规；同票同温区多 SAP 允许混装）
LINE_COLUMNS = [
    "order_id", "line_no", "sap_code", "drug_name", "qty", "unit",
    "project_id", "zone_raw", "dest_city", "origin_override",
    "business_date", "remark",
]

SUPPLIERS = [
    ("S1", "生生物流", "1.00"),
    ("S2", "中集冷云", "0.93"),
    ("S3", "华冷医药物流", "1.06"),
]

# 用户 A19 指定的 6 个标称容积（L）→ 正方体内尺寸（mm）
VOLUME_SPECS = [28, 56, 70, 97, 130, 290]

# 每家供应商提供的箱型集合（刻意不同，让「单供应商模拟」有区分度）
SUPPLIER_BOXES = {
    "S1": ["BX28", "BX56", "BX70", "BX97", "BX130", "BX290"],
    "S2": ["BX28", "BX56", "BX70", "BX130"],                 # 缺 97 / 290
    "S3": ["BX56", "BX97", "BX130", "BX290"],                # 缺 28 / 70
}

# 体积档（含 V6 覆盖 290L）；落档一律按标称容积
BANDS_V2 = [
    ("V1", "0-15L", "0", "15", "0.80"),
    ("V2", "16-30L", "16", "30", "1.00"),
    ("V3", "31-60L", "31", "60", "1.30"),
    ("V4", "61-100L", "61", "100", "1.70"),
    ("V5", "101-130L", "101", "130", "2.10"),
    ("V6", "131-300L", "131", "300", "3.20"),
]
BOX2BAND_V2 = {
    "BX28": "V2", "BX56": "V3", "BX70": "V4",
    "BX97": "V4", "BX130": "V5", "BX290": "V6",
}

ROUTES_V2 = [
    ("苏州", "北京", "300"), ("苏州", "上海", "200"),
    ("苏州", "杭州", "260"), ("苏州", "广州", "420"),
    ("苏州", "南京", "280"), ("上海", "上海", "180"),
]

ALPHA = "0.80"  # 模拟值；明确标注「非默认、须供应商逐箱书面确认」


def _cube_inner(v_l):
    """标称容积 -> 正方体内尺寸边长（mm，取整）。"""
    return round((v_l * 1_000_000) ** (1 / 3))


def _inner_volume_l(a_mm):
    return (Decimal(a_mm) ** 3 / Decimal(1_000_000)).quantize(Q4, rounding=ROUND_HALF_UP)


def _dim_vol(l, w, h, dim_unit="mm"):
    d = Decimal(1_000_000) if dim_unit == "mm" else Decimal(1_000)
    return (Decimal(l) * Decimal(w) * Decimal(h) / d).quantize(Q4, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# A18 产品体积主数据（8 个品规；含 1 行人工覆盖、1 行尺寸缺失用于零静默验证）
# ---------------------------------------------------------------------------
def make_product_volume():
    rows = [
        # sap, drug, project, L, W, H, unit, calc? , manual?, reason, spec, unit, ...
        ("CN05-IBI363010", "注射用重组蛋白A", "P001", "100", "80", "60", "mm", "", "", "", "5支/盒", "盒"),
        ("CN04-IBI363019", "注射用单抗B", "P001", "150", "100", "80", "mm", "", "", "", "1支/盒", "盒"),
        ("CN04-IBI363020", "口服溶液C", "P001", "90", "70", "50", "mm", "", "", "", "30片/瓶", "瓶"),
        ("CN05-024", "冻干粉针D", "P002", "200", "150", "100", "mm", "", "", "", "10瓶/盒", "盒"),
        ("CN05-IBI363005", "片剂E", "P002", "120", "90", "70", "mm", "", "", "", "20片/盒", "盒"),
        ("CN05-IBI363006", "胶囊F", "P002", "180", "120", "90", "mm", "", "", "", "30粒/瓶", "瓶"),
        ("CN03-IBI362001", "大容量制剂G", "P003", "250", "180", "120", "mm", "", "", "", "1袋/盒", "盒"),
        # 人工覆盖：申报体积与推导值不同，须留痕
        ("CN05-IBI363011", "检测试剂盒H", "P003", "110", "85", "65", "mm", "", "0.6500",
         "含内置蓄冷片，实测外体积大于几何推导值，包装工程 2026-12-01 书面确认", "1套/盒", "盒"),
    ]
    out = []
    for sap, drug, proj, l, w, h, du, _, manual, reason, spec, unit in rows:
        calc = _dim_vol(l, w, h, du)
        is_manual = bool(manual)
        vol = Decimal(manual) if is_manual else calc
        out.append({
            "sap_code": sap, "drug_name": drug, "project_id": proj,
            "length_mm": l, "width_mm": w, "height_mm": h, "dim_unit": du,
            "dim_volume_l_calc": str(calc),
            "volume_l_per_unit": str(vol.quantize(Q4, rounding=ROUND_HALF_UP)),
            "volume_source": "manual" if is_manual else "calc",
            "override_reason": reason, "packaging_spec": spec, "unit": unit,
            "data_version": "PV-2026Q4-V1", "effective_from": "2026-10-01",
            "effective_to": "", "source": "实测" if is_manual else "项目方",
            "status": "生效", "remark": "模拟样本" if not is_manual else "模拟样本-人工覆盖留痕",
        })
    write_csv(DATA / "产品体积主数据.csv",
              [[r[c] for c in PV_COLUMNS] for r in out], header=PV_COLUMNS)
    return len(out)


# ---------------------------------------------------------------------------
# A19 箱型几何规格（6 容积 × 各家提供的箱型；S2/BX130 故意留空 alpha 验 T25）
# ---------------------------------------------------------------------------
def make_box_geo():
    nominal = {f"BX{v}": v for v in VOLUME_SPECS}
    inner = {f"BX{v}": _cube_inner(v) for v in VOLUME_SPECS}
    out = []
    for sid, _, _ in SUPPLIERS:
        for box in SUPPLIER_BOXES[sid]:
            a = inner[box]
            iv = _inner_volume_l(a)
            # S2 的 BX130 故意「alpha 未确认」：不参与体积模拟，但 max_qty 主链路仍在
            alpha_missing = (sid == "S2" and box == "BX130")
            factor = "" if alpha_missing else ALPHA
            usable = "" if alpha_missing else str(
                (iv * Decimal(ALPHA)).quantize(Q2, rounding=ROUND_HALF_UP))
            out.append({
                "supplier_id": sid, "box_id": box,
                "box_name": f"{nominal[box]}L 保温箱",
                "nominal_volume_l": str(nominal[box]),
                "inner_l_mm": str(a), "inner_w_mm": str(a), "inner_h_mm": str(a),
                "dim_unit": "mm", "effective_volume_l": usable,
                "volume_threshold_factor": factor,
                "alpha_source": "" if alpha_missing else "模拟值-须供应商书面确认",
                "alpha_confirmed_by": "" if alpha_missing else "模拟-待QA书面确认",
                "alpha_confirmed_at": "" if alpha_missing else "2026-12-07(模拟)",
                "load_threshold_T": "", "data_version": "GEO-2026Q4-V1",
                "effective_from": "2026-10-01", "effective_to": "",
                "source": "模拟", "status": "待核实" if alpha_missing else "生效",
                "remark": "模拟：正方体内尺寸" if not alpha_missing
                          else "模拟：alpha 未确认，验证 ALPHA_UNCONFIRMED 不阻塞 max_qty 主链路",
            })
    write_csv(DATA / "箱型几何规格.csv",
              [[r[c] for c in GEO_COLUMNS] for r in out], header=GEO_COLUMNS)
    return len(out)


# ---------------------------------------------------------------------------
# A20 / D4：订单品规明细（品规行列表）
#   V001 单品规 / V002 同温区多 SAP 混装 / V003 体积前置过滤改变选箱
#   V004 SAP 未匹配（红级阻断、不静默改选箱）/ V005 单票多温区(B2) / V006 人工覆盖品规
# ---------------------------------------------------------------------------
def make_order_lines():
    rows = [
        ("V001", "1", "CN05-IBI363010", "注射用重组蛋白A", "20", "盒", "P001",
         "2-8℃", "北京", "", "2026-12-08", "单品规：总体积 9.60L"),
        # 同票同温区 3 个 SAP 混装，逐 SAP 累加：4.8 + 12.0 + 6.3 = 23.10L，qty=40
        ("V002", "1", "CN05-IBI363010", "注射用重组蛋白A", "10", "盒", "P001",
         "2-8℃", "上海", "", "2026-12-08", "同温区多SAP混装 行1"),
        ("V002", "2", "CN04-IBI363019", "注射用单抗B", "10", "盒", "P001",
         "2-8℃", "上海", "", "2026-12-08", "同温区多SAP混装 行2"),
        ("V002", "3", "CN04-IBI363020", "口服溶液C", "20", "瓶", "P001",
         "2-8℃", "上海", "", "2026-12-08", "同温区多SAP混装 行3"),
        # 3.0L × 12 = 36L：BX28(有效22.48L) 方案被体积约束淘汰 -> 选更大箱
        ("V003", "1", "CN05-024", "冻干粉针D", "12", "盒", "P002",
         "2-8℃", "杭州", "", "2026-12-08", "T27重写：体积前置过滤改变选箱结果"),
        # SAP 在主数据中不存在 -> SAP_UNMATCHED 红级阻断、不出预约单、不静默改选箱
        ("V004", "1", "CN99-NOT-EXIST", "未维护品规Z", "8", "盒", "P002",
         "2-8℃", "广州", "", "2026-12-08", "T27兜底：冲突不静默、原因码可下钻"),
        # 单票多温区：按 zone 拆 2 个独立发运单元（B2 法规硬约束）
        ("V005", "1", "CN05-IBI363005", "片剂E", "16", "盒", "P002",
         "2-8℃", "南京", "", "2026-12-08", "多温区 行1"),
        ("V005", "2", "CN03-IBI362001", "大容量制剂G", "6", "盒", "P003",
         "负20-负100℃（干冰）", "南京", "", "2026-12-08", "多温区 行2(干冰)"),
        # 人工覆盖品规 + 逐票 override 起点
        ("V006", "1", "CN05-IBI363011", "检测试剂盒H", "30", "盒", "P003",
         "15~25℃", "上海", "上海", "2026-12-08", "人工覆盖体积 + 起点override"),
        # T27 端到端：人工 max_qty 偏大（20/箱）但 BX28 有效容积仅 22.48L，
        # 12 件 × 3.0L = 36L 装不下 -> 前置过滤剔除 BX28 方案、改选 BX56。
        # 同时订单行 project_id=P004 与产品主数据里该 SAP 的 project_id=P002 不同，
        # 正是 A20「项目号与 SAP 无映射关系」：两键各自独立、不互推、不建映射表。
        ("V007", "1", "CN05-024", "冻干粉针D", "12", "盒", "P004",
         "2-8℃", "北京", "", "2026-12-08", "T27端到端：数量可行但体积不可行，前置过滤改变选箱"),
    ]
    write_csv(DATA / "订单品规明细.csv", rows, header=LINE_COLUMNS)
    return len(rows)


# ---------------------------------------------------------------------------
# 分配模拟专用：容量矩阵（人工，D5 不自动替代）/ 体积档映射 / 温区白名单
# ---------------------------------------------------------------------------
def make_allocation_master():
    # max_qty 仍按 project_id × box 给（D4 问号结论），不按 sap 拆
    cap = []
    for proj, base in (("P001", 4.0), ("P002", 2.0), ("P003", 1.2)):
        for v in VOLUME_SPECS:
            cap.append((proj, f"BX{v}", str(max(1, int(base * v / 10))), "盒/瓶/支"))
    # P004（T27 端到端）：BX28 给 12（qty=12 恰好 1 箱且 load=1.00，成为数量字典序最优），
    # 其余给 20。BX28 有效容积 22.48L < 总体积 36L -> 方案级体积剔除 -> 改选 BX56。
    # 人工 max_qty=12 与几何推导值 floor(22.48/3.0)=7 冲突 -> cross_check_status=conflict，
    # 但按 D5 推导值不自动替代，max_qty 仍保持 12。
    for v in VOLUME_SPECS:
        cap.append(("P004", f"BX{v}", "12" if v == 28 else "20", "盒/瓶/支"))
    write_csv(DATA / "分配模拟容量矩阵.csv", cap,
              header=["project_id", "box_id", "max_qty", "unit"])

    # 具名箱型 → 体积档映射（按标称容积落档；B1 映射开关）
    bvm = []
    for sid, _, _ in SUPPLIERS:
        for grp in ("G1", "G3"):
            for box in SUPPLIER_BOXES[sid]:
                bvm.append((sid, grp, box, BOX2BAND_V2[box]))
    write_csv(DATA / "分配模拟体积档映射.csv", bvm,
              header=["supplier_id", "price_zone_group_id", "box_id", "volume_band_id"])

    # 温区允许箱型白名单（B2 前置；干冰仅大箱）
    zb = []
    for z in ("Z_2_8", "Z_15_25", "Z_20_25", "Z_20_30", "Z_NEG25_15"):
        for v in VOLUME_SPECS:
            zb.append((z, f"BX{v}"))
    for v in (56, 130, 290):
        zb.append(("Z_DRYICE", f"BX{v}"))
    write_csv(DATA / "分配模拟温区箱型.csv", zb,
              header=["zone_id", "box_id"])
    return len(cap), len(bvm), len(zb)


# ---------------------------------------------------------------------------
# 分配模拟报价（统一 22 列模板，三家 × G1/G3 × V1-V6 × 线路）
# ---------------------------------------------------------------------------
def _quote_row(sid, sname, coef, grp, band, origin, dest, price):
    return {
        "supplier_id": sid, "supplier_name": sname,
        "quote_version": f"ALLOC-2026Q4-{sid}", "effective_from": "2026-10-01",
        "effective_to": "", "currency": "CNY", "tax_included": "Y",
        "price_type": "per_band", "price_zone_group_id": grp,
        "price_zone_group_name": f"组{grp[-1]}",
        "group_zones": "2-8℃|15-25℃" if grp == "G1" else "负20-负100℃（干冰）",
        "volume_band_id": band[0], "band_label": band[1],
        "min_l": band[2], "max_l": band[3],
        "origin_city": origin, "dest_city": dest, "unit_price": price,
        "lead_time_h": "24", "surcharge_type": "", "source_ref": "模拟报价",
        "remark": "模拟、非真实",
    }


def make_allocation_quotes():
    QV2.mkdir(parents=True, exist_ok=True)
    for sid, sname, coef in SUPPLIERS:
        rows = []
        for grp in ("G1", "G3"):
            for band in BANDS_V2:
                for origin, dest, base in ROUTES_V2:
                    p = (Decimal(base) * Decimal(band[4]) * Decimal(coef)
                         * (Decimal("1.5") if grp == "G3" else Decimal(1)))
                    rows.append(_quote_row(sid, sname, coef, grp, band, origin, dest,
                                           str(p.quantize(Q2, rounding=ROUND_HALF_UP))))
        body = [[r[c] for c in TEMPLATE_COLUMNS] for r in rows]
        fname = f"分配报价_{sid}_{sname}"
        if sid == "S3":
            write_xlsx(QV2 / f"{fname}.xlsx", [("报价", [TEMPLATE_COLUMNS] + body)])
        else:
            write_csv(QV2 / f"{fname}.csv", body, header=TEMPLATE_COLUMNS)
    return len(SUPPLIERS)


# ---------------------------------------------------------------------------
# F12 / F13 独立空白模板（csv + xlsx，两 sheet，不改 22 列统一报价模板）
# ---------------------------------------------------------------------------
def _template_sheets(columns, notes, example_row):
    return [("填报模板", [columns, example_row]), ("填写说明", notes)]


def make_templates():
    pv_notes = [
        ["字段", "是否必填", "含义与填写要求"],
        ["sap_code", "必填", "产品主数据主键（D4）；真实订单 G 列药物 SAP 编码；以它反查单件体积"],
        ["drug_name", "必填", "药品名称，真实订单 F 列原文"],
        ["project_id", "必填", "仅用于查「项目×箱型 max_qty 容量矩阵」；A20：与 sap_code 无映射关系，两个键各自独立、不互推、不建映射表"],
        ["length_mm / width_mm / height_mm", "必填", "最小发货包装【外尺寸】长宽高（非药品本体）；正数，不得留空或填 0"],
        ["dim_unit", "必填", "mm（建议）/ cm；枚举，不接受混填，缺失不做单位猜测"],
        ["dim_volume_l_calc", "只读", "工具推导 = L×W×H/1e6（mm）；不由人工填"],
        ["volume_l_per_unit", "必填", "生效单件体积(L)；默认取推导值；人工覆盖时见 volume_source"],
        ["volume_source", "自动", "calc / manual；为 manual 时 override_reason 必填"],
        ["override_reason", "条件必填", "人工覆盖原因，逐行留痕（QA 审批口径 A22）"],
        ["packaging_spec / unit", "必填", "包装规格与最小包装单位（盒/瓶/支）"],
        ["data_version", "必填", "版本号，如 PV-2026Q4-V1；无版本不予受理"],
        ["effective_from / effective_to", "必填 / 选填", "生效日；留空长期有效；同 sap_code 生效区间不重叠"],
        ["source / status", "必填", "来源（供应商/项目方/实测/申报）；状态（生效/停用/待核实）"],
        ["remark", "选填", "备注"],
        ["", "", ""],
        ["填报硬约束", "", "1. 列名与顺序不可增删改；新增品规 = 新增一行，不改程序"],
        ["", "", "2. 单件体积只由长宽高推导；人工覆盖必须留 override_reason，工具不静默采用"],
        ["", "", "3. 表头不一致 → FATAL 整批阻断；重复 sap_code+data_version → FATAL，不静默取其一"],
        ["", "", "4. 尺寸/体积缺项显式标「未维护」进待维护清单，不当 0、不进模拟"],
        ["", "", "5. 本模板与 22 列统一报价模板并列、互不扩列"],
        ["", "", "6. 所有数值为模拟数据时须在 remark 标注；真实值由项目方/包装工程提供"],
    ]
    pv_example = [
        "CN05-IBI363010", "示例药品", "P001", "100", "80", "60", "mm",
        "0.4800", "0.4800", "calc", "", "5支/盒", "盒", "PV-2026Q4-V1",
        "2026-10-01", "", "项目方", "生效", "示例行，正式填报时请删除",
    ]
    write_csv(ROOT / "产品体积主数据_空白.csv", [pv_example], header=PV_COLUMNS)
    write_xlsx(ROOT / "产品体积主数据_空白.xlsx",
               _template_sheets(PV_COLUMNS, pv_notes, pv_example))

    geo_notes = [
        ["字段", "是否必填", "含义与填写要求"],
        ["supplier_id / box_id", "必填", "箱型按供应商区分；同一 box_id 不同供应商内尺寸不同须分行"],
        ["box_name / nominal_volume_l", "必填", "箱型名称与标称容积(L)；B1 落档查价一律按标称容积，不用有效容积"],
        ["inner_l_mm / inner_w_mm / inner_h_mm", "必填", "箱内尺寸（扣保温层后可用空间）；缺内尺寸才退化标称×系数并出 BOX_INNER_DIMS_MISSING"],
        ["dim_unit", "必填", "mm / cm"],
        ["effective_volume_l", "只读", "有效容积(L, Q2) = 内尺寸体积 × 系数；仅用于体积模拟，绝不参与落档查价"],
        ["volume_threshold_factor", "必填", "系数 alpha，0<f<=1；不设默认，须供应商逐箱书面确认；缺失 → 该箱型不参与体积模拟（黄级，不阻塞 max_qty 主链路）"],
        ["alpha_source / alpha_confirmed_by / at", "条件必填", "系数来源与书面确认留痕"],
        ["load_threshold_T", "留空", "沿用批级 RuleConfig.T=0.50，不按箱型重复设置；与 alpha 语义不同、不得互相代替"],
        ["data_version / effective_from / status", "必填", "版本化字段，与 F12 同风格"],
        ["remark", "选填", "备注"],
        ["", "", ""],
        ["填报硬约束", "", "1. 列名与顺序不可增删改；新增箱型 = 新增一行"],
        ["", "", "2. 系数不设默认值，工具不会用 0.8 / 1.0 静默代填（FACTOR_OUT_OF_RANGE / ALPHA_UNCONFIRMED）"],
        ["", "", "3. 本轮 A19 模拟按正方体对应 28/56/70/97/130/290L 生成内尺寸；真实值由供应商提供"],
        ["", "", "4. 本模板与 22 列统一报价模板并列、互不扩列"],
    ]
    a28 = _cube_inner(28)
    geo_example = [
        "S1", "BX28", "28L 保温箱", "28", str(a28), str(a28), str(a28), "mm",
        str((_inner_volume_l(a28) * Decimal("0.80")).quantize(Q2, rounding=ROUND_HALF_UP)),
        "0.80", "供应商书面确认", "张QA", "2026-10-01", "", "GEO-2026Q4-V1",
        "2026-10-01", "", "供应商", "生效", "示例行，正式填报时请删除",
    ]
    write_csv(ROOT / "箱型几何规格_空白.csv", [geo_example], header=GEO_COLUMNS)
    write_xlsx(ROOT / "箱型几何规格_空白.xlsx",
               _template_sheets(GEO_COLUMNS, geo_notes, geo_example))
    return 2


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    n_pv = make_product_volume()
    n_geo = make_box_geo()
    n_line = make_order_lines()
    n_cap, n_bvm, n_zb = make_allocation_master()
    n_sup = make_allocation_quotes()
    n_tpl = make_templates()
    print(f"A18 产品体积主数据      : {n_pv} 行")
    print(f"A19 箱型几何规格        : {n_geo} 行（{len(VOLUME_SPECS)} 容积 x 各家提供集合）")
    print(f"A20 订单品规明细        : {n_line} 行（含同温区多 SAP 混装 / 多温区 / 未匹配）")
    print(f"容量矩阵 {n_cap} / 体积档映射 {n_bvm} / 温区白名单 {n_zb} 行")
    print(f"分配模拟报价供应商      : {n_sup} 家（统一 22 列模板，含 .xlsx）")
    print(f"独立空白模板            : {n_tpl} 份（F12 产品体积 / F13 箱型几何，csv+xlsx）")
    print("提示：全部为模拟测试数据，非真实。")


if __name__ == "__main__":
    main()
