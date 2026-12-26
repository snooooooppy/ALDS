"""Apply supplier, segment and manual price changes to an isolated result."""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from typing import Any

from alds.application.master_data import require_eligible
from alds.application.simulation_session import SimulationSession
from alds.domain import pricing
from alds.domain.adjustments import MANUAL_SOURCE_PRICE
from alds.domain.comparison import build_dispatch
from alds.domain.errors import RecalcRejected
from alds.domain.models import ManualSpec, OrderRecalc
from alds.shared.errors import AppError


def apply_adjustment(
    session: SimulationSession,
    work: dict[str, Any],
    oid: str,
    segments: Sequence[dict[str, Any]],
    supplier_id: str | None = None,
) -> OrderRecalc | None:
    """Return the recalculation, or None when selecting or restoring a frozen offer."""
    if supplier_id:
        _switch_supplier(session, work, oid, supplier_id)
    if not segments:
        if supplier_id:
            return None
        raise AppError("NOTHING_TO_APPLY", "请提供供应商或逐段调整", 422)
    comparison = next(
        (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
    )
    if comparison is None:
        raise AppError("ORDER_NOT_FOUND", "未找到该订单", 404)
    selected = next(
        (
            proposal
            for proposal in comparison.get("proposals") or []
            if proposal.get("supplier_id") == comparison.get("selected_supplier")
        ),
        None,
    )
    if selected is None:
        raise AppError("PROPOSAL_NOT_FOUND", "请先选择供应商", 422)
    units = {unit["unit_id"]: unit for unit in work["units"] if unit["order_id"] == oid}
    for segment in segments:
        if segment.get("reset_price") and segment.get("unit_price") is not None:
            raise AppError("INVALID_PRICE", "恢复合同单价时请清空人工单价", 422)
        unit = units.get(segment["unit_id"])
        if unit and segment.get("box_id"):
            require_eligible(session.context, unit, selected["supplier_id"], segment["box_id"])
    manual = selected.get("manual_quote") or {}
    use_manual = any(segment.get("unit_price") is not None for segment in segments) or bool(
        manual.get("released")
    )
    try:
        # A price override starts with the ticket's current packing constraints.
        # An existing override already carries its own verified packing.
        inherited = {} if manual.get("released") else comparison.get("_packing_constraints", {})
        specs = _manual_specs(selected, segments, manual, inherited) if use_manual else []
        if any(spec.unit_price for spec in specs):
            # Manual rates belong only to the selected supplier. Keep competitors'
            # amounts and dispatch inputs paired with their own unchanged lines.
            if not manual.get("released"):
                work.setdefault("_before_manual", {}).setdefault(oid, {})[
                    selected["supplier_id"]
                ] = selected.copy()
            rec = pricing.reprice_manual_order(
                work,
                oid,
                specs,
                session.rate_index,
                session.context["volume_map"],
                session.cfg,
                supplier_id=comparison.get("selected_supplier"),
                order_ids=session.order_ids,
                missing_fields=manual.get("missing_fields") or [],
                order_fields=manual.get("order_fields") or {},
            )
            _carry_box_options(session, work, oid)
            return rec
        if specs:
            # Restore just this carrier's contract. Only packing changes since
            # the override add constraints to the other offers.
            original = work["_before_manual"][oid].pop(selected["supplier_id"])
            selected.clear()
            selected.update(original)
            boxes = {line["unit_id"]: line["boxes"] for line in selected["lines"]}
            payload = [
                {"unit_id": spec.unit_id, "box_id": spec.box_id, "n_boxes": spec.n_boxes}
                for spec in specs
                if boxes[spec.unit_id] != [{"box_id": spec.box_id, "n": spec.n_boxes}]
            ]
            if not payload:
                _refresh_dispatch(session, work, comparison)
                return None
        else:
            payload = [
                {
                    "unit_id": str(segment.get("unit_id") or ""),
                    "box_id": str(segment.get("box_id") or ""),
                    "n_boxes": segment.get("box_count"),
                }
                for segment in segments
            ]
        # A new tariff comparison supersedes any competing manual override.
        for index, proposal in enumerate(comparison["proposals"]):
            original = (
                work.get("_before_manual", {}).get(oid, {}).pop(proposal["supplier_id"], None)
            )
            if original is not None:
                original["is_selected"] = False
                comparison["proposals"][index] = original
        rec = pricing.reprice_order_segments(
            work,
            oid,
            payload,
            session.rate_index,
            session.context["volume_map"],
            session.cfg,
        )
        _carry_box_options(session, work, oid)
        return rec
    except RecalcRejected as exc:
        detail = getattr(exc, "detail", None)
        raise AppError(
            str(getattr(exc, "code", "RECALC_REJECTED")),
            str(exc),
            422,
            [detail] if isinstance(detail, dict) else [],
        ) from exc


def _switch_supplier(
    session: SimulationSession,
    work: dict[str, Any],
    oid: str,
    supplier_id: str,
) -> None:
    comparison = next(
        (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
    )
    if comparison is None:
        raise AppError("ORDER_NOT_FOUND", "未找到该订单", 404)
    if comparison.get("selected_supplier") != supplier_id:
        # Switching carriers replaces all manual constraints for this ticket with
        # the new carrier's own frozen offer, even when switching back later.
        initial = deepcopy(session.recommendations[oid])
        # A previously unverified carrier can gain a checked bill after manual review.
        # Keep that specific feasible bill when the initial run had none.
        for index, offer in enumerate(initial["proposals"]):
            if offer["supplier_id"] == supplier_id and not offer.get("complete"):
                recovered = next(
                    (
                        p
                        for p in comparison["proposals"]
                        if p["supplier_id"] == supplier_id
                        and p.get("complete")
                        and p.get("under_constraint", True)
                    ),
                    None,
                )
                if recovered:
                    initial["proposals"][index] = recovered
        comparison.clear()
        comparison.update(initial)
        work.setdefault("_before_manual", {}).pop(oid, None)
    proposal = next(
        (
            item
            for item in comparison.get("proposals") or []
            if item.get("supplier_id") == supplier_id
        ),
        None,
    )
    if proposal is None:
        raise AppError("SUPPLIER_NOT_FOUND", f"该票没有供应商 {supplier_id} 的方案", 404)
    comparison["selected_supplier"] = supplier_id
    comparison["selection_source"] = "manual"
    comparison["selected_complete"] = bool(proposal.get("complete"))
    for item in comparison.get("proposals") or []:
        item["is_selected"] = item.get("supplier_id") == supplier_id
    _refresh_dispatch(session, work, comparison)


def _refresh_dispatch(
    session: SimulationSession, work: dict[str, Any], comparison: dict[str, Any]
) -> None:
    work["dispatch"] = [
        row for row in work.get("dispatch") or [] if row.get("order_id") != comparison["order_id"]
    ] + build_dispatch(comparison, session.cfg)


def _manual_specs(
    selected: dict[str, Any],
    segments: Sequence[dict[str, Any]],
    manual: dict[str, Any],
    inherited: dict[str, tuple[str, int]],
) -> list[ManualSpec]:
    lines = {str(line.get("unit_id") or ""): line for line in selected.get("lines") or []}
    specs: list[ManualSpec] = []
    changes = {segment["unit_id"]: segment for segment in segments}
    if len(changes) != len(segments) or not changes.keys() <= lines.keys():
        raise AppError("UNIT_INVALID", "温区段重复或不存在", 422)
    for uid, line in lines.items():
        segment = changes.get(uid)
        if segment is None and uid in inherited:
            requested_box, requested_count = inherited[uid]
            segment = dict(unit_id=uid, box_id=requested_box, box_count=requested_count)
        if segment is None:
            boxes = line.get("boxes") or []
            if len(boxes) != 1:
                raise AppError("MANUAL_BOX_REQUIRED", "请明确指定混箱温区的箱型和箱数", 422)
            segment = dict(unit_id=uid, box_id=boxes[0]["box_id"], box_count=boxes[0]["n"])
        zone = str(line.get("zone_id") or "")
        price = segment.get("unit_price")
        boxes = line.get("boxes") or []
        box = str(segment.get("box_id") or (boxes[0].get("box_id") if boxes else ""))
        same_box = len(boxes) == 1 and boxes[0]["box_id"] == box
        if same_box and price is None and not segment.get("reset_price"):
            for old in manual.get("segments") or []:
                if old.get("zone_id") == zone and old.get("source") == MANUAL_SOURCE_PRICE:
                    price = old.get("unit_price")
                    break
        if not box:
            raise AppError("MANUAL_BOX_REQUIRED", "请选择箱型", 422)
        count = segment.get("box_count")
        if not isinstance(count, int) or count <= 0:
            raise AppError("N_BOXES_INVALID", "箱数必须是正整数", 422)
        specs.append(
            ManualSpec(
                zone_id=zone,
                group_id=str(line.get("group_id") or ""),
                box_id=box,
                n_boxes=count,
                unit_id=uid,
                unit_price=str(price) if price is not None else "",
                origin_city=str(line.get("origin_city") or ""),
                dest_city=str(line.get("dest_city") or ""),
                business_date=str(line.get("business_date") or ""),
                origin_source=str(line.get("origin_source") or ""),
            )
        )
    return specs


def _carry_box_options(
    session: SimulationSession,
    work: dict[str, Any],
    oid: str,
    supplier_id: str | None = None,
) -> None:
    work_comparison = next(
        (item for item in work.get("comparisons") or [] if item.get("order_id") == oid), None
    )
    original_comparison = next(
        (item for item in session.result.get("comparisons") or [] if item.get("order_id") == oid),
        None,
    )
    if work_comparison is None or original_comparison is None:
        return
    selected_id = supplier_id or work_comparison.get("selected_supplier")
    work_proposal = next(
        (
            item
            for item in work_comparison.get("proposals") or []
            if item.get("supplier_id") == selected_id
        ),
        None,
    )
    original_proposal = next(
        (
            item
            for item in original_comparison.get("proposals") or []
            if item.get("supplier_id") == selected_id
        ),
        None,
    )
    if work_proposal is None or original_proposal is None:
        return
    original_lines = {
        str(line.get("unit_id") or ""): line for line in original_proposal.get("lines") or []
    }
    for line in work_proposal.get("lines") or []:
        if line.get("box_options"):
            continue
        original = original_lines.get(str(line.get("unit_id") or ""))
        if original and original.get("box_options"):
            line["box_options"] = original["box_options"]
