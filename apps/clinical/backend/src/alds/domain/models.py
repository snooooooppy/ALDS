"""领域模型门面（迁移期）：集中导出规则配置与结果数据类。

后续拆分时保持这些名字稳定，调用方只依赖本模块。
"""

from __future__ import annotations

from alds.domain.adjustments import (
    CapProjection,
    ManualSpec,
    OrderPatch,
    OrderRecalc,
    ProposalAmount,
    SegmentResult,
    SegmentSpec,
)
from alds.domain.costs import CostSummary, OrderCost
from alds.domain.engine import Issue, RuleConfig
from alds.domain.packing import VolumeRuleConfig
from alds.domain.schema import BackupSplit

__all__ = [
    "BackupSplit",
    "CapProjection",
    "CostSummary",
    "Issue",
    "ManualSpec",
    "OrderCost",
    "OrderPatch",
    "OrderRecalc",
    "ProposalAmount",
    "RuleConfig",
    "SegmentResult",
    "SegmentSpec",
    "VolumeRuleConfig",
]
