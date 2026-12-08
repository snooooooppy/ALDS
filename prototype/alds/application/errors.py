"""应用层业务错误与中文文案（HTTP 状态映射在接口层）。"""
from __future__ import annotations

from alds.adapters import channel_w as ADP

RECALC_ERRORS = {
    "ORDER_NOT_FOUND": "未找到该订单，请重新模拟",
    "PROPOSAL_NOT_FOUND": "该供应商在本票没有方案",
    "N_BOXES_INVALID": "箱数必须是正整数",
    "UNIT_NOT_FOUND": "未找到该温区段，请重新模拟",
    "MULTI_UNIT_IN_ZONE": "该温区存在多个发运段，请按段分别调整",
    "NO_RATE_FOR_BOX": "该箱型在所选温区无报价",
    "COST_SUMMARY_MISMATCH": "金额校验不一致，请联系维护",
    "SIMULATE_FAILED": "重新计算失败",
    # ★ v7：文案一律取 v5_adapter.manual_need_text（前端不另造）
    "MANUAL_ZONE_UNKNOWN": ADP.manual_need_text("MANUAL_ZONE_UNKNOWN"),
    "MANUAL_SEGMENT_INCOMPLETE": ADP.manual_need_text("MANUAL_SEGMENT_INCOMPLETE"),
    "MANUAL_UNIT_PRICE_REQUIRED": ADP.manual_need_text("MANUAL_UNIT_PRICE_REQUIRED"),
    "MANUAL_UNIT_PRICE_INVALID": ADP.manual_need_text("MANUAL_UNIT_PRICE_INVALID"),
    "MANUAL_BOX_REQUIRED": ADP.manual_need_text("MANUAL_BOX_REQUIRED"),
    "MANUAL_DUPLICATE_ZONE": ADP.manual_need_text("MANUAL_DUPLICATE_ZONE"),
    "CITY_INVALID": ADP.manual_need_text("CITY_INVALID"),
}


class CostSummaryMismatch(ValueError):
    """页面三成本与服务端重算不一致 → 阻断导出（docs/19 §11-③ 已拍板 409）。"""

    def __init__(self, mismatch: dict):
        super().__init__(RECALC_ERRORS["COST_SUMMARY_MISMATCH"])
        self.code = "COST_SUMMARY_MISMATCH"
        self.detail = {"mismatch": mismatch}
