"""规则配置与金额口径。

金额约定：内部一律用 ``Decimal`` 计算；每段计价先 ``quantize(0.01)``，
再转整数分持久化；求和只在分上做，永不回有小数后再舍入。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

ENGINE_VERSION = "alds-1.0.0"
RULE_VERSION = "rules-2026.12"
SNAPSHOT_SCHEMA_VERSION = 1

CENT = Decimal("0.01")
DEFAULT_ALPHA = Decimal("0.80")
DEFAULT_ORIGIN_CITY = "苏州"
FIXED_LOAD_THRESHOLD_T = Decimal("0.50")


@dataclass(frozen=True)
class RuleConfig:
    """一次计算使用的规则开关与版本。写进批次与每次修订。"""

    engine_version: str = ENGINE_VERSION
    rule_version: str = RULE_VERSION
    load_threshold_t: Decimal = FIXED_LOAD_THRESHOLD_T
    max_boxes_per_order: int = 5
    allow_combo: bool = True
    one_order_one_supplier: bool = True
    cross_zone_merge_forbidden: bool = True
    amount_requires_rate: bool = True


@dataclass(frozen=True)
class BatchParams:
    """批次级参数：起点、容积折减系数、参与比较的供应商。"""

    alpha: Decimal = DEFAULT_ALPHA
    origin_city: str = DEFAULT_ORIGIN_CITY
    supplier_ids: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not (Decimal("0") < self.alpha <= Decimal("1")):
            raise ValueError("容积折减系数必须在 (0, 1] 区间")
        if not self.origin_city.strip():
            raise ValueError("起点城市不能为空")

    def to_json(self) -> dict:
        return {
            "alpha": str(self.alpha),
            "origin_city": self.origin_city,
            "supplier_ids": list(self.supplier_ids),
        }

    @classmethod
    def from_json(cls, data: dict) -> BatchParams:
        return cls(
            alpha=Decimal(str(data.get("alpha", DEFAULT_ALPHA))),
            origin_city=str(data.get("origin_city", DEFAULT_ORIGIN_CITY)),
            supplier_ids=tuple(data.get("supplier_ids") or ()),
        )


def quantize_yuan(value: Decimal) -> Decimal:
    """把一段金额舍入到分。"""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def to_cents(value: Decimal) -> int:
    """已按分舍入的金额转整数分；调用方负责先 quantize_yuan。"""
    return int((value / CENT).to_integral_value(rounding=ROUND_HALF_UP))


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) * CENT).quantize(CENT)


def cents_to_str(cents: int) -> str:
    return f"{from_cents(cents):.2f}"


__all__ = [
    "CENT",
    "DEFAULT_ALPHA",
    "DEFAULT_ORIGIN_CITY",
    "ENGINE_VERSION",
    "FIXED_LOAD_THRESHOLD_T",
    "RULE_VERSION",
    "SNAPSHOT_SCHEMA_VERSION",
    "BatchParams",
    "RuleConfig",
    "cents_to_str",
    "from_cents",
    "quantize_yuan",
    "to_cents",
]
