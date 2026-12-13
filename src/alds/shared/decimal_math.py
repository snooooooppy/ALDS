"""金额与 Decimal 精度工具：金额只在 Python 中计算。"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
HUNDRED = Decimal("100")


def quantize_money(value: Decimal) -> Decimal:
    """按两位小数、四舍五入量化。"""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money_str(value: Decimal) -> str:
    """API 传输用十进制定点字符串，如 ``123.45``。"""
    return format(quantize_money(value), ".2f")


def to_cents(value: Decimal) -> int:
    """转整数分；先量化再转整数，避免浮点误差。"""
    return int((quantize_money(value) * HUNDRED).to_integral_value())


def from_cents(cents: int) -> Decimal:
    return quantize_money(Decimal(cents) / HUNDRED)


def parse_money(value: object) -> Decimal:
    """接受 Decimal / int / float / 十进制字符串，拒绝布尔与非法文本。"""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValueError("金额不能是布尔值")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, str):
        text = value.strip()
        if not text:
            raise ValueError("金额不能为空")
        try:
            return Decimal(text)
        except InvalidOperation as exc:
            raise ValueError(f"金额格式非法: {value}") from exc
    raise ValueError("金额必须是数字或十进制字符串")
