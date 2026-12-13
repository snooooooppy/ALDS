"""批次结果的 JSON 快照：可入库、可还原。"""

from __future__ import annotations

from decimal import Decimal

from alds.domain.models import (
    Anomaly,
    AnomalyLevel,
    BatchResult,
    BoxAllocation,
    BoxPart,
    CostSummary,
    ManualQuote,
    OrderComparison,
    OrderLine,
    PricedSegment,
    Proposal,
    Segment,
)


def _s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _d(value: str | None) -> Decimal | None:
    return None if value in (None, "") else Decimal(str(value))


def _line_to_dict(line: OrderLine) -> dict:
    return {
        "order_id": line.order_id,
        "line_no": line.line_no,
        "sap_code": line.sap_code,
        "drug_name": line.drug_name,
        "qty": line.qty,
        "zone_raw": line.zone_raw,
        "dest_city": line.dest_city,
        "project_id": line.project_id,
        "unit": line.unit,
        "business_date": line.business_date,
        "remark": line.remark,
    }


def _segment_to_dict(segment: Segment) -> dict:
    return {
        "unit_id": segment.unit_id,
        "order_id": segment.order_id,
        "zone_id": segment.zone_id,
        "zone_label": segment.zone_label,
        "lines": [_line_to_dict(line) for line in segment.lines],
        "qty_total": segment.qty_total,
        "total_volume_l": _s(segment.total_volume_l),
        "max_unit_volume_l": _s(segment.max_unit_volume_l),
        "project_id": segment.project_id,
        "price_zone_group_id": segment.price_zone_group_id,
        "origin_city": segment.origin_city,
        "dest_city": segment.dest_city,
        "business_date": segment.business_date,
        "origin_source": segment.origin_source,
    }


def _part_to_dict(part: BoxPart) -> dict:
    return {
        "box_id": part.box_id,
        "n_boxes": part.n_boxes,
        "unit_price": _s(part.unit_price),
        "amount_cents": part.amount_cents,
        "band_id": part.band_id,
    }


def _priced_to_dict(item: PricedSegment) -> dict:
    return {
        "segment": _segment_to_dict(item.segment),
        "parts": [_part_to_dict(part) for part in item.parts],
        "amount_cents": item.amount_cents,
        "status": item.status,
        "allocations": [
            {"box_id": allocation.box_id, "contents": [list(pair) for pair in allocation.contents]}
            for allocation in item.allocations
        ],
    }


def _manual_to_dict(manual: ManualQuote) -> dict:
    return {
        "released": manual.released,
        "source": manual.source,
        "total_cents": manual.total_cents,
        "unit_price": _s(manual.unit_price),
        "segments": list(manual.segments),
        "order_fields": dict(manual.order_fields),
        "missing_fields": list(manual.missing_fields),
    }


def _proposal_to_dict(proposal: Proposal) -> dict:
    return {
        "order_id": proposal.order_id,
        "supplier_id": proposal.supplier_id,
        "segments": [_priced_to_dict(item) for item in proposal.segments],
        "total_cents": proposal.total_cents,
        "complete": proposal.complete,
        "incomplete_reasons": list(proposal.incomplete_reasons),
        "is_recommended": proposal.is_recommended,
        "is_selected": proposal.is_selected,
        "manual_quote": _manual_to_dict(proposal.manual_quote) if proposal.manual_quote else None,
        "proposal_id": proposal.proposal_id,
        "objective": proposal.objective,
        "box_count": proposal.box_count,
    }


def _comparison_to_dict(comparison: OrderComparison) -> dict:
    return {
        "order_id": comparison.order_id,
        "proposals": [_proposal_to_dict(proposal) for proposal in comparison.proposals],
        "segments": [_segment_to_dict(segment) for segment in comparison.segments],
        "recommended_supplier_id": comparison.recommended_supplier_id,
        "selected_supplier_id": comparison.selected_supplier_id,
        "selected_complete": comparison.selected_complete,
        "blocked": comparison.blocked,
        "selected_proposal_id": comparison.selected_proposal_id,
        "fewest_proposal_id": comparison.fewest_proposal_id,
        "cheapest_proposal_id": comparison.cheapest_proposal_id,
        "selection_pending": comparison.selection_pending,
        "review_required": comparison.review_required,
        "review_reasons": list(comparison.review_reasons),
        "has_excluded_lines": comparison.has_excluded_lines,
        "bookable": comparison.bookable,
        "benchmark_best_cents": comparison.benchmark_best_cents,
        "benchmark_worst_cents": comparison.benchmark_worst_cents,
    }


