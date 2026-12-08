"""工作台数据集元数据（对外列定义一律取 schema 单一真源）。"""
from __future__ import annotations

from alds.adapters import order_data as D
from alds.domain import schema as SCH

DATASETS = {
    "quotes": {"label": "供应商报价", "multi": True, "expected": SCH.EXPECTED_CN["quotes"],
               "template": "供应商报价模板.xlsx", "sample": "data/quotes_v2/", "sheet": "报价模板",
               "desc": "12 列中文报价模板；可一次选择多家供应商文件，整类替换。"
                       "费率五键齐全，历史高级字段已停用。"},
    "geo": {"label": "箱型规格", "multi": False, "expected": SCH.EXPECTED_CN["geo"],
            "template": "箱型规格模板.xlsx", "sample": "data/箱型几何规格.csv", "sheet": "箱型规格",
            "desc": "8 列中文：供应商箱型、标称容积与箱内尺寸。"
                    "容积折减系数已在参数设置页统一设置，本卡片不再提供系数入口。"
                    "有效容积由系统按 α 计算，预览只读显示。"},
    "pv": {"label": "产品体积主数据", "multi": False, "expected": SCH.EXPECTED_CN["pv"],
           "template": "产品体积主数据模板.xlsx", "sample": "data/产品体积主数据.csv",
           "sheet": "产品体积主数据",
           "desc": "10 列中文：按药物SAP编码维护单件体积与尺寸体积。"},
    "cap": {"label": "产品&箱型适配矩阵", "multi": False, "expected": SCH.EXPECTED_CN["cap"],
            "template": "产品箱型适配矩阵模板.xlsx", "sample": "data/分配模拟容量矩阵.csv",
            "sheet": "适配矩阵",
            "desc": "5 列中文参考数据（供应商×箱型×产品）。无数据不阻断模拟："
                    "未命中按「有效容积÷单件体积」几何推导并标注容量来源。"},
}
ORDER_META = {"label": "待分析订单信息", "expected": D.ORDER_COLUMNS,
              "template": "待分析订单信息模板.xlsx", "sheet": "订单上传模板",
              "desc": "每次分析前上传；35 列全展示、全列可在网页编辑。"
                      "Backup 已拆为「Backup收货人 / Backup联系方式」两个独立列。"}
COLUMN_NOTES = {
    "quotes": {"供应商编码": "必填；新增供应商只需新增文件", "单价（元/箱）": "数字，禁止文本占位",
               "报价温区组编码": "与箱型规格/报价网格一致", "体积档编码": "按箱型标称容积落档"},
    "geo": {"箱型编码": "与适配矩阵一致",
            "标称容积（L）": "落档查价只用标称容积，不用有效容积或 α",
            "尺寸单位": "mm / cm；容积折减系数已在参数设置页统一设置，本表无系数列"},
    "pv": {"药物SAP编码": "主键，订单按此反查体积", "单件体积（L）": "几何推导 fallback 的分母"},
    "cap": {"最大装箱数量": "参考值；未命中时由系统按 α 几何推导，不阻断模拟"},
}

__all__ = ["DATASETS", "ORDER_META", "COLUMN_NOTES"]
