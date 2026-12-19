"""Shipment costs, measured per ticket against verified, like-for-like contracts."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")


@dataclass(frozen=True)
class OrderCost:
    order_id: str
    current: str | None
    benchmark_mean: str | None
    benchmark_saving: str | None
    pool_alternative: str | None
    pool_difference: str | None
    pool_alternative_suppliers: list[str]
    quotes: list[dict[str, Any]]
    manual: bool


@dataclass(frozen=True)
class CostSummary:
    current: str
    benchmark_mean: str | None
    benchmark_saving: str | None
    pool_alternative: str | None
    pool_difference: str | None
    benchmark_count: int
    pool_count: int
    covered: int
    total: int
    no_plan: int
    blocked: int
    incomplete_selected: int
    manual_released: int
    orders: list[OrderCost]


def manual_ok(proposal: dict | None) -> bool:
    """A released manual price is an execution cost, never a contract rate."""
    if not proposal or not proposal.get("under_constraint", True):
        return False
    q = proposal.get("manual_quote") or {}
    return bool(
        q.get("released")
        and q.get("source") in ("人工指定", "人工填写单价")
        and proposal.get("total_amount") not in (None, "")
    )


def _ticket_cost(oid: str, comparison: dict, actual: Decimal | None, manual: bool) -> OrderCost:
    quotes = comparison.get("quotes", [])
    # All zones must have been quoted by the same carrier. Each carrier contributes
    # a single contract amount for the entire ticket, regardless of the box count.
    contracts = {q["supplier_id"]: Decimal(q["amount"]) for q in quotes if q["amount"] is not None}
    alternatives = {
        q["supplier_id"]: contracts[q["supplier_id"]]
        for q in quotes
        if q["in_pool"]
        and q["supplier_id"] != comparison.get("selected_supplier")
        and q["amount"] is not None
    }
    reference = None
    if actual is not None and len(contracts) >= 2:
        reference = (sum(contracts.values(), _ZERO) / len(contracts)).quantize(
            _CENT, rounding=ROUND_HALF_UP
        )
    other = min(alternatives.values(), default=None) if actual is not None else None
    return OrderCost(
        order_id=oid,
        current=str(actual) if actual is not None else None,
        benchmark_mean=str(reference) if reference is not None else None,
        benchmark_saving=str(reference - actual)
        if reference is not None and actual is not None
        else None,
        pool_alternative=f"{other:.2f}" if other is not None else None,
        pool_difference=str(other - actual) if other is not None and actual is not None else None,
        pool_alternative_suppliers=sorted(s for s, price in alternatives.items() if price == other),
        quotes=quotes,
        manual=manual,
    )


def summarize_costs(result: dict, order_ids: list[str] | None = None) -> CostSummary:
    """Aggregate matched differences only. Unmatched tickets still cost money."""
    by_id = {c["order_id"]: c for c in result["comparisons"]}
    ids = list(by_id) if order_ids is None else list(dict.fromkeys(order_ids))
    excluded = {
        r.get("order_id") or r.get("unit_id", "").partition("#")[0]
        for r in result.get("excluded", [])
    }
    fatal = {
        r.get("order_id") or r.get("unit_id", "").partition("#")[0]
        for r in result.get("rejects", [])
        if r.get("severity") == "FATAL"
    }
    orders = []
    blocked = no_plan = incomplete = manual_count = 0
    for oid in ids:
        comparison = by_id.get(oid, {})
        eligible = {
            p["supplier_id"]: p
            for p in comparison.get("proposals", [])
            if p.get("under_constraint", True)
            and p.get("total_amount") not in (None, "")
            and (p.get("complete") or manual_ok(p))
        }
        selected = eligible.get(comparison.get("selected_supplier"))
        manual = manual_ok(selected)
        actual = None
        if not comparison or oid in excluded or (oid in fatal and not eligible):
            blocked += 1
        elif not selected:
            no_plan += 1
            incomplete += int(bool(eligible))
        else:
            actual = Decimal(selected["total_amount"]).quantize(_CENT, rounding=ROUND_HALF_UP)
            manual_count += int(manual)
        orders.append(_ticket_cost(oid, comparison, actual, manual))

    def total(values: list[str | None]) -> str | None:
        amounts = [Decimal(v) for v in values if v is not None]
        return str(sum(amounts, _ZERO)) if amounts else None

    return CostSummary(
        current=total([o.current for o in orders]) or "0.00",
        benchmark_mean=total([o.benchmark_mean for o in orders]),
        benchmark_saving=total([o.benchmark_saving for o in orders]),
        pool_alternative=total([o.pool_alternative for o in orders]),
        pool_difference=total([o.pool_difference for o in orders]),
        benchmark_count=sum(o.benchmark_saving is not None for o in orders),
        pool_count=sum(o.pool_difference is not None for o in orders),
        covered=sum(o.current is not None for o in orders),
        total=len(orders),
        no_plan=no_plan,
        blocked=blocked,
        incomplete_selected=incomplete,
        manual_released=manual_count,
        orders=orders,
    )
