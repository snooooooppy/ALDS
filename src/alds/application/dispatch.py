"""A shipment narrows the tickets, while retaining all carriers' benchmark tariffs."""

from collections import Counter, OrderedDict
from dataclasses import replace
from decimal import Decimal
from threading import RLock
from typing import Any

from alds.adapters.spreadsheets.workbooks import build_appointment_workbook, build_result_workbook
from alds.application import simulation_presenter as presenter
from alds.application.simulation_session import SimulationSession
from alds.application.simulation_validation import validate_session
from alds.shared.errors import AppError


def _ticket_subset(source: dict[str, Any], selected: set[str]) -> dict[str, Any]:
    """Restrict both the working result and its slim tariff projection without mutating either."""
    result = dict(source)
    for key in ("comparisons", "dispatch", "excluded", "rejects", "units"):
        if key in source:
            # Some rejection records identify only the shipping unit (ticket#zone).
            result[key] = [
                row
                for row in source[key]
                if (row.get("order_id") or str(row.get("unit_id", "")).partition("#")[0])
                in selected
            ]
    return result


def shipment(session: SimulationSession, revisions: dict[str, int]) -> SimulationSession:
    selected = set(revisions)
    if not selected or not selected.issubset(session.order_ids):
        raise AppError("DISPATCH_RANGE", "请选择本次测算中的订单", 422)
    if any(session.revisions.get(oid, 0) != rev for oid, rev in revisions.items()):
        raise AppError("DISPATCH_CHANGED", "订单已修改，请刷新后重新确认", 409)
    ids = [oid for oid in session.order_ids if oid in selected]
    # Keep batch-level pending_orders for the internal report. They have no shipment rows.
    result = _ticket_subset(session.result, selected)
    if "_universe" in result:
        result["_universe"] = _ticket_subset(result["_universe"], selected)
    return replace(
        session,
        order_ids=ids,
        raw_orders=[r for oid in ids for r in session.rows_by_order[oid]],
        result=result,
        pending={k: v for k, v in session.pending.items() if k in selected},
    )


def totals(batch: SimulationSession) -> dict[str, Any]:
    cost = presenter.cost(batch.result, batch.order_ids)
    comparable = presenter.comparable_orders(cost)
    saving = sum((Decimal(o["worst"]) - Decimal(o["current"]) for o in comparable), Decimal("0.00"))
    boxes: Counter[tuple[str, str]] = Counter()
    for comparison in batch.result["comparisons"]:
        for proposal in comparison["proposals"]:
            if proposal["supplier_id"] == comparison.get("selected_supplier"):
                for line in proposal["lines"]:
                    for box in line["boxes"]:
                        boxes[proposal["supplier_id"], box["box_id"]] += int(box["n"])
    cities = dict.fromkeys(r["hospital_city"] for r in batch.raw_orders)
    return dict(
        simulation_id=batch.simulation_id,
        origin=batch.parameters.default_origin_city,
        destination="、".join(list(cities)[:2])
        + (f"等 {len(cities)} 城" if len(cities) > 2 else ""),
        order_ids=batch.order_ids,
        cost=cost,
        saving=str(saving),
        comparable_count=len(comparable),
        boxes=[dict(supplier=s, box=b, count=n) for (s, b), n in sorted(boxes.items())],
        committed_at=batch.committed_at,
    )


class ReportArchive:
    def __init__(self) -> None:
        self.lock = RLock()
        self.entries: OrderedDict[str, tuple[dict[str, Any], dict[str, bytes]]] = OrderedDict()

    def recent(self) -> list[dict[str, Any]]:
        with self.lock:
            return [item[0] for item in reversed(self.entries.values())]

    def download(self, sid: str, kind: str) -> bytes:
        with self.lock:
            if sid not in self.entries:
                raise AppError("REPORT_MISSING", "报表已过期，请刷新批次列表", 404)
            return self.entries[sid][1][kind]

    def confirm(
        self, source: SimulationSession, batch: SimulationSession, summary: dict[str, Any]
    ) -> None:
        validation = validate_session(batch)
        if not validation["valid"]:
            raise AppError(
                "VALIDATION_FAILED",
                "；".join(dict.fromkeys(b["message"] for b in validation["blockers"])),
                409,
                validation["blockers"],
            )
        cost = {
            **summary["cost"],
            "saving": summary["saving"],
            "comparable_count": summary["comparable_count"],
        }
        orders = presenter.appointment_orders(batch)
        files = {
            "simulation": build_result_workbook(
                batch.result,
                batch.order_ids,
                cost,
                batch.names,
                list(batch.context.get("capacity_notes") or []),
                selected_orders=orders,
            ),
            "appointment": build_appointment_workbook(orders),
        }
        with self.lock:
            if source.expired:
                raise AppError("SIMULATION_EXPIRED", "测算已过期", 409)
            self.entries[batch.simulation_id] = (summary, files)
            while len(self.entries) > 3:
                self.entries.popitem(last=False)
