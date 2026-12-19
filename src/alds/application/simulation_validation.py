"""Shared capacity and packing checks for adjustment, commit and export."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any

from alds.application.master_data import require_eligible
from alds.application.packing_service import verify_proposal
from alds.application.simulation_session import SimulationSession
from alds.domain.costs import manual_ok
from alds.domain.models import OrderRecalc
from alds.shared.errors import AppError


def validate_session(session: SimulationSession) -> dict[str, Any]:
    blockers: list[dict[str, Any]] = []
    if session.expired:
        blockers.append(
            {
                "code": "SIMULATION_EXPIRED",
                "order_id": None,
                "message": "参数或数据已变化，请重新模拟",
            }
        )
    for oid in sorted(session.pending):
        blockers.append({"code": "UNSAVED_ORDER", "order_id": oid, "message": "存在未保存的修改"})
    for item in session.result.get("excluded") or []:
        blockers.append(
            {
                "code": "EXCLUDED_ORDER",
                "order_id": item.get("order_id"),
                "message": "红级阻断：" + str(item.get("detail") or item.get("reason") or ""),
            }
        )
    by_order: dict[str, dict[str, dict[str, Any]]] = {}
    for unit in session.result["units"]:
        by_order.setdefault(unit["order_id"], {})[unit["unit_id"]] = unit
    for comparison in session.result.get("comparisons") or []:
        selected = next(
            (
                proposal
                for proposal in comparison.get("proposals") or []
                if proposal.get("supplier_id") == comparison.get("selected_supplier")
            ),
            None,
        )
        if selected:
            try:
                _check_capacity(session.context, by_order.get(comparison["order_id"], {}), selected)
            except AppError as exc:
                blockers.append(
                    dict(code=exc.code, order_id=comparison["order_id"], message=exc.message)
                )
        if (
            session.parameters.mode == "enforce_3d"
            and (selected or {}).get("packing_status") != "FEASIBLE"
        ):
            blockers.append(
                dict(
                    code="PACKING_INVALID",
                    order_id=comparison["order_id"],
                    message="三维校验未通过",
                )
            )
        if (
            not selected
            or selected.get("total_amount") is None
            or not selected.get("under_constraint", True)
            or not (selected.get("complete") or manual_ok(selected))
        ):
            blockers.append(
                {
                    "code": "INCOMPLETE_ORDER",
                    "order_id": comparison.get("order_id"),
                    "message": "该票没有完整可计价方案",
                }
            )
    return {"valid": not blockers, "expired": session.expired, "blockers": blockers}


def _check_capacity(
    ctx: dict[str, Any], indexed: dict[str, dict[str, Any]], proposal: dict[str, Any]
) -> None:
    expected = indexed.keys()
    ids = [line["unit_id"] for line in proposal["lines"]]
    if not expected or len(ids) != len(expected) or set(ids) != expected:
        raise AppError("UNIT_COVERAGE", "方案必须完整覆盖该票全部温区且不得重复", 422)
    sid = proposal["supplier_id"]
    for line in proposal["lines"]:
        unit = indexed.get(line["unit_id"])
        if unit is None:
            raise AppError("UNIT_UNKNOWN", "未找到对应发运单元", 422)
        geo = ctx["geo_by_zone"][unit["zone_id"]]
        quantities: Counter[str] = Counter()
        volumes = {}
        for item in unit["lines"]:
            sap = item["sap_code"]
            quantities[sap] += item["qty"]
            volumes[sap] = Decimal(item["volume_l_per_unit"])
        usable = Decimal(0)
        available: Counter[str] = Counter()
        for box in line["boxes"]:
            bid, count = box["box_id"], int(box["n"])
            if (sid, bid) not in geo:
                raise AppError("BOX_UNKNOWN", "当前供应商或温区无此箱型", 422)
            require_eligible(ctx, unit, sid, bid)
            volume = geo[sid, bid]["usable_volume_l"]
            usable += volume * count
            for sap, size in volumes.items():
                fit = int(volume // size)
                available[sap] += count * min(fit, ctx["limits"].get((sid, bid, sap), fit))
        if Decimal(unit["total_volume_l"]) > usable or quantities - available:
            raise AppError("CAPACITY_EXCEEDED", "所选箱型和箱数不足，请检查有效容积与数量上限", 422)


def verify_changes(
    session: SimulationSession, work: dict[str, Any], oid: str, rec: OrderRecalc | None
) -> None:
    # Only a contract recalculation changes competing quotes and the cost benchmark.
    repriced = rec is not None and not rec.manual_quote
    mode = session.parameters.mode
    comparison = next(c for c in work["comparisons"] if c["order_id"] == oid)
    units = [u for u in work["units"] if u["order_id"] == oid]
    indexed = {u["unit_id"]: u for u in units}
    selected = next(
        p for p in comparison["proposals"] if p["supplier_id"] == comparison["selected_supplier"]
    )
    if not selected.get("under_constraint", True) or selected.get("total_amount") is None:
        message = selected.get("incomplete_reasons_cn") or "当前供应商无法按本票约束计价"
        raise AppError("INCOMPLETE_ORDER", message, 422)
    proposals = comparison["proposals"] + work["_outside"][oid]
    for p in proposals:
        if p is not selected and (not repriced or not p.get("under_constraint", True)):
            continue
        reuse = rec is None and p.get("packing_status") == "FEASIBLE"
        try:
            _check_capacity(session.context, indexed, p)
            if not reuse:
                check = verify_proposal(session.context, units, p)
                p["packing_status"] = check["status"]
                if mode == "enforce_3d" and check["status"] != "FEASIBLE":
                    raise AppError(check["status"], check["message"], 422)
        except AppError as exc:
            if p is selected:
                raise
            p.update(under_constraint=False, total_amount=None, constraint_reason_cn=exc.message)
    if repriced:
        entry = next(c for c in work["_universe"]["comparisons"] if c["order_id"] == oid)
        entry["proposals"] = [
            {
                key: p.get(key)
                for key in ("supplier_id", "complete", "under_constraint", "total_amount")
            }
            for p in proposals
        ]
