"""A shipment narrows the tickets, while retaining all carriers' benchmark tariffs."""

from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from threading import RLock
from typing import Any
from zipfile import ZipFile, ZipInfo

from alds.adapters.spreadsheets.workbooks import (
    build_appointment_workbook,
    build_remaining_workbook,
    build_result_workbook,
    mark_sample,
)
from alds.application import simulation_presenter as presenter
from alds.application.simulation_engine import order_id
from alds.application.simulation_session import SimulationSession
from alds.application.simulation_validation import validate_session
from alds.shared.errors import AppError


def _ticket_subset(source: dict[str, Any], selected: set[str]) -> dict[str, Any]:
    """Each comparison carries its own fixed-box contract quotes."""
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
    result["remaining_rows"] = [
        r for r in session.context["source_rows"] if order_id(r) not in selected
    ]
    result["all_comparisons"] = session.result["comparisons"]
    return replace(
        session,
        order_ids=ids,
        raw_orders=[r for oid in ids for r in session.rows_by_order[oid]],
        result=result,
        pending={k: v for k, v in session.pending.items() if k in selected},
    )


def totals(batch: SimulationSession) -> dict[str, Any]:
    cost = presenter.cost(batch.result, batch.order_ids)
    boxes: Counter[tuple[str, str]] = Counter()
    carriers: dict[str, dict[str, Any]] = defaultdict(
        lambda: dict(count=0, boxes=0, amount=Decimal("0.00"))
    )
    execution = {order["order_id"]: order["current"] for order in cost["orders"]}
    for comparison in batch.result["comparisons"]:
        for proposal in comparison["proposals"]:
            if proposal["supplier_id"] == comparison.get("selected_supplier"):
                amount = execution[comparison["order_id"]]
                if amount is None:
                    raise AppError("INCOMPLETE_ORDER", "选票中存在不可发运订单", 409)
                carrier = carriers[proposal["supplier_id"]]
                carrier["count"] += 1
                carrier["amount"] += Decimal(amount)
                for line in proposal["lines"]:
                    for box in line["boxes"]:
                        boxes[proposal["supplier_id"], box["box_id"]] += int(box["n"])
                        carrier["boxes"] += int(box["n"])
    if cost["covered"] != len(batch.order_ids):
        raise AppError("INCOMPLETE_ORDER", "选票中存在不可发运订单", 409)
    cities = dict.fromkeys(r["hospital_city"] for r in batch.raw_orders)
    return dict(
        simulation_id=batch.simulation_id,
        batch_number=batch.batch_number,
        filename=batch.filename,
        carriers=[dict(supplier=s, **carriers[s]) for s in sorted(carriers)],
        remaining=len({order_id(r) for r in batch.result["remaining_rows"]}),
        origin=batch.parameters.default_origin_city,
        destination="、".join(list(cities)[:2])
        + (f"等 {len(cities)} 城" if len(cities) > 2 else ""),
        order_ids=batch.order_ids,
        cost=cost,
        boxes=[dict(supplier=s, box=b, count=n) for (s, b), n in sorted(boxes.items())],
        committed_at=batch.committed_at,
    )


_NAMES = {
    "simulation": "模拟与比价结果.xlsx",
    "appointment": "供应商发运预约单.xlsx",
    "remaining": "剩余订单.xlsx",
    "zip": "发运报表.zip",
}


def attachment(
    summary: dict[str, Any],
    kind: str,
    read: Callable[[str], bytes],
    *,
    sample: bool,
) -> tuple[str, bytes]:
    identity = (
        summary.get("batch_number") or summary.get("report_id") or summary["simulation_id"][:8]
    )
    prefix = ("示例-" if sample else "") + identity.removeprefix("ORD-") + "-"
    files = summary["files"]
    if not files or (kind != "zip" and kind not in files):
        raise AppError("REPORT_MISSING", "报表不存在或已过期", 404)
    name = prefix + _NAMES[kind]
    if kind != "zip":
        return name, read(kind)
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for item in files:
            # A fixed entry timestamp keeps repeat downloads byte-for-byte identical.
            archive.writestr(ZipInfo(prefix + _NAMES[item]), read(item))
    return name, output.getvalue()


class ReportArchive:
    def __init__(self) -> None:
        self.lock = RLock()
        self.entries: dict[str, tuple[dict[str, Any], dict[str, bytes]]] = {}
        self._ids: list[str] = []

    def recent(self, before: int | None = None) -> tuple[list[dict[str, Any]], int]:
        # A position in the append-only archive stays stable across new confirmations.
        with self.lock:
            end = len(self._ids) if before is None else min(before, len(self._ids))
            start = max(0, end - 3)
            return [self.entries[sid][0] for sid in reversed(self._ids[start:end])], start

    def summary(self, sid: str) -> dict[str, Any]:
        with self.lock:
            if sid not in self.entries:
                raise AppError("REPORT_MISSING", "报表已过期", 404)
            return self.entries[sid][0]

    def download(self, sid: str, kind: str) -> bytes:
        with self.lock:
            if sid not in self.entries:
                raise AppError("REPORT_MISSING", "报表已过期，请刷新批次列表", 404)
            return self.entries[sid][1][kind]

    @staticmethod
    def build_files(batch: SimulationSession, summary: dict[str, Any]) -> dict[str, bytes]:
        validation = validate_session(batch)
        if not validation["valid"]:
            raise AppError(
                "VALIDATION_FAILED",
                "；".join(dict.fromkeys(b["message"] for b in validation["blockers"])),
                409,
                validation["blockers"],
            )
        cost = summary["cost"]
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
        if batch.result["remaining_rows"]:
            files["remaining"] = build_remaining_workbook(batch.result["remaining_rows"])
        if batch.sample:
            files = {kind: mark_sample(data) for kind, data in files.items()}
        summary["files"] = list(files)
        return files

    def confirm(
        self,
        source: SimulationSession,
        batch: SimulationSession,
        summary: dict[str, Any],
        publication: AbstractContextManager[None] | None = None,
    ) -> None:
        files = self.build_files(batch, summary)
        with publication or nullcontext(), self.lock:
            if source.expired:
                raise AppError("SIMULATION_EXPIRED", "测算已过期", 409)
            self.entries[batch.simulation_id] = (summary, files)
            self._ids.append(batch.simulation_id)
