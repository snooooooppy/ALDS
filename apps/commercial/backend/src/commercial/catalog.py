"""Commercial master tables and order checks. All measurements use mm and g."""

import re
from decimal import Decimal

from fastapi import HTTPException

Row = dict[str, str]
Catalog = dict[str, list[Row]]
FIELDS = {
    "产品": "物料编码 品名 温区 长mm 宽mm 高mm 毛重g 朝向 最大层数 可承载物料 "
    "零担装箱方式 每箱内包装数 内长mm 内宽mm 内高mm 内重g",
    "仓库": "Site 物理仓 发货城市",
    "收货点": "收货点 客户 完整地址 省份 城市",
    "托盘": "托盘编码 长mm 宽mm 底高mm 限高mm 载重g 自重g",
    "车辆": "车型 内长mm 内宽mm 内高mm 载重g 托位 温区",
    "温控箱": "箱型 温区 内长mm 内宽mm 内高mm 长mm 宽mm 高mm 自重g 载重g "
    "适用车温区 随车占位 随车单价元",
    "供应商": "供应商 名称 默认省份",
    "报价": "报价编号 供应商 物理仓 省份 城市组合 方式 规格 基价元 加点费元 附加费元",
    "时效": "时效编号 供应商 物理仓 省份 城市 方式 时效小时",
}
COLUMNS = {k: v.split() for k, v in FIELDS.items()}
ORDER = ["Site", "原单号", "批号", "客户", "完整地址", "物料编码", "数量", "单位"]
INNER = COLUMNS["产品"][-5:]
ROTATIONS = {"XYZ", "YXZ", "XZY", "YZX", "ZXY", "ZYX"}


def require(ok: object, msg: str) -> None:
    if not ok:
        raise HTTPException(422, msg)


POSITIVE = r"[1-9][0-9]{0,8}"
MONEY = r"[0-9]{1,10}(?:\.[0-9]{1,2})?"
CARTONS = ("箱", "外箱", "完整外箱")


def carton_total(row: Row) -> str:
    qty = row.get("数量", "")
    return qty if row.get("单位") in CARTONS and re.fullmatch(POSITIVE, qty) else ""


def normalize(data: Catalog, locations: dict[tuple[str, str], int] | None = None) -> Catalog:
    errors: list[str] = []

    def check(ok: object, message: str) -> None:
        if not ok and len(errors) < 50:
            errors.append(message)

    def location(kind: str, row: Row, index: int) -> str:
        key = row.get(COLUMNS[kind][0], "").strip()
        if locations is None:
            return f"{kind}第{index}行 "
        number = locations.get((kind, key))
        return f"{kind}第{number}行 " if number else f"已有{kind}「{key}」 "

    require(set(data) == set(COLUMNS), "主数据类别不完整")
    result: Catalog = {}
    for kind, cols in COLUMNS.items():
        seen = set()
        result[kind] = []
        for i, source in enumerate(data[kind], 1):
            prefix = location(kind, source, i)
            row = {c: source.get(c, "").strip() for c in cols}
            optional = {
                "默认省份",
                "零担装箱方式",
                "加点费元",
                "可承载物料",
                "适用车温区",
                "随车占位",
                "随车单价元",
                "附加费元",
            }
            if kind == "产品":
                check(
                    row["零担装箱方式"] in ("", "整箱", "拆箱"),
                    prefix + "零担装箱方式请填整箱或拆箱",
                )
            if kind == "产品" and row["零担装箱方式"] != "拆箱" and not any(row[k] for k in INNER):
                optional.update(INNER)
            check(row[cols[0]] not in seen, prefix + cols[0] + "编码重复")
            seen.add(row[cols[0]])
            for key, value in row.items():
                if not value:
                    check(key in optional, f"{prefix}请填写{key}")
                    continue
                check(len(value) <= 300, f"{prefix}{key}不能超过 300 个字符")
                if key.endswith(("mm", "g")) or key in (
                    "托位",
                    "最大层数",
                    "每箱内包装数",
                    "时效小时",
                ):
                    check(re.fullmatch(POSITIVE, value), f"{prefix}{key}须为正整数")
                if key.endswith("元"):
                    if re.fullmatch(MONEY, value):
                        row[key] = format(Decimal(value), ".2f")
                    else:
                        check(False, prefix + key + "须为非负金额，最多两位小数")
            if kind == "产品":
                check(
                    set(row["朝向"].split(",")) <= ROTATIONS,
                    prefix + "朝向请用 XYZ、YXZ 等轴顺序，以英文逗号分隔",
                )
            if kind == "温控箱":
                check(row["随车占位"] in ("", "单层上托"), prefix + "随车占位须填单层上托或留空")
            if kind == "温控箱" and all(
                re.fullmatch(POSITIVE, row[k]) for k in cols if k.endswith("mm")
            ):
                check(
                    all(int(row["内" + k]) <= int(row[k]) for k in ("长mm", "宽mm", "高mm")),
                    prefix + "内尺寸超过外尺寸",
                )
            if kind == "托盘" and all(re.fullmatch(POSITIVE, row[k]) for k in ("底高mm", "限高mm")):
                check(int(row["底高mm"]) < int(row["限高mm"]), prefix + "限高须大于底高")
            result[kind].append(row)
            # Check scenario completeness on imported rows without blocking older partial records.
            if locations is not None and (kind, row[cols[0]]) in locations:
                if kind == "温控箱":
                    truck = [row[k] for k in ("适用车温区", "随车占位", "随车单价元")]
                    check(
                        not any(truck) or all(truck),
                        prefix + "适用车温区、随车占位和随车单价元须一起填写",
                    )
                if kind == "产品":
                    check(
                        not is_summary(row["物料编码"]),
                        prefix + "物料编码须为单个有效编码",
                    )
                if kind == "报价":
                    cities = [v.strip() for v in row["城市组合"].replace("，", ",").split(",")]
                    check(
                        all(cities) and len(set(cities)) == len(cities),
                        prefix + "城市组合含空值或重复城市",
                    )
                    if row["方式"] == "温控箱":
                        check(len(cities) == 1, prefix + "温控箱的城市组合只可填一个城市")
                    elif len(cities) > 1:
                        check(len(cities) <= 3, prefix + "城市组合最多 3 个城市")
                        check(row["加点费元"], prefix + "跨市请填写加点费元，免费填 0")
    suppliers = {r["供应商"] for r in result["供应商"]}
    warehouses = {r["物理仓"] for r in result["仓库"]}
    specs = {
        "冷链车": {r["车型"] for r in result["车辆"]},
        "温控箱": {r["箱型"] for r in result["温控箱"]},
    }
    for kind in ("报价", "时效"):
        for i, row in enumerate(result[kind], 1):
            prefix = location(kind, row, i)
            check(row["供应商"] in suppliers, prefix + "供应商不存在")
            check(row["物理仓"] in warehouses, prefix + "物理仓不存在")
            mode = row["方式"]
            check(mode in specs, prefix + "方式须为冷链车或温控箱")
            if kind == "报价" and mode in specs:
                check(row["规格"] in specs[mode], prefix + "规格未匹配车型或箱型")
    products = {r["物料编码"] for r in result["产品"]}
    for i, product in enumerate(result["产品"], 1):
        allowed = product["可承载物料"]
        check(
            allowed in ("", "同品", "禁止") or set(allowed.split(",")) <= products,
            location("产品", product, i) + "可承载物料请填同品、禁止或英文逗号分隔的已维护物料编码",
        )
    defaults: set[str] = set()
    stops: set[tuple[str, str]] = set()
    for i, row in enumerate(result["供应商"], 1):
        if province := row["默认省份"]:
            check(
                province not in defaults,
                location("供应商", row, i) + "同一省份只能有一个默认供应商",
            )
            defaults.add(province)
    for i, row in enumerate(result["收货点"], 1):
        pair = row["客户"], row["完整地址"]
        check(pair not in stops, location("收货点", row, i) + "客户与完整地址组合重复")
        stops.add(pair)
    if errors:
        raise HTTPException(422, "\n".join(errors))
    return result


