"""Rank feasible plans without modifying billable amounts."""

from decimal import Decimal
from typing import Any, Literal

Strategy = Literal["boxes", "cost", "balanced"]


def plan_key(
    plan: dict[str, Any], prices: dict[str, Decimal], strategy: Strategy
) -> tuple[Any, ...]:
    original = plan["sort_key"]
    if strategy == "boxes" or not prices:
        return original
    freight = sum((prices[box] * count for box, count in plan["boxes"]), Decimal(0))
    if strategy == "cost":
        return (freight, original)
    # For this segment volume is fixed, so minimizing freight * boxes / utilization
    # is equivalent to minimizing freight * boxes * usable volume.
    return (freight * plan["n_boxes"] * plan["volume_usable_l"], freight, original)


def proposal_key(proposal: dict[str, Any], strategy: Strategy) -> tuple[Any, ...]:
    freight = Decimal(proposal["total_amount"])
    if strategy == "balanced":
        score = sum(
            Decimal(line["amount"])
            * line["n_boxes"]
            * Decimal(line["volume_usable_l"])
            / Decimal(line["total_volume_l"])
            for line in proposal["lines"]
        )
        return (score, freight, proposal["supplier_id"])
    # Historically box count is optimized within each supplier, then tariffs compete.
    return (freight, proposal["supplier_id"])
