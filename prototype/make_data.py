# -*- coding: utf-8 -*-
"""生成统一报价模板（可下载/可上传）+ 模拟测试数据。

重要：data/ 下所有数据均为【模拟测试数据】，仅用于验证功能可用性，
不是真实报价、不是真实订单，也不代表任何供应商的实际价格。
真实数据由供应商按统一模板重报后再替换。
"""
from __future__ import annotations

from pathlib import Path
from common import TEMPLATE_COLUMNS, write_csv, write_xlsx

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
QUOTES = DATA / "quotes"

SUPPLIERS = [
    ("S1", "生生物流", "1.00"),
    ("S2", "中集冷云", "0.95"),
    ("S3", "新增供应商（示例：华冷医药物流）", "1.08"),
]

GROUPS = {
    "G1": "2-8℃|15-25℃|20-25℃|20-30℃|负25-负15℃（含温度记录）",
    "G2": "0-30℃(含温度记录)",
    "G3": "负20-负100℃（干冰）",
}

BANDS = [
    ("V1", "0-15L", "0", "15", "0.8"),
    ("V2", "16-30L", "16", "30", "1.0"),
    ("V3", "31-60L", "31", "60", "1.3"),
    ("V4", "61-100L", "61", "100", "1.7"),
    ("V5", "101-130L", "101", "130", "2.1"),
]

BOXES = [
    ("BX07", "7L 保温箱", "7"),
    ("BX15", "15L 保温箱", "15"),
    ("BX28", "28L 保温箱", "28"),
    ("BX56", "56L 保温箱", "56"),
    ("BX130", "130L 保温箱", "130"),
]

ROUTES = [
    ("苏州", "北京", "300"),
    ("苏州", "杭州", "260"),
    ("苏州", "上海", "200"),
    ("上海", "上海", "180"),
    ("苏州", "广州", "420"),
    ("苏州", "安庆", "330"),
    ("苏州", "南京", "280"),
]


def _price(base, band_coef, sup_coef, dry=False):
    v = float(base) * float(band_coef) * float(sup_coef) * (1.5 if dry else 1.0)
    return f"{v:.2f}"


def make_template():
    """统一报价模板：一份模板，所有供应商通用，列名/顺序/含义完全一致。"""
    example = {
        "supplier_id": "S1",
        "supplier_name": "生生物流",
        "quote_version": "2026Q4-V1",
        "effective_from": "2026-10-01",
        "effective_to": "",
        "currency": "CNY",
        "tax_included": "Y",
        "price_type": "per_band",
        "price_zone_group_id": "G1",
        "price_zone_group_name": "组1（多温区同价）",
        "group_zones": GROUPS["G1"],
        "volume_band_id": "V1",
        "band_label": "0-15L",
        "min_l": "0",
        "max_l": "15",
        "origin_city": "苏州",
        "dest_city": "北京",
        "unit_price": "240.00",
        "lead_time_h": "24",
        "surcharge_type": "",
        "source_ref": "报价表#苏州!D4",
        "remark": "示例行，正式填报时请删除",
    }
    header_row = [example[c] for c in TEMPLATE_COLUMNS]
    write_csv(ROOT / "统一报价模板_空白.csv", [header_row], header=TEMPLATE_COLUMNS)

    notes = [
        ["字段", "是否必填", "含义与填写要求"],
        ["supplier_id", "必填", "供应商唯一编码，新增供应商只需换一个编码，不改模板"],
        ["supplier_name", "必填", "供应商名称"],
        ["quote_version", "必填", "报价版本号，如 2026Q4-V1；无版本的历史报价不予受理"],
        ["effective_from", "必填", "生效日 YYYY-MM-DD，用于按业务日期命中当时费率"],
        ["effective_to", "选填", "失效日；留空表示长期有效，新版本导入时自动失效旧版"],
        ["currency", "必填", "币种，默认 CNY"],
        ["tax_included", "必填", "是否含税：Y / N / UNKNOWN 三态，禁止留空"],
        ["price_type", "必填", "per_band=体积档单价（主网格）；surcharge=分项费用"],
        ["price_zone_group_id", "per_band 必填", "报价温区组 ID，同一组内温区价格一致"],
        ["price_zone_group_name", "选填", "组名原文，便于人工核对"],
        ["group_zones", "必填", "该组包含哪些【业务温区】，用 | 逐条列全。工具据此建立逐温区→组映射；不同温区仍严禁混装"],
        ["volume_band_id", "per_band 必填", "体积档 ID，各家可自定义档位数量与边界"],
        ["band_label", "必填", "档位标签，如 0-15L"],
        ["min_l / max_l", "必填", "档位体积上下限（L），同一 band_id 全表必须一致且区间不重叠"],
        ["origin_city / dest_city", "必填", "始发/目的城市，一律填【标准城市名】（地级市/自治州/地区），不得填省级"],
        ["unit_price", "必填", "该档单价（元/箱），必须是数字。禁止「含专车200」「实报实销」等文本占位"],
        ["lead_time_h", "选填", "时效（小时）"],
        ["surcharge_type", "仅分项行填", "整车/液氮/保险/加点/超远/专车等；本期登记但不纳入总运费"],
        ["source_ref", "选填", "原始出处（文件/sheet/单元格），用于逐票追溯"],
        ["remark", "选填", "备注"],
        ["", "", ""],
        ["填报硬约束", "", "1. 所有供应商使用同一份模板，列名、顺序不可增删改"],
        ["", "", "2. 一行 = 一个「供应商×温区组×体积档×线路」的单价（长表），不要做成矩阵"],
        ["", "", "3. 城市写标准名；带「市」/不带「市」由工具归一，但不得写「云南省」等省级"],
        ["", "", "4. 单价只填数字；缺价格请留空并在 remark 说明，工具会显式报错，不会用 0 或相邻值代填"],
        ["", "", "5. 同一线路同一档只允许一条有效价；重复会被 FATAL 阻断，不静默取其一"],
        ["", "", "6. 新增供应商 = 新增一个同样表头的文件放入 quotes/，无需改程序"],
    ]
    write_xlsx(ROOT / "统一报价模板_空白.xlsx", [
        ("报价模板", [TEMPLATE_COLUMNS, header_row]),
        ("填写说明", notes),
    ])
    return TEMPLATE_COLUMNS


