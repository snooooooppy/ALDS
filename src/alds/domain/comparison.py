"""整票比较、双目标方案、发运行与三成本。纯函数。"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from alds.domain.models import (
    Anomaly,
    BoxType,
    CostSummary,
    DispatchRow,
    OrderComparison,
    PackingScheme,
    PricedSegment,
    Product,
    Proposal,
    Segment,
)
from alds.domain.packing import build_candidates, enumerate_mixed_plans, generate_plans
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
    packing_schemes: tuple[PackingScheme, ...] = ()


@dataclass(frozen=True)
class ComparisonOutcome:
    comparison: OrderComparison
    anomalies: tuple[Anomaly, ...] = ()


def _composition_id(supplier_id: str, segments: Sequence[PricedSegment]) -> str:
    parts = []
    for item in sorted(segments, key=lambda value: value.segment.unit_id):
        boxes = ",".join(f"{part.box_id}x{part.n_boxes}" for part in item.parts)
        parts.append(f"{item.segment.unit_id}:{boxes}")
    raw = "|".join(parts)
    digest = hashlib.sha1(f"{supplier_id}|{raw}".encode()).hexdigest()[:10]
    return f"{supplier_id}-{digest}"


def _priced_candidates(
    segment: Segment,
    supplier_id: str,
    catalog: SupplierCatalog,
    alpha: Decimal,
    config: RuleConfig,
) -> tuple[list[PricedSegment], list[Anomaly]]:
    if len(segment.lines) == 1:
        candidates, anomalies = build_candidates(
            segment=segment,
            supplier_id=supplier_id,
            boxes=catalog.boxes_by_supplier.get(supplier_id, ()),
            allowed_box_ids=catalog.allowed_by_zone.get(segment.zone_id, frozenset()),
            products=catalog.products,
            matrix=catalog.capacity_matrix,
            alpha=alpha,
            schemes=catalog.packing_schemes,
        )
        plans = generate_plans(segment, candidates, config)
    else:
        plans, anomalies = enumerate_mixed_plans(
            segment=segment,
            supplier_id=supplier_id,
            boxes=catalog.boxes_by_supplier.get(supplier_id, ()),
            allowed_box_ids=catalog.allowed_by_zone.get(segment.zone_id, frozenset()),
            products=catalog.products,
            schemes=catalog.packing_schemes,
            alpha=alpha,
            config=config,
        )

    priced: list[PricedSegment] = []
    for plan in plans:
        outcome = price_segment(
            segment,
            plan,
            supplier_id,
            volume_map=catalog.volume_map,
            rate_index=catalog.rate_index,
        )
        if outcome.code == "OK" and outcome.segment and outcome.segment.amount_cents is not None:
            priced.append(outcome.segment)
    return priced, anomalies


def _pick_fewest(options: Sequence[PricedSegment]) -> PricedSegment:
    return min(
        options, key=lambda item: (item.n_boxes, item.amount_cents or 0, item.box_id)
    )


def _pick_cheapest(options: Sequence[PricedSegment]) -> PricedSegment:
    return min(
        options, key=lambda item: (item.amount_cents or 0, item.n_boxes, item.box_id)
    )


def _build_proposal(
    *,
    order_id: str,
    supplier_id: str,
    segments: Sequence[Segment],
    priced_by_segment: Sequence[Sequence[PricedSegment]],
    picker: Callable[[Sequence[PricedSegment]], PricedSegment],
    objective: str,
) -> Proposal:
    chosen: list[PricedSegment] = []
    reasons: list[str] = []
    complete = True
    for segment, options in zip(segments, priced_by_segment, strict=True):
        if not options:
            complete = False
            reasons.append(f"{segment.unit_id}:NO_PRICED_PLAN")
            continue
        chosen.append(picker(options))
    total = (
        sum(item.amount_cents or 0 for item in chosen)
        if complete and len(chosen) == len(segments)
        else None
    )
    return Proposal(
        order_id=order_id,
        supplier_id=supplier_id,
        segments=tuple(chosen),
        total_cents=total,
        complete=complete and total is not None,
        incomplete_reasons=tuple(reasons),
        proposal_id=_composition_id(supplier_id, chosen),
        objective=objective,
        box_count=sum(item.n_boxes for item in chosen),
    )


def compare_order(
    *,
    order_id: str,
    segments: Sequence[Segment],
    supplier_ids: Sequence[str],
    catalog: SupplierCatalog,
    alpha: Decimal,
    config: RuleConfig,
    review_required: bool = False,
    review_reasons: tuple[str, ...] = (),
    has_excluded_lines: bool = False,
) -> ComparisonOutcome:
    if not segments:
        return ComparisonOutcome(
            comparison=OrderComparison(
                order_id=order_id,
                proposals=(),
                segments=(),
                blocked=True,
                review_required=review_required,
                review_reasons=review_reasons,
                has_excluded_lines=has_excluded_lines,
                bookable=False,
            )
        )

    proposals: list[Proposal] = []
    anomalies: list[Anomaly] = []
    for supplier_id in supplier_ids:
        priced_by_segment: list[list[PricedSegment]] = []
        for segment in segments:
            priced, found = _priced_candidates(
                segment, supplier_id, catalog, alpha, config
            )
            priced_by_segment.append(priced)
            anomalies.extend(found)
        fewest = _build_proposal(
            order_id=order_id,
            supplier_id=supplier_id,
            segments=segments,
            priced_by_segment=priced_by_segment,
            picker=_pick_fewest,
            objective="fewest",
        )
        cheapest = _build_proposal(
            order_id=order_id,
            supplier_id=supplier_id,
            segments=segments,
            priced_by_segment=priced_by_segment,
            picker=_pick_cheapest,
            objective="cheapest",
        )
        if fewest.proposal_id == cheapest.proposal_id:
            proposals.append(replace(fewest, objective="both"))
        else:
            proposals.extend([fewest, cheapest])

    complete = [
        proposal
        for proposal in proposals
        if proposal.complete and proposal.total_cents is not None
    ]
    fewest_winner = (
        min(
            complete,
            key=lambda item: (
                item.box_count,
                item.total_cents or 0,
                item.supplier_id,
                item.proposal_id,
            ),
        )
        if complete
        else None
    )
    cheapest_winner = (
        min(
            complete,
            key=lambda item: (
                item.total_cents or 0,
                item.box_count,
                item.supplier_id,
                item.proposal_id,
            ),
        )
        if complete
        else None
    )
    fewest_id = fewest_winner.proposal_id if fewest_winner else None
    cheapest_id = cheapest_winner.proposal_id if cheapest_winner else None

    objectives = {value for value in (fewest_id, cheapest_id) if value}
    if len(objectives) == 1:
        selected_id = next(iter(objectives))
        pending = False
    elif len(objectives) == 2:
        selected_id = None
        pending = True
    else:
        selected_id = None
        pending = False

    marked = tuple(
        replace(
            proposal,
            is_recommended=proposal.proposal_id in objectives,
            is_selected=proposal.proposal_id == selected_id,
        )
        for proposal in proposals
    )
    selected = next(
        (proposal for proposal in marked if proposal.proposal_id == selected_id), None
    )
    benchmark_best = min((proposal.total_cents for proposal in complete), default=None)
    benchmark_worst = max((proposal.total_cents for proposal in complete), default=None)
    return ComparisonOutcome(
        comparison=OrderComparison(
            order_id=order_id,
            proposals=marked,
            segments=tuple(segments),
            recommended_supplier_id=(
                cheapest_winner.supplier_id if cheapest_winner else None
            ),
            selected_supplier_id=selected.supplier_id if selected else None,
            selected_complete=bool(selected and selected.complete),
            blocked=False,
            selected_proposal_id=selected_id,
            fewest_proposal_id=fewest_id,
            cheapest_proposal_id=cheapest_id,
            selection_pending=pending,
            review_required=review_required,
            review_reasons=review_reasons,
            has_excluded_lines=has_excluded_lines,
            bookable=not (review_required or has_excluded_lines),
            benchmark_best_cents=benchmark_best,
            benchmark_worst_cents=benchmark_worst,
        ),
        anomalies=tuple(anomalies),
    )


def selected_proposal(comparison: OrderComparison) -> Proposal | None:
    if comparison.selected_proposal_id:
        found = next(
            (
                proposal
                for proposal in comparison.proposals
                if proposal.proposal_id == comparison.selected_proposal_id
            ),
            None,
        )
        if found is not None:
            return found
    if comparison.selected_supplier_id:
        return next(
            (
                proposal
                for proposal in comparison.proposals
                if proposal.supplier_id == comparison.selected_supplier_id
                and proposal.complete
            ),
            None,
        )
    return None


def dispatch_rows(comparison: OrderComparison) -> tuple[DispatchRow, ...]:
    selected = selected_proposal(comparison)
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
    gap_total = 0
    gap_orders = 0
    best_orders = covered = no_plan = blocked = manual = pending = 0

    for order_id in order_ids:
        comparison = comparisons.get(order_id)
        if comparison is None or not comparison.bookable:
            blocked += 1
            continue

        priced = [
            proposal
            for proposal in comparison.proposals
            if proposal.complete and proposal.total_cents is not None
        ]
        benchmark_best = comparison.benchmark_best_cents
        benchmark_worst = comparison.benchmark_worst_cents
        if benchmark_best is None and priced:
            benchmark_best = min(proposal.total_cents for proposal in priced)  # type: ignore[type-var]
            benchmark_worst = max(proposal.total_cents for proposal in priced)  # type: ignore[type-var]
        if benchmark_best is not None:
            best += benchmark_best
            worst += benchmark_worst if benchmark_worst is not None else benchmark_best
            best_orders += 1

        if comparison.selection_pending:
            pending += 1
            continue

        selected = selected_proposal(comparison)
        if selected is None:
            if priced:
                pending += 1
            else:
                no_plan += 1
            continue

        manual_quote = selected.manual_quote
        current_for_order: int | None = None
        if manual_quote and manual_quote.released:
            current_for_order = manual_quote.total_cents
            manual += 1
        elif selected.complete and selected.total_cents is not None:
            current_for_order = selected.total_cents
        else:
            no_plan += 1
            continue

        covered += 1
        current += current_for_order
        if benchmark_best is not None:
            gap_total += current_for_order - benchmark_best
            gap_orders += 1

    total = len(order_ids)
    comparable = gap_orders > 0
    return CostSummary(
        best_cents=best if best_orders else None,
        current_cents=current,
        worst_cents=worst if best_orders else None,
        gap_cents=gap_total if gap_orders else None,
        covered=covered,
        total=total,
        no_plan=no_plan,
        blocked=blocked,
        comparable=comparable,
        manual_released=manual,
        benchmark_covered=best_orders,
        pending_selection=pending,
    )


__all__ = [
    "ComparisonOutcome",
    "SupplierCatalog",
    "compare_order",
    "dispatch_rows",
    "selected_proposal",
    "summarize_costs",
]
