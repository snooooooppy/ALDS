"""Rank complete supplier proposals without modifying billable amounts."""

from decimal import Decimal
from typing import Any


def proposal_key(proposal: dict[str, Any]) -> tuple[Decimal, str]:
    return Decimal(proposal["total_amount"]), proposal["supplier_id"]