def _quote_row(sid, sname, ver, group, zones, band, origin, dest, price,
               source_ref="", remark="", price_type="per_band", surcharge=""):
    return {
        "supplier_id": sid, "supplier_name": sname, "quote_version": ver,
        "effective_from": "2026-10-01", "effective_to": "",
        "currency": "CNY", "tax_included": "Y", "price_type": price_type,
        "price_zone_group_id": group, "price_zone_group_name": f"组{group[-1]}",
        "group_zones": zones,
        "volume_band_id": band[0], "band_label": band[1],
        "min_l": band[2], "max_l": band[3],
        "origin_city": origin, "dest_city": dest,
        "unit_price": price, "lead_time_h": "24",
        "surcharge_type": surcharge, "source_ref": source_ref, "remark": remark,
    }


def make_quotes():
    """三家供应商，全部使用同一模板；S3 演示「未来新增供应商」。"""
    QUOTES.mkdir(parents=True, exist_ok=True)
    for sid, sname, coef in SUPPLIERS:
        rows = []
        for group, zones in (("G1", GROUPS["G1"]), ("G3", GROUPS["G3"])):
            for band in BANDS:
                for origin, dest, base in ROUTES:
                    # S2/S3 故意缺部分线路，用于验证「方案不完整不参与推荐，但仍并列展示」
                    if sid == "S2" and dest == "南京":
                        continue
                    if sid == "S3" and (dest == "南京" or (origin, dest) == ("上海", "上海")):
                        continue
                    rows.append(_quote_row(
                        sid, sname, f"2026Q4-{sid}", group, zones, band,
                        origin, dest, _price(base, band[4], coef, dry=(group == "G3")),
                        source_ref=f"{sname}#报价!{band[0]}/{origin}-{dest}",
                    ))
        # 演示脏数据（零静默）：混在 S1 文件末尾
        if sid == "S1":
            rows.append(_quote_row(sid, sname, "2026Q4-S1", "G1", GROUPS["G1"],
                                   BANDS[0], "苏州", "北京", "240.00",
                                   remark="重复行：验证 DUPLICATE_RATE"))
            rows.append(_quote_row(sid, sname, "2026Q4-S1", "G1", GROUPS["G1"],
                                   BANDS[0], "宁波", "杭州", "含专车200",
                                   remark="文本占位：验证 NON_NUMERIC_PRICE"))
            rows.append(_quote_row(sid, sname, "2026Q4-S1", "G1", GROUPS["G1"],
                                   BANDS[0], "苏州", "杭州", "", price_type="surcharge",
                                   surcharge="整车", remark="分项：验证 SURCHARGE_NOT_CONSUMED"))
        body = [[r[c] for c in TEMPLATE_COLUMNS] for r in rows]
        fname = f"统一模板_{sid}_{sname.split('（')[0]}"
        if sid == "S3":
            # 新增供应商用 .xlsx 上传，验证「不同格式、同一模板」都能接入
            write_xlsx(QUOTES / f"{fname}.xlsx", [("报价", [TEMPLATE_COLUMNS] + body)])
        else:
            write_csv(QUOTES / f"{fname}.csv", body, header=TEMPLATE_COLUMNS)