def examples() -> Catalog:
    samples = {
        "产品": [
            ["DEMO-01", "示例制剂", "2~8℃", "400", "300", "250", "6400", "XYZ,YXZ", "4", "同品"]
        ],
        "仓库": [["A", "示例仓", "苏州"], ["B", "示例仓", "苏州"]],
        "收货点": [
            ["S01", "示例客户甲", "苏州市示例路1号", "江苏省", "苏州"],
            ["S02", "示例客户乙", "南京市示例路2号", "江苏省", "南京"],
        ],
        "托盘": [["P01", "1200", "1000", "150", "1800", "800000", "18000"]],
        "车辆": [["V01", "4200", "2100", "2200", "2000000", "6", "2~8℃"]],
        "温控箱": [["T01", "2~8℃", "500", "400", "350", "600", "500", "450", "5000", "20000"]],
        "供应商": [["C01", "示例承运商", "江苏省"]],
        "报价": [
            ["Q01", "C01", "示例仓", "江苏省", "苏州,南京", "冷链车", "V01", "1000.00", "80.00"]
        ],
        "时效": [["L01", "C01", "示例仓", "江苏省", "南京", "冷链车", "48"]],
    }
    return normalize(
        {k: [dict(zip(COLUMNS[k], r, strict=False)) for r in rows] for k, rows in samples.items()}
    )


def is_summary(code: str) -> bool:
    return bool(re.search(r"[、,，;+；\n]|合计|汇总", code))


def review(lines: list[Row], catalog: Catalog) -> list[Row]:
    sites = {r["Site"]: r["物理仓"] for r in catalog["仓库"]}
    products = {r["物料编码"]: r["温区"] for r in catalog["产品"]}
    stops = {(r["客户"], r["完整地址"]): r for r in catalog["收货点"]}
    orders: dict[tuple[str, str], str] = {}
    checked = []
    for line in lines:
        row = {key: line.get(key, "").strip() for key in ORDER}
        errors = [k + "缺失" for k, v in row.items() if not v]
        stop = stops.get((row["客户"], row["完整地址"]), {})
        warehouse = sites.get(row["Site"], "")
        zone = products.get(row["物料编码"], "")
        if not warehouse:
            errors.append("Site 未匹配仓库")
        if not zone or is_summary(row["物料编码"]):
            errors.append("须逐物料匹配产品")
        if not stop:
            errors.append("客户与完整地址未匹配收货点")
        if not carton_total(row):
            errors.append("请核对完整外箱整数及单位")
        dest = stop.get("收货点", "")
        if orders.setdefault((row["Site"], row["原单号"]), dest) != dest:
            errors.append("同一 Site 原单收货点不一致")
        checked.append(
            {**row, **stop, "物理仓": warehouse, "温区": zone, "问题": "；".join(errors)}
        )
    return checked