def _anomaly_to_dict(anomaly: Anomaly) -> dict:
    return {
        "level": anomaly.level.value,
        "code": anomaly.code,
        "message": anomaly.message,
        "order_id": anomaly.order_id,
        "supplier_id": anomaly.supplier_id,
        "unit_id": anomaly.unit_id,
        "field": anomaly.field,
        "current_value": anomaly.current_value,
        "suggestion": anomaly.suggestion,
    }


def comparison_payload(comparison: OrderComparison) -> dict:
    return _comparison_to_dict(comparison)


def cost_summary_payload(summary: CostSummary) -> dict:
    return {
        "best_cents": summary.best_cents,
        "current_cents": summary.current_cents,
        "worst_cents": summary.worst_cents,
        "gap_cents": summary.gap_cents,
        "covered": summary.covered,
        "total": summary.total,
        "no_plan": summary.no_plan,
        "blocked": summary.blocked,
        "comparable": summary.comparable,
        "manual_released": summary.manual_released,
        "benchmark_covered": summary.benchmark_covered,
        "pending_selection": summary.pending_selection,
    }


def result_to_dict(result: BatchResult) -> dict:
    return {
        "comparisons": [_comparison_to_dict(item) for item in result.comparisons],
        "anomalies": [_anomaly_to_dict(item) for item in result.anomalies],
        "cost_summary": cost_summary_payload(result.cost_summary),
        "supplier_ids": list(result.supplier_ids),
        "order_ids": list(result.order_ids),
        "engine_version": result.engine_version,
        "rule_version": result.rule_version,
        "extras": dict(result.extras),
    }


def _line_from_dict(data: dict) -> OrderLine:
    return OrderLine(**data)


def _segment_from_dict(data: dict) -> Segment:
    return Segment(
        unit_id=data["unit_id"],
        order_id=data["order_id"],
        zone_id=data["zone_id"],
        zone_label=data["zone_label"],
        lines=tuple(_line_from_dict(line) for line in data["lines"]),
        qty_total=int(data["qty_total"]),
        total_volume_l=Decimal(str(data["total_volume_l"])),
        max_unit_volume_l=Decimal(str(data["max_unit_volume_l"])),
        project_id=data["project_id"],
        price_zone_group_id=data.get("price_zone_group_id", ""),
        origin_city=data.get("origin_city", ""),
        dest_city=data.get("dest_city", ""),
        business_date=data.get("business_date", ""),
        origin_source=data.get("origin_source", "default"),
    )


def _part_from_dict(data: dict) -> BoxPart:
    return BoxPart(
        box_id=data["box_id"],
        n_boxes=int(data["n_boxes"]),
        unit_price=_d(data.get("unit_price")),
        amount_cents=data.get("amount_cents"),
        band_id=data.get("band_id", ""),
    )


def _priced_from_dict(data: dict) -> PricedSegment:
    return PricedSegment(
        segment=_segment_from_dict(data["segment"]),
        parts=tuple(_part_from_dict(part) for part in data.get("parts", [])),
        amount_cents=data.get("amount_cents"),
        status=data.get("status", "OK"),
        allocations=tuple(
            BoxAllocation(
                box_id=allocation["box_id"],
                contents=tuple(
                    (sap, int(qty)) for sap, qty in allocation.get("contents", [])
                ),
            )
            for allocation in data.get("allocations", [])
        ),
    )


