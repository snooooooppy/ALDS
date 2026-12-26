"""Build order, cost and adjustment responses from the working snapshot."""

from __future__ import annotations

import json
import zlib
from dataclasses import asdict
from decimal import Decimal
from typing import Any

from alds.application.simulation_session import SimulationSession
from alds.domain import costs as CC
from alds.domain import schema as SCH
from alds.domain import temperature
from alds.domain.adjustments import MANUAL_SOURCE_PRICE
from alds.domain.master import zone_input

SELECTABLE_SOURCE = "recommended_auto"


def _money(value: object) -> str | None:
    return None if value in (None, "") else str(value)


def view(session: SimulationSession) -> dict[str, Any]:
    return {
        "simulation_id": session.simulation_id,
        "created_at": session.created_at,
        "plan_number": session.plan_number,
        "batch_number": session.batch_number,
        "filename": session.filename,
        "shipment_ids": session.shipment_ids,
        "files": session.files,
        "default_positions": default_positions(session),
        "positions": session.positions,
        "selection_version": session.selection_version,
        "parameters": session.parameters.payload(),
        "pending_orders": session.result.get("pending_orders", {}),
        "orders": [
            _order_payload(comparison, session)
            for comparison in session.result.get("comparisons") or []
        ],
        "cost_summary": cost(session.result, session.shipment_ids or session.order_ids),
        "expired": session.expired,
        "committed": session.committed,
        "committed_at": session.committed_at,
    }


def adjustment_view(
    session: SimulationSession,
    work: dict[str, Any],
    oid: str,
    rec: Any,
    revision: int,
) -> dict[str, Any]:
    comparison = next(item for item in work.get("comparisons") or [] if item.get("order_id") == oid)
    return {
        "order": _order_payload(comparison, session),
        "revision": revision,
        "changed": bool(getattr(rec, "manually_adjusted", True)),
        "cost_summary": cost(work, session.order_ids),
    }


def _order_rows_payload(session: SimulationSession, oid: str) -> list[dict[str, Any]]:
    registry = session.context.get("zone_registry")
    raw_rows = session.rows_by_order[oid]
    entries: list[dict[str, Any]] = []
    zone_ids: list[str] = []
    for index, raw in enumerate(raw_rows):
        tokens = temperature.split_zone_raw(str(raw.get("zone_raw") or ""))
        zone_id = ""
        if tokens:
            hit = temperature.norm_zone_token(zone_input(tokens[0]), registry)
            zone_id = str(hit[0]) if hit else ""
        zone_ids.append(zone_id)
        entries.append(
            {
                "index": index,
                "zone_id": zone_id,
                "zone_label": SCH.ZONE_CN.get(zone_id, str(raw.get("zone_raw") or "")),
                "sap_code": str(raw.get("drug_sap") or ""),
                "drug_name": str(raw.get("drug_name") or ""),
                "qty": str(raw.get("qty") or ""),
            }
        )
    distinct = {zone for zone in zone_ids if zone}
    multi_zone = len(distinct) > 1
    for entry in entries:
        entry["unit_id"] = f"{oid}#{entry['zone_id']}" if multi_zone and entry["zone_id"] else oid
    entries.sort(key=lambda item: (item["unit_id"], item["index"]))
    spans: dict[str, int] = {}
    starts: dict[str, int] = {}
    for position, entry in enumerate(entries, start=1):
        unit = entry["unit_id"]
        spans[unit] = spans.get(unit, 0) + 1
        starts.setdefault(unit, position)
    return [
        {
            "row_start": starts[entry["unit_id"]],
            "row_span": spans[entry["unit_id"]],
            "unit_id": entry["unit_id"],
            "sap_code": entry["sap_code"],
            "temporary_dimensions": session.context.get("temporary_by_sap", {}).get(
                entry["sap_code"].strip()
            ),
            "drug_name": entry["drug_name"],
            "zone_label": entry["zone_label"],
            "qty": entry["qty"],
        }
        for entry in entries
    ]


def appointment_orders(session: SimulationSession) -> list[dict[str, Any]]:
    return [
        dict(
            _order_payload(comparison, session),
            originals=session.rows_by_order[comparison["order_id"]],
            origin=session.parameters.default_origin_city,
        )
        for comparison in session.result["comparisons"]
        if comparison.get("selected_supplier")
    ]


