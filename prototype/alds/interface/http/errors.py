"""HTTP 传输层错误映射：业务错误码 → HTTP 状态 + JSON 响应体。"""
from __future__ import annotations

# v6 错误码单一真源：code → HTTP 状态
RECALC_HTTP = {
    "ORDER_NOT_FOUND": 400, "PROPOSAL_NOT_FOUND": 400, "N_BOXES_INVALID": 400,
    "UNIT_NOT_FOUND": 400, "MULTI_UNIT_IN_ZONE": 400,
    "NO_RATE_FOR_BOX": 422, "COST_SUMMARY_MISMATCH": 409, "SIMULATE_FAILED": 500,
    # ★ v7 新增（人工指定 / 人工填写单价 / 城市）
    "MANUAL_ZONE_UNKNOWN": 422, "MANUAL_SEGMENT_INCOMPLETE": 400,
    "MANUAL_UNIT_PRICE_REQUIRED": 400, "MANUAL_UNIT_PRICE_INVALID": 400,
    "MANUAL_BOX_REQUIRED": 400, "MANUAL_DUPLICATE_ZONE": 400,
    "CITY_INVALID": 422,
}


def fail_payload(exc: Exception, code: int = 400) -> tuple[dict, int]:
    """构造失败响应：顶层 ``code`` 为 v6 新增（向后兼容 v5 的 ok/error）。"""
    payload = {"ok": False, "error": str(exc)}
    rcode = getattr(exc, "code", None)
    if rcode:
        payload["code"] = rcode
        payload["data"] = dict(getattr(exc, "detail", None) or {})
        status = RECALC_HTTP.get(rcode)
        if status:
            code = status
    else:
        payload["code"] = ("NOT_FOUND" if code == 404
                           else ("INTERNAL" if code >= 500 else "BAD_REQUEST"))
    return payload, code


__all__ = ["RECALC_HTTP", "fail_payload"]