def _manual_from_dict(data: dict) -> ManualQuote:
    return ManualQuote(
        released=bool(data["released"]),
        source=data.get("source", ""),
        total_cents=int(data["total_cents"]),
        unit_price=_d(data.get("unit_price")),
        segments=tuple(data.get("segments", [])),
        order_fields=dict(data.get("order_fields", {})),
        missing_fields=tuple(data.get("missing_fields", [])),
    )


def _proposal_from_dict(data: dict) -> Proposal:
    manual = data.get("manual_quote")
    return Proposal(
        order_id=data["order_id"],
        supplier_id=data["supplier_id"],
        segments=tuple(_priced_from_dict(item) for item in data.get("segments", [])),
        total_cents=data.get("total_cents"),
        complete=bool(data.get("complete", False)),
        incomplete_reasons=tuple(data.get("incomplete_reasons", [])),
        is_recommended=bool(data.get("is_recommended", False)),
        is_selected=bool(data.get("is_selected", False)),
        manual_quote=_manual_from_dict(manual) if manual else None,
        proposal_id=data.get("proposal_id", ""),
        objective=data.get("objective", ""),
        box_count=int(data.get("box_count", 0)),
    )


def _comparison_from_dict(data: dict) -> OrderComparison:
    return OrderComparison(
        order_id=data["order_id"],
        proposals=tuple(_proposal_from_dict(item) for item in data.get("proposals", [])),
        segments=tuple(_segment_from_dict(item) for item in data.get("segments", [])),
        recommended_supplier_id=data.get("recommended_supplier_id"),
        selected_supplier_id=data.get("selected_supplier_id"),
        selected_complete=bool(data.get("selected_complete", False)),
        blocked=bool(data.get("blocked", False)),
        selected_proposal_id=data.get("selected_proposal_id"),
        fewest_proposal_id=data.get("fewest_proposal_id"),
        cheapest_proposal_id=data.get("cheapest_proposal_id"),
        selection_pending=bool(data.get("selection_pending", False)),
        review_required=bool(data.get("review_required", False)),
        review_reasons=tuple(data.get("review_reasons", [])),
        has_excluded_lines=bool(data.get("has_excluded_lines", False)),
        bookable=bool(data.get("bookable", True)),
        benchmark_best_cents=data.get("benchmark_best_cents"),
        benchmark_worst_cents=data.get("benchmark_worst_cents"),
    )


def _anomaly_from_dict(data: dict) -> Anomaly:
    return Anomaly(
        level=AnomalyLevel(data.get("level", "warn")),
        code=data.get("code", ""),
        message=data.get("message", ""),
        order_id=data.get("order_id", ""),
        supplier_id=data.get("supplier_id", ""),
        unit_id=data.get("unit_id", ""),
        field=data.get("field", ""),
        current_value=data.get("current_value", ""),
        suggestion=data.get("suggestion", ""),
    )


def result_from_dict(data: dict) -> BatchResult:
    summary = data["cost_summary"]
    return BatchResult(
        comparisons=tuple(_comparison_from_dict(item) for item in data.get("comparisons", [])),
        anomalies=tuple(_anomaly_from_dict(item) for item in data.get("anomalies", [])),
        cost_summary=CostSummary(
            best_cents=summary.get("best_cents"),
            current_cents=summary.get("current_cents"),
            worst_cents=summary.get("worst_cents"),
            gap_cents=summary.get("gap_cents"),
            covered=int(summary.get("covered", 0)),
            total=int(summary.get("total", 0)),
            no_plan=int(summary.get("no_plan", 0)),
            blocked=int(summary.get("blocked", 0)),
            comparable=bool(summary.get("comparable", False)),
            manual_released=int(summary.get("manual_released", 0)),
            benchmark_covered=int(summary.get("benchmark_covered", 0)),
            pending_selection=int(summary.get("pending_selection", 0)),
        ),
        supplier_ids=tuple(data.get("supplier_ids", [])),
        order_ids=tuple(data.get("order_ids", [])),
        engine_version=data.get("engine_version", ""),
        rule_version=data.get("rule_version", ""),
        extras=dict(data.get("extras", {})),
    )


__all__ = [
    "comparison_payload",
    "cost_summary_payload",
    "result_from_dict",
    "result_to_dict",
]