def _annotate_changes(
    session: SimulationSession, oid: str, selected_id: str | None, proposals: list[dict[str, Any]]
) -> dict[str, str]:
    """Compare selected inputs only. Recalculated totals and rival offers are derived."""
    initial = session.recommendations[oid]
    first_supplier = initial.get("selected_supplier") or ""
    changes: dict[str, str] = {}
    if (selected_id or "") != first_supplier:
        changes["supplier_id"] = session.names.get(first_supplier, first_supplier or "未选择")
    # A carrier switch brings its own recommended packing and tariffs. They aren't
    # edits until this carrier's selected values diverge from its own first offer.
    initial_lines = {
        line["unit_id"]: line
        for p in initial["proposals"]
        if p["supplier_id"] == selected_id
        for line in p.get("lines", [])
    }
    for proposal in proposals:
        if proposal["supplier_id"] != selected_id:
            continue
        for segment in proposal["segments"]:
            line = initial_lines.get(segment["unit_id"])
            if line is None:
                continue
            fields = segment["manual_changes"]
            boxes = line.get("boxes") or []
            box_id = ",".join(b["box_id"] for b in boxes)
            if box_id != (segment["box_id"] or ""):
                fields["box_id"] = box_id or "未指定"
            if segment["box_count"] != int(line.get("n_boxes") or 0):
                fields["box_count"] = str(line.get("n_boxes") or 0)
            if segment["zone_id"] != (line.get("zone_id") or None):
                fields["zone_id"] = line.get("zone_id") or "未指定"
            if segment["manual_price"]:
                # Compare with the frozen contract for the box now in use.
                # The originally recommended box may carry a different rate.
                key = (
                    selected_id,
                    line["group_id"],
                    segment["box_id"],
                    line["origin_city"],
                    line["dest_city"],
                )
                rate = session.rate_index.get(key)
                if rate is None:
                    fields["unit_price"] = "未报价"
                elif (price := Decimal(str(rate["price"]))) != Decimal(segment["unit_price"]):
                    fields["unit_price"] = format(price, ".3f").removesuffix("0")
    return changes


def _order_payload(comparison: dict[str, Any], session: SimulationSession) -> dict[str, Any]:
    selected_id = comparison.get("selected_supplier")
    proposals = [
        _proposal_payload(proposal, session) for proposal in comparison.get("proposals") or []
    ]
    selected = next(
        (
            proposal
            for proposal in comparison.get("proposals") or []
            if proposal.get("supplier_id") == selected_id
        ),
        None,
    )
    oid = str(comparison.get("order_id") or "")
    raw_rows = session.rows_by_order[oid]
    first = raw_rows[0] if raw_rows else {}
    automatic = comparison.get("selection_source") in ("recommended_auto", "single_scope")
    confirmed = comparison.get("minimum_cost_confirmed") if automatic else None
    reasons = []
    if confirmed is False:
        for item in comparison.get("cost_review", []):
            supplier = item["supplier"]
            label = session.names.get(supplier) or supplier
            boxes = "、".join(item["boxes"]) or "其他装箱组合"
            reasons.append(f"{label} 的 {boxes} 仍可能降低运费")

    return {
        "order_id": oid,
        "manual_changes": _annotate_changes(session, oid, selected_id, proposals),
        "source_order": session.source_order[oid],
        "revision": session.revisions.get(oid, 0),
        "draft_id": session.pending.get(oid),
        "plan_no": str(first.get("plan_id") or ""),
        **{
            key: str(first.get(key) or "")
            for key in ("hospital_name", "hospital_city", "center_id")
        },
        "applicant": str(first.get("submitter") or ""),
        "rows": _order_rows_payload(session, oid),
        "status": _status(comparison, selected),
        "selected_supplier_id": selected_id,
        "minimum_cost_confirmed": confirmed,
        "cost_review_reason": "；".join(reasons) or None,
        "selection_source": comparison.get("selection_source") or SELECTABLE_SOURCE,
        "proposals": proposals,
        "current_amount": _money((selected or {}).get("total_amount")),
    }


def _can_ship(item: dict[str, Any]) -> bool:
    offer = next(
        (p for p in item["proposals"] if p["supplier_id"] == item.get("selected_supplier")),
        None,
    )
    if not offer or not offer.get("under_constraint", True) or offer.get("total_amount") is None:
        return False
    return bool(offer.get("complete") or CC.manual_ok(offer))


def default_positions(session: SimulationSession) -> list[int]:
    # Never auto-include a later manual release. Recommendations are the immutable first run.
    return [
        i
        for i, oid in enumerate(session.order_ids, 1)
        if oid in session.recommendations and _can_ship(session.recommendations[oid])
    ]


def selected_ids(session: SimulationSession, positions: list[int] | None = None) -> set[str]:
    if positions is None:
        positions = (
            session.positions if session.positions is not None else default_positions(session)
        )
    chosen = set(positions)
    return {
        item["order_id"]
        for item in session.result["comparisons"]
        if session.source_order[item["order_id"]] in chosen and _can_ship(item)
    }


def _status(comparison: dict[str, Any], selected: dict[str, Any] | None) -> dict[str, Any]:
    manual = (selected or {}).get("manual_quote") or {}
    if manual.get("released"):
        return {
            "text": "人工指定·已计入",
            "kind": "blue",
            "complete": False,
            "manual_released": True,
        }
    if selected and selected.get("complete"):
        return {"text": "完整", "kind": "ok", "complete": True, "manual_released": False}
    if not any(proposal.get("complete") for proposal in comparison.get("proposals") or []):
        return {
            "text": "无可用方案",
            "kind": "warn",
            "complete": False,
            "manual_released": False,
        }
    return {
        "text": "异常·未计入成本",
        "kind": "warn",
        "complete": False,
        "manual_released": False,
    }


