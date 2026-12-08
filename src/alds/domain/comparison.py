"""整票比较、发运行与三成本。纯函数。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from alds.domain.models import (
    Anomaly,
    AnomalyLevel,
    BoxType,
    CostSummary,
    DispatchRow,
    OrderComparison,
    PricedSegment,
    Product,
    Proposal,
    Segment,
)
from alds.domain.packing import choose_plan
from alds.domain.pricing import RateIndex, price_segment
from alds.domain.rules import RuleConfig


@dataclass(frozen=True)
class SupplierCatalog:
    boxes_by_supplier: Mapping[str, Sequence[BoxType]]
    allowed_by_zone: Mapping[str, frozenset[str]]
    products: Mapping[str, Product]
    capacity_matrix: Mapping[tuple[str, str, str], int]
    volume_map: Mapping[tuple[str, str, str], str]
    rate_index: RateIndex


@dataclass(frozen=True)
class ComparisonOutcome:
    comparison: OrderComparison
    anomalies: tuple[Anomaly, ...] = ()


def build_proposal(
    *,
    order_id: str,
    segments: Sequence[Segment],
    supplier_id: str,
    catalog: SupplierCatalog,
    alpha: Decimal,
    config: RuleConfig,
) -> tuple[Proposal, list[Anomaly]]:
    priced: list[PricedSegment] = []
    anomalies: list[Anomaly] = []
    reasons: list[str] = []
    complete = True

    for segment in segments:
        outcome = choose_plan(
            segment=segment,
            supplier_id=supplier_id,
            boxes=catalog.boxes_by_supplier.get(supplier_id, ()),
            allowed_box_ids=catalog.allowed_by_zone.get(segment.zone_id, frozenset()),
            products=catalog.products,
            matrix=catalog.capacity_matrix,
            alpha=alpha,
            config=config,
        )
        anomalies.extend(outcome.anomalies)
        if outcome.plan is None:
            complete = False
            reasons.append(f"{segment.unit_id}:VOLUME_INFEASIBLE")
            continue
        price = price_segment(
            segment,
            outcome.plan,
            supplier_id,
            volume_map=catalog.volume_map,
            rate_index=catalog.rate_index,
        )
        if price.segment is not None:
            priced.append(price.segment)
        if price.code != "OK":
            complete = False
            reasons.append(f"{segment.unit_id}:{price.code}")
            anomalies.append(
                Anomaly(
                    level=AnomalyLevel.WARN,
                    code=price.code,
                    message=price.message,
                    order_id=order_id,
                    supplier_id=supplier_id,
                    unit_id=segment.unit_id,
                    field="供应商报价 / 箱型体积档",
                    current_value=segment.zone_label,
                    suggestion="补齐报价或体积档映射后重新模拟",
                )
            )

    total_cents = (
        sum(item.amount_cents or 0 for item in priced)
        if complete and len(priced) == len(segments)
        else None
    )
    return (
        Proposal(
            order_id=order_id,
            supplier_id=supplier_id,
            segments=tuple(priced),
            total_cents=total_cents,
            complete=complete and total_cents is not None,
            incomplete_reasons=tuple(reasons),
        ),
        anomalies,
    )


def compare_order(
    *,
    order_id: str,
    segments: Sequence[Segment],
    supplier_ids: Sequence[str],
    catalog: SupplierCatalog,
    alpha: Decimal,
    config: RuleConfig,
) -> ComparisonOutcome:
    if not segments:
        return ComparisonOutcome(
            comparison=OrderComparison(
                order_id=order_id, proposals=(), segments=(), blocked=True
            )
        )
    proposals: list[Proposal] = []
    anomalies: list[Anomaly] = []
    for supplier_id in supplier_ids:
        proposal, found = build_proposal(
            order_id=order_id,
            segments=segments,
            supplier_id=supplier_id,
            catalog=catalog,
            alpha=alpha,
            config=config,
        )
        proposals.append(proposal)
        anomalies.extend(found)

    eligible = [p for p in proposals if p.complete and p.total_cents is not None]
    recommended = (
        min(eligible, key=lambda p: (p.total_cents, p.supplier_id)) if eligible else None
    )
    selected_id = recommended.supplier_id if recommended else None
    marked = tuple(
        replace(
            proposal,
            is_recommended=proposal.supplier_id == selected_id,
            is_selected=proposal.supplier_id == selected_id,
        )
        for proposal in proposals
    )
    return ComparisonOutcome(
        comparison=OrderComparison(
            order_id=order_id,
            proposals=marked,
            segments=tuple(segments),
            recommended_supplier_id=selected_id,
            selected_supplier_id=selected_id,
            selected_complete=recommended is not None,
            blocked=not segments,
        ),
        anomalies=tuple(anomalies),
    )


def dispatch_rows(comparison: OrderComparison) -> tuple[DispatchRow, ...]:
    selected = next(
        (
            proposal
            for proposal in comparison.proposals
            if proposal.supplier_id == comparison.selected_supplier_id
        ),
        None,
    )
    if selected is None:
        return ()
    manual = selected.manual_quote
    if not selected.complete and not (manual and manual.released):
        return ()

    rows: list[DispatchRow] = []
    for item in selected.segments:
        if item.amount_cents is None:
            continue
        band_id = ",".join(sorted({part.band_id for part in item.parts if part.band_id}))
        rows.append(
            DispatchRow(
                order_id=comparison.order_id,
                supplier_id=selected.supplier_id,
                business_date=item.segment.business_date,
                zone_id=item.segment.zone_id,
                origin_city=item.segment.origin_city,
                dest_city=item.segment.dest_city,
                unit_id=item.segment.unit_id,
                box_id=item.box_id,
                n_boxes=item.n_boxes,
                band_id=band_id,
                amount_cents=item.amount_cents,
                origin_source=item.segment.origin_source,
            )
        )
    rows.sort(
        key=lambda row: (
            row.supplier_id,
            row.business_date,
            row.zone_id,
            row.origin_city,
            row.dest_city,
            row.unit_id,
            row.box_id,
        )
    )
    return tuple(rows)


def summarize_costs(
    comparisons: Mapping[str, OrderComparison], order_ids: Sequence[str]
) -> CostSummary:
    best = worst = current = 0
    best_orders = covered = no_plan = blocked = manual = 0

    for order_id in order_ids:
        comparison = comparisons.get(order_id)
        if comparison is None or comparison.blocked:
            blocked += 1
            continue

        priced = [
            proposal
            for proposal in comparison.proposals
            if proposal.complete and proposal.total_cents is not None
        ]
        if priced:
            best += min(proposal.total_cents for proposal in priced)  # type: ignore[type-var]
            worst += max(proposal.total_cents for proposal in priced)  # type: ignore[type-var]
            best_orders += 1

        selected = next(
            (
                proposal
                for proposal in comparison.proposals
                if proposal.supplier_id == comparison.selected_supplier_id
            ),
            None,
        )
        manual_quote = selected.manual_quote if selected else None
        if manual_quote and manual_quote.released:
            covered += 1
            manual += 1
            current += manual_quote.total_cents
        elif selected is not None and selected.complete and selected.total_cents is not None:
            covered += 1
            current += selected.total_cents
        elif priced:
            covered += 1
        else:
            no_plan += 1

    total = len(order_ids)
    comparable = covered > 0 and best_orders == covered
    return CostSummary(
        best_cents=best if best_orders else None,
        current_cents=current,
        worst_cents=worst if best_orders else None,
        gap_cents=(current - best) if best_orders else None,
        covered=covered,
        total=total,
        no_plan=no_plan,
        blocked=blocked,
        comparable=comparable,
        manual_released=manual,
    )


__all__ = [
    "ComparisonOutcome",
    "SupplierCatalog",
    "build_proposal",
    "compare_order",
    "dispatch_rows",
    "summarize_costs",
]