def make_master():
    # 区域字典：按地级市；两家写法（带市/不带市）都登记为同一标准城市
    region = [
        ("苏州", "苏州", "city"), ("北京", "北京", "city"),
        ("北京市", "北京", "city"), ("上海", "上海", "city"),
        ("上海市", "上海", "city"), ("杭州", "杭州", "city"),
        ("广州", "广州", "city"), ("广州市", "广州", "city"),
        ("安庆", "安庆", "city"), ("南京", "南京", "city"),
        ("拉萨", "拉萨", "city"), ("宁波", "宁波", "city"),
        ("楚雄彝族自治州", "楚雄彝族自治州", "自治州"),
    ]
    write_csv(DATA / "区域字典.csv", region,
              header=["raw_city", "standard_city", "region_level"])

    # 业务温区字典：逐温区（B2），一个报价组含多个温区只是因为价格一致
    zones = [
        ("Z_2_8", "G1", "2-8℃", "2-8℃|2℃~8℃|2-8 ℃", "N"),
        ("Z_15_25", "G1", "15-25℃", "15~25℃|15℃~25℃|15-25℃", "N"),
        ("Z_20_25", "G1", "20-25℃", "20-25℃", "N"),
        ("Z_20_30", "G1", "20-30℃", "20-30℃", "N"),
        ("Z_NEG25_15", "G1", "负25-负15℃", "负25-负15℃", "N"),
        ("Z_0_30", "G2", "0-30℃", "0-30℃(含温度记录)", "N"),
        ("Z_DRYICE", "G3", "负20-负100℃（干冰）", "负20-负100℃（干冰）", "Y"),
    ]
    write_csv(DATA / "业务温区字典.csv", zones,
              header=["zone_id", "price_zone_group_id", "zone_name", "raw_aliases", "is_dry_ice"])

    # B1：具名箱型目录（保留体积档字段，容量以 max_qty 数量为准）
    write_csv(DATA / "具名箱型目录.csv", BOXES,
              header=["box_id", "box_name", "volume_l"])

    # 项目×箱型容量矩阵（A01）
    cap = [
        ("P001", "BX07", "10", "盒"), ("P001", "BX15", "24", "盒"),
        ("P001", "BX28", "48", "盒"), ("P001", "BX56", "96", "盒"),
        ("P001", "BX130", "200", "盒"),
        ("P002", "BX07", "8", "瓶"), ("P002", "BX15", "20", "瓶"),
        ("P002", "BX28", "40", "瓶"), ("P002", "BX56", "80", "瓶"),
        ("P003", "BX07", "5", "盒"), ("P003", "BX15", "12", "盒"),
        ("P003", "BX28", "25", "盒"), ("P003", "BX56", "50", "盒"),
    ]
    write_csv(DATA / "项目箱型容量矩阵.csv", cap,
              header=["project_id", "box_id", "max_qty", "unit"])

    # 温区↔允许箱型白名单（B1「不同温区不同箱型」）
    zb = []
    for z in ("Z_2_8", "Z_15_25", "Z_20_25", "Z_20_30", "Z_NEG25_15"):
        for b, _, _ in BOXES:
            zb.append((z, b))
    for b in ("BX28", "BX56"):     # 干冰只允许专用箱
        zb.append(("Z_DRYICE", b))
    write_csv(DATA / "温区允许箱型.csv", zb, header=["zone_id", "box_id"])

    # 体积档（各家可自定义；此处三家共用一套以简化演示）
    vb = []
    for sid, _, _ in SUPPLIERS:
        for g in ("G1", "G2", "G3"):
            for i, (bid, label, lo, hi, _) in enumerate(BANDS, 1):
                vb.append((sid, g, bid, label, lo, hi, str(i)))
    write_csv(DATA / "体积档.csv", vb,
              header=["supplier_id", "price_zone_group_id", "volume_band_id",
                      "band_label", "min_l", "max_l", "sort_order"])

    # B1 开关：箱型→体积档映射。S2 故意缺 (S2,G1,BX130) 用于验证「映射不齐不出金额」
    bvm = []
    box2band = {"BX07": "V1", "BX15": "V1", "BX28": "V2", "BX56": "V3", "BX130": "V5"}
    for sid, _, _ in SUPPLIERS:
        for g in ("G1", "G2", "G3"):
            for b, _, _ in BOXES:
                if sid == "S2" and g == "G1" and b == "BX130":
                    continue
                bvm.append((sid, g, b, box2band[b]))
    write_csv(DATA / "箱型体积档映射.csv", bvm,
              header=["supplier_id", "price_zone_group_id", "box_id", "volume_band_id"])

    # 单件体积（数量→体积的桥接口径，A08 / TP-2）
    write_csv(DATA / "单件体积.csv",
              [("P001", "盒", "0.5"), ("P002", "瓶", "0.25"), ("P003", "盒", "0.8")],
              header=["project_id", "unit", "volume_l_per_unit"])

    # 测试订单：覆盖默认苏州 / 逐票 override / 同组不同温区 / 单票多温区 / 干冰 /
    #           省级城市 / 未登记城市 / 线路缺价（人工补录）
    orders = [
        ("O001", "P001", "100", "盒", "2-8℃", "北京", "", "2026-12-08", "默认苏州"),
        ("O002", "P001", "100", "盒", "15~25℃", "北京", "", "2026-12-08", "与O001同组同价但不同温区，禁止合并"),
        ("O003", "P002", "60", "瓶", "2℃~8℃", "上海市", "上海", "2026-12-08", "逐票改起始点为上海"),
        ("O004", "P001", "30", "盒", "2-8℃|15~25℃", "杭州", "", "2026-12-08", "单票多温区，拆独立发运单元"),
        ("O005", "P003", "20", "盒", "负20-负100℃（干冰）", "广州", "", "2026-12-08", "干冰组，仅允许专用箱"),
        ("O007", "P001", "50", "盒", "2-8 ℃", "安庆市", "", "2026-12-08", "带市后缀归一到安庆"),
        ("O008", "P001", "100", "盒", "2-8℃", "南京", "", "2026-12-08", "S2/S3无此线路，验证方案不完整仍并列展示"),
        ("O009", "P001", "100", "盒", "2-8℃", "拉萨", "", "2026-12-08", "线路缺价，靠人工补录费率纳入"),
        ("O010", "P001", "100", "盒", "2-8℃", "杭州", "宁波", "2026-12-08", "报价表没有的起点类别，人工补录"),
        ("O011", "P001", "100", "盒", "2-8℃", "云南省", "", "2026-12-08", "省级：红级阻断，不得猜测城市"),
        ("O012", "P001", "100", "盒", "2-8℃", "喀什地区", "", "2026-12-08", "未登记城市：红级阻断"),
    ]
    write_csv(DATA / "测试订单.csv", orders,
              header=["order_id", "project_id", "qty", "unit", "zone_raw",
                      "dest_city", "origin_override", "business_date", "remark"])

    # B3：人工补录费用标准（显式留痕，进批次快照）
    manual_cols = TEMPLATE_COLUMNS + ["entered_by", "entered_at", "basis", "approved_by"]
    m1 = _quote_row("S1", "生生物流", "MANUAL-2026-12-08", "G1", GROUPS["G1"],
                    BANDS[4], "苏州", "拉萨", "1890.00",
                    source_ref="人工补录#1", remark="原报价表无苏州→拉萨线路")
    m1.update({"entered_by": "张运营", "entered_at": "2026-12-08 09:15",
               "basis": "供应商书面报价邮件 2026-12-07", "approved_by": "采购李"})
    m2 = _quote_row("S1", "生生物流", "MANUAL-2026-12-08", "G1", GROUPS["G1"],
                    BANDS[4], "宁波", "杭州", "546.00",
                    source_ref="人工补录#2", remark="报价表无「宁波」起点类别")
    m2.update({"entered_by": "张运营", "entered_at": "2026-12-08 09:20",
               "basis": "临时线路议价单", "approved_by": "采购李"})
    write_csv(DATA / "人工补录费率.csv",
              [[r.get(c, "") for c in manual_cols] for r in (m1, m2)],
              header=manual_cols)

    return len(orders)


if __name__ == "__main__":
    DATA.mkdir(parents=True, exist_ok=True)
    cols = make_template()
    make_quotes()
    n = make_master()
    print(f"模板列数: {len(cols)}")
    print(f"测试订单数: {n}")
    print("产出: 统一报价模板_空白.csv / .xlsx, data/*.csv, data/quotes/*.csv")
    print("提示: data/ 全部为模拟测试数据，非真实报价。")