def _proposal_payload(proposal: dict[str, Any], session: SimulationSession) -> dict[str, Any]:
    reasons: list[str] = []
    display = str(proposal.get("incomplete_reasons_cn") or "")
    if display:
        reasons = [part for part in display.split("；") if part]
    elif proposal.get("incomplete_reasons"):
        reasons = [
            str(item).rsplit(":", 1)[-1] for item in proposal.get("incomplete_reasons") or []
        ]
    if not proposal.get("under_constraint", True) and proposal.get("constraint_reason_cn"):
        reasons.append(proposal["constraint_reason_cn"])
    manual = proposal.get("manual_quote") or {}
    editable = bool(proposal.get("complete")) or bool(manual.get("released"))
    return {
        "supplier_id": str(proposal.get("supplier_id") or ""),
        "packing_status": proposal.get("packing_status"),
        "supplier_name": session.names.get(str(proposal.get("supplier_id") or ""), ""),
        "complete": bool(proposal.get("complete")),
        "under_constraint": bool(proposal.get("under_constraint", True)),
        "total_amount": _money(proposal.get("total_amount")),
        "reasons": reasons,
        "segments": [
            _segment_payload(line, editable, session, proposal["supplier_id"])
            for line in proposal.get("lines") or []
        ],
    }


def _peak_box(line: dict[str, Any], session: SimulationSession, supplier: str) -> float | None:
    """Read the verified load for the current bill, including pre-upgrade layouts."""
    boxes = line.get("boxes") or []
    if not boxes or line.get("packing_failure"):
        return None
    saved = session.context.get("verified_layouts", {}).get((line["unit_id"], supplier))
    counts = tuple(sorted((box["box_id"], int(box["n"])) for box in boxes))
    if saved and saved["counts"] == counts:
        if saved.get("peak_box_utilization") is not None:
            return float(saved["peak_box_utilization"])
        bins = json.loads(zlib.decompress(saved["layout"]))
    elif line.get("_verified_bins"):
        bins = json.loads(line["_verified_bins"])
    else:
        return None
    return max((float(b["metrics"]["effective_utilization"]) for b in bins), default=None)


def _segment_payload(
    line: dict[str, Any], editable: bool, session: SimulationSession, supplier_id: str
) -> dict[str, Any]:
    boxes = line.get("boxes") or []
    box_id = ",".join(str(box.get("box_id") or "") for box in boxes) or None
    zone_id = line.get("zone_id") or None
    zone_key = str(zone_id) if zone_id else ""
    options = line.get("box_options") or [
        {"box_id": str(box.get("box_id") or ""), "label": str(box.get("box_id") or "")}
        for box in boxes
        if box.get("box_id")
    ]
    parts = line.get("parts") or []
    prices = {part["box_id"]: part.get("unit_price") for part in parts if part.get("box_id")}
    unit_price = line.get("unit_price")
    if unit_price in (None, "") and len(parts) == 1:
        unit_price = parts[0].get("unit_price")
    # Repricing can change both the type and count. Never reuse the initial plan's ratio.
    geo = session.context["geo_by_zone"].get(zone_id, {})
    usable = (
        sum(geo[supplier_id, box["box_id"]]["usable_volume_l"] * int(box["n"]) for box in boxes)
        if all((supplier_id, box["box_id"]) in geo for box in boxes)
        else 0
    )
    cargo = session.cargo_liters.get(line["unit_id"])
    return {
        "packing_failure": line.get("packing_failure"),
        "max_box_count": session.box_limits[line["unit_id"]],
        "minimum_cost_confirmed": line.get("minimum_cost_confirmed"),
        "termination": line.get("termination"),
        "peak_box_utilization": _peak_box(line, session, supplier_id),
        "volume_utilization": str(cargo / usable) if usable and cargo is not None else None,
        "manual_changes": {},
        "unit_id": str(line.get("unit_id") or ""),
        "zone_id": zone_id,
        "zone_label": SCH.ZONE_CN.get(zone_key, zone_key),
        "box_id": box_id,
        "box_count": int(line.get("n_boxes") or 0),
        "unit_price": _money(unit_price),
        "manual_price": len(parts) == 1 and parts[0].get("rate_source") == MANUAL_SOURCE_PRICE,
        "amount": _money(line.get("amount")),
        "capacity_source": None,
        "note": line.get("amount_status") or None,
        "box_options": options,
        "box_parts": [
            {
                "box_id": b["box_id"],
                "count": int(b["n"]),
                "unit_price": _money(prices.get(b["box_id"])),
            }
            for b in boxes
        ]
        if len(boxes) > 1
        else [],
        "editable": bool(options and line.get("packing_failure"))
        or bool(editable and len(boxes) == 1),
    }


def cost(result: dict[str, Any], order_ids: list[str]) -> dict[str, Any]:
    return asdict(CC.summarize_costs(result, order_ids))
