# -*- coding: utf-8 -*-
"""工作台数据适配（v5）：原始订单 35 列、中文模板、装箱明细与预约单导出。

列定义**全部代理到 ``v5_schema`` 单一真源**，本模块不做任何 ``zip`` 隐式对齐，
也不 import 领域层常量（``TEMPLATE_COLUMNS`` / ``GEO_COLUMNS`` / ``PV_COLUMNS``）
作为工作台模板。装箱算法仍由 ``boxrec`` / ``volume_sim`` 提供。
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from alds.infra.tables import read_table, write_xlsx
from alds.domain import schema as SCH

# 订单 35 列（去 backup收货人及电话，原位插 Backup收货人 / Backup联系方式）
ORDER_COLUMNS = SCH.ORDER_COLUMNS
# H 项：全 35 列可展示、全 35 列可编辑
ORDER_EDITABLE = list(SCH.ORDER_COLUMNS)

# 兼容旧引用的展示映射（英文 → 中文），新代码一律用 SCH 的四类中文列。
CN = {}
for _kind, _m in SCH.CN2EN.items():
    for _cn, _en in _m.items():
        CN.setdefault(_en, _cn)
CN.update({
    "project_id": "项目编号", "volume_source": "体积来源",
    "override_reason": "人工覆盖原因", "data_version": "数据版本",
    "source": "数据来源", "status": "状态", "effective_volume_l": "有效容积（L）",
    "volume_threshold_factor": "容积折减系数", "load_threshold_T": "装载率阈值",
    "max_qty": "最大装箱数量",
})

# 四类中文列 / 中文→内部字段（代理，非 zip 对齐）
CN_COLUMNS = {k: list(v) for k, v in SCH.EXPECTED_CN.items()}
EN_BY_CN = {k: dict(v) for k, v in SCH.CN2EN.items()}


def internalize(kind: str, rows: list) -> list:
    """中文表头 → 内部英文字段（显式映射，中文优先 + 英文旧表头兜底）。

    ``mapping.get(k, k)`` 恒等兜底保证通道 S 的 22/20/19/4 列英文样本零变化。
    """
    if not rows:
        return []
    mapping = SCH.mapping_for(kind)
    return [{mapping.get(k, k): v for k, v in r.items()} for r in rows]


def order_key(row: dict) -> str:
    """订单身份键（代理 v5_schema 单一真源）。"""
    return SCH.order_key(row)


def split_backup(raw) -> SCH.BackupSplit:
    """Backup 拆列（转调 v5_schema 纯函数，供 parse_order 与自检复用）。"""
    return SCH.split_backup(raw)


def raw_orders_to_lines(rows: list) -> list:
    """原始 35 列订单 → 引擎内部品规行。方案编号仅作 project_id 业务键，不与 SAP 互推。"""
    out = []
    for i, r in enumerate(rows, 1):
        r = {str(k).strip(): ("" if v is None else str(v)) for k, v in r.items()}
        if not any(v.strip() for v in r.values()):
            continue
        out.append({
            "order_id": order_key(r), "line_no": str(i),
            "sap_code": r.get("药物SAP编码", "").strip(),
            "drug_name": r.get("药物名称", "").strip(),
            "qty": r.get("数量（不拆盒发货，单只产品请注意数量）", "").strip(),
            "unit": r.get("最小包装单位", "").strip(),
            "project_id": r.get("方案编号", "").strip(),
            "zone_raw": r.get("运输温区", "").strip(),
            "dest_city": r.get("医院所在城市", "").strip(),
            "origin_override": "", "business_date": r.get("到货时间", "")[:10],
            "remark": r.get("特殊要求（无特殊要求就不填）", "").strip(),
            "_raw_order": r, "_raw_line": i,
        })
    return out


def sample_orders() -> list:
    """内置可编辑示例：结构同 35 列附件，内容明确标为模拟。"""
    rows = []
    specs = [
        ("张三(ZhangSan)", "P001", "156032", "0010000709", "IBI363-12mg开盲临床样品", "CN04-IBI363019", "2-8℃", "盒", "10", "北京示例医院", "北京"),
        ("张三(ZhangSan)", "P001", "156032", "0010000709", "IBI363-60mg开盲临床样品", "CN04-IBI363020", "2-8℃", "瓶", "20", "北京示例医院", "北京"),
        ("张三(ZhangSan)", "P001", "156032", "0010000709", "对照用曲氟尿苷替匹嘧啶片（15mg）", "CN05-IBI363005", "15~25℃", "盒", "3", "北京示例医院", "北京"),
    ]
    for submit, plan, center, sapcenter, drug, sap, zone, unit, qty, hospital, city in specs:
        r = {c: "" for c in ORDER_COLUMNS}
        r.update({
            "提交人": submit, "方案编号": plan, "中心编号（如：01， 02）": center,
            "收货中心SAP编号": sapcenter, "药物名称": drug, "药物SAP编码": sap,
            "运输温区": zone, "最小包装单位": unit,
            "数量（不拆盒发货，单只产品请注意数量）": qty,
            "到货时间": "2026-12-09 10:00", "医院所在城市": city,
            "医院名称": hospital, "医院地址": "模拟地址（非真实）",
            "第一收货人（收货人名字）": "模拟收货人", "第一收货人电话": "13800000000",
            "Backup收货人": "模拟备用联系人", "Backup联系方式": "13900000000",
            "医院是否要求药物编码连号": "否（不强制要求连号）", "医院对药物效期要求": "无要求",
            "提交时间": "2026-12-07 09:00", "更新时间": "2026-12-07 09:00",
            "创建人": submit, "创建人.部门": "模拟部门", "更新人": submit,
            "唯一值": plan + center + zone,
        })
        rows.append(r)
    return rows


def validate_raw_orders(rows: list) -> list:
    """订单必填校验（35 列改造不改变必填字段集合）。"""
    errors = []
    for i, r in enumerate(rows, 1):
        for c in ("方案编号", "中心编号（如：01， 02）", "收货中心SAP编号", "药物SAP编码",
                  "运输温区", "数量（不拆盒发货，单只产品请注意数量）", "医院所在城市"):
            if not str(r.get(c, "") or "").strip():
                errors.append({"row": i, "field": c, "message": "必填字段为空"})
        try:
            if int(Decimal(str(r.get("数量（不拆盒发货，单只产品请注意数量）", "0")))) <= 0:
                raise ValueError
        except Exception:
            errors.append({"row": i, "field": "数量（不拆盒发货，单只产品请注意数量）",
                           "message": "必须为正整数"})
    return errors


def packing_info(proposal: dict) -> list:
    """把方案内每个箱型容量依次分配给品规行，生成「每箱装了哪些产品」。

    v5 结果页已删除「产品装箱信息」整块（J 项），本函数仅为导出/历史兼容保留，
    不再被 ``workbench.html`` 调用。P0 为数量装箱，不宣称三维空间摆放结果。
    """
    result = []
    seq = 0
    for line in proposal.get("lines", []):
        specs = line.get("spec_lines", [])
        for box in line.get("boxes", []):
            for spec in specs:
                qty = int(spec.get("qty", 0))
                if qty <= 0:
                    continue
                result.append({"box_seq": seq, "box_id": box["box_id"],
                               "unit_id": line["unit_id"], "sap_code": spec["sap_code"],
                               "drug_name": spec["drug_name"], "qty": qty,
                               "unit": spec["unit"], "zone_id": line["zone_id"]})
            seq += 1
    return result


def with_chinese_rows(kind: str, rows: list) -> list:
    """内部英文行 → v5 中文列行（按显式映射反查，不用 zip 顺序对齐）。"""
    mapping = SCH.CN2EN[kind]
    cols = SCH.EXPECTED_CN[kind]
    return [{c: r.get(mapping[c], "") for c in cols} for r in rows]


def write_template(path: Path, kind: str, internal_rows: list):
    """下载模板：v5 中文表头 + 1 行示例（示例取单一真源 ``SCH.TEMPLATE_EXAMPLE``）。"""
    cols = SCH.EXPECTED_CN[kind]
    ex = SCH.TEMPLATE_EXAMPLE[kind]
    sample = [ex.get(c, "") for c in cols]
    sheet = "报价模板" if kind == "quotes" else "上传模板"
    write_xlsx(path, [(sheet, [cols, sample])])
