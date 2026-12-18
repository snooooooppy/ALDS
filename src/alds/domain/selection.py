"""Rank complete supplier proposals without modifying billable amounts."""

from decimal import Decimal
from typing import Any, Literal

Strategy = Literal["boxes", "cost", "balanced"]


def proposal_key(
    proposal: dict[str, Any], strategy: Strategy, *, compare_multi_box_cost: bool = False
) -> tuple[Any, ...]:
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
    if strategy == "cost" and not compare_multi_box_cost:
        # Separate temperatures always travel in separate cartons.
        split = any(line["n_boxes"] > 1 for line in proposal["lines"])
        return (split, freight, proposal["supplier_id"])
    # Historically box count is optimized within each supplier, then tariffs compete.
    return (freight, proposal["supplier_id"])
