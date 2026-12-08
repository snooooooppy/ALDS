"""批次结果的 JSON 快照：可入库、可还原。"""

from __future__ import annotations

from decimal import Decimal

from alds.domain.models import (
    Anomaly,
    AnomalyLevel,
    BatchResult,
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


def result_to_dict(result: BatchResult) -> dict:
    return {
        "comparisons": [_comparison_to_dict(item) for item in result.comparisons],
        "anomalies": [_anomaly_to_dict(item) for item in result.anomalies],
        "cost_summary": {
            "best_cents": result.cost_summary.best_cents,
            "current_cents": result.cost_summary.current_cents,
            "worst_cents": result.cost_summary.worst_cents,
            "gap_cents": result.cost_summary.gap_cents,
            "covered": result.cost_summary.covered,
            "total": result.cost_summary.total,
            "no_plan": result.cost_summary.no_plan,
            "blocked": result.cost_summary.blocked,
            "comparable": result.cost_summary.comparable,
            "manual_released": result.cost_summary.manual_released,
        },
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
        ),
        supplier_ids=tuple(data.get("supplier_ids", [])),
        order_ids=tuple(data.get("order_ids", [])),
        engine_version=data.get("engine_version", ""),
        rule_version=data.get("rule_version", ""),
        extras=dict(data.get("extras", {})),
    )


__all__ = ["result_from_dict", "result_to_dict"]
