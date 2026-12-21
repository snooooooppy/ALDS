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


def normalize(data: Catalog) -> Catalog:
    require(set(data) == set(COLUMNS), "主数据类别不完整")
    result: Catalog = {}
    for kind, cols in COLUMNS.items():
        seen = set()
        result[kind] = []
        for i, source in enumerate(data[kind], 1):
            prefix = f"{kind}第{i}行"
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
                require(
                    row["零担装箱方式"] in ("", "整箱", "拆箱"),
                    prefix + "零担装箱方式请填整箱或拆箱",
                )
            if kind == "产品" and row["零担装箱方式"] != "拆箱" and not any(row[k] for k in INNER):
                optional.update(INNER)
            require(row[cols[0]] not in seen, prefix + "编码重复")
            seen.add(row[cols[0]])
            for key, value in row.items():
                if key in optional and not value:
                    continue
                require(value and len(value) <= 300, f"{prefix}请填写{key}")
                if key.endswith(("mm", "g")) or key in (
                    "托位",
                    "最大层数",
                    "每箱内包装数",
                    "时效小时",
                ):
                    require(re.fullmatch(r"[1-9][0-9]{0,8}", value), f"{prefix}{key}须为正整数")
                if key.endswith("元"):
                    require(
                        re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", value),
                        prefix + "金额最多两位小数",
                    )
                    row[key] = format(Decimal(value), ".2f")
            if kind == "产品":
                require(
                    set(row["朝向"].split(",")) <= ROTATIONS,
                    prefix + "朝向请用 XYZ、YXZ 等轴顺序，以英文逗号分隔",
                )
            if kind == "温控箱":
                require(row["随车占位"] in ("", "单层上托"), prefix + "随车占位须填单层上托或留空")
                require(
                    all(int(row["内" + k]) <= int(row[k]) for k in ("长mm", "宽mm", "高mm")),
                    prefix + "内尺寸超过外尺寸",
                )
            if kind == "托盘":
                require(int(row["底高mm"]) < int(row["限高mm"]), prefix + "限高须大于底高")
            result[kind].append(row)
    for kind in ("报价", "时效"):
        for row in result[kind]:
            require(row["供应商"] in {r["供应商"] for r in result["供应商"]}, "供应商不存在")
            require(row["物理仓"] in {r["物理仓"] for r in result["仓库"]}, "物理仓不存在")
            mode = row["方式"]
            require(mode in ("冷链车", "温控箱"), "方式须为冷链车或温控箱")
            if kind == "报价":
                table, field = ("车辆", "车型") if mode == "冷链车" else ("温控箱", "箱型")
                require(row["规格"] in {r[field] for r in result[table]}, "规格未匹配车型或箱型")
    products = {r["物料编码"] for r in result["产品"]}
    for product in result["产品"]:
        allowed = product["可承载物料"]
        require(
            allowed in ("", "同品", "禁止") or set(allowed.split(",")) <= products,
            "可承载物料请填同品、禁止或英文逗号分隔的已维护物料编码",
        )
    defaults = [r["默认省份"] for r in result["供应商"] if r["默认省份"]]
    require(len(defaults) == len(set(defaults)), "同一省份只能有一个默认供应商")
    stops = result["收货点"]
    require(
        len({(r["客户"], r["完整地址"]) for r in stops}) == len(stops), "客户与完整地址组合重复"
    )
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
        if not zone or re.search(r"[、,，;+；\n]|合计|汇总", row["物料编码"]):
            errors.append("须逐物料匹配产品")
        if not stop:
            errors.append("客户与完整地址未匹配收货点")
        if row["单位"] not in ("箱", "外箱", "完整外箱") or not re.fullmatch(
            r"[1-9][0-9]{0,8}", row["数量"]
        ):
            errors.append("请核对完整外箱整数及单位")
        dest = stop.get("收货点", "")
        if orders.setdefault((row["Site"], row["原单号"]), dest) != dest:
            errors.append("同一 Site 原单收货点不一致")
        checked.append(
            {**row, **stop, "物理仓": warehouse, "温区": zone, "问题": "；".join(errors)}
        )
    return checked
