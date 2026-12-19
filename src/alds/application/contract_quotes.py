"""Freeze one verified whole-ticket contract price per carrier for the execution bill."""

from decimal import Decimal
from typing import Any

from alds.application import master_data
from alds.application import packing_service as packing
from alds.domain import pricing
from alds.domain.costs import manual_ok
from alds.shared.errors import AppError

Row = dict[str, Any]


def _counts(line: Row) -> tuple[tuple[str, int], ...]:
    return tuple(sorted((b["box_id"], int(b["n"])) for b in line["boxes"]))


def _bill(proposal: Row) -> dict[str, tuple[tuple[str, int], ...]]:
    return {line["unit_id"]: _counts(line) for line in proposal["lines"]}


def _contract(
    ctx: Row,
    units: list[Row],
    rates: dict[Any, Any],
    selected: Row,
    sid: str,
    own: Row | None,
    cache: dict[str, Row],
) -> tuple[Decimal, list[Row], dict[tuple[str, str], Row]]:
    """Price all zones from the contract, never from an overridden unit price."""
    source = {line["unit_id"]: line for line in selected["lines"]}
    # Skip the entire carrier before requesting geometry if any required rate is missing.
    for unit in units:
        for box in source[unit["unit_id"]]["boxes"]:
            master_data.require_eligible(ctx, unit, sid, box["box_id"])

    prior = {line["unit_id"]: line for line in (own or {}).get("lines", [])}
    layouts = ctx["verified_layouts"]
    verified: dict[tuple[str, str], Row] = {}
    requests = []
    lines = []
    total = Decimal("0.00")
    for unit in units:
        uid = unit["unit_id"]
        boxes = source[uid]["boxes"]
        counts = _counts(source[uid])
        geo = master_data.priced_boxes(ctx, unit, sid, rates)
        if any((sid, bid) not in geo for bid, _ in counts):
            raise AppError("NO_RATE", f"{unit['zone_id']} 缺少同箱型有效报价")
        caps = master_data.capacities(ctx, unit, sid, geo)
        if not sum(geo[sid, bid]["usable_volume_l"] * n for bid, n in counts):
            raise AppError("NO_CAPACITY", f"{unit['zone_id']} 箱内无有效空间")
        plan = packing.selection_plan(unit, sid, caps, geo, counts)
        line = pricing.price_unit(unit, plan, sid, ctx["volume_map"], rates, ctx["cfg"], [])
        if line["amount"] is None:
            raise AppError("NO_RATE", f"{unit['zone_id']} 缺少同箱型有效报价")
        total += Decimal(line["amount"])
        line["box_options"] = prior.get(uid, {}).get("box_options", [])
        lines.append(line)
        ticket = uid, sid
        saved = layouts.get(ticket)
        if saved and saved["counts"] == counts:
            verified[ticket] = saved
            continue
        if (
            own
            and own.get("packing_status") == "FEASIBLE"
            and uid in prior
            and _counts(prior[uid]) == counts
        ):
            # A manual placement on the isolated order draft has already been checked.
            continue
        req = packing.problem(ctx, unit, sid, boxes)
        original = packing.problem(ctx, unit, selected["supplier_id"], boxes)
        # Within this unit the cargo and alpha are identical. The fixed bin
        # definitions include dimensions, quantities, SAP limits and box rules.
        if req and original and req["bins"] == original["bins"]:
            shared = layouts.get((uid, selected["supplier_id"]))
            if shared and shared["counts"] == counts:
                verified[ticket] = shared
            continue
        requests.append((ticket, req))

    if requests:
        for key, answer in ctx["worker"].select(requests, cache).items():
            if answer["status"] != "FEASIBLE":
                reason = packing.failure_details(answer)["message"]
                raise AppError("UNVERIFIED", f"{source[key[0]]['zone_id']} · {reason}")
            verified[key] = answer
    return total, lines, verified


def update_quotes(
    ctx: Row,
    units: list[Row],
    rates: dict[Any, Any],
    comparison: Row,
    *,
    previous: Row | None = None,
    automatic: bool = False,
    cache: dict[str, Row] | None = None,
) -> None:
    """Compare the actual bill. Only a fresh automatic run may change the winner."""
    invited = {p["supplier_id"]: p for p in comparison["proposals"]}
    selected = invited.get(comparison.get("selected_supplier"))
    comparison["quotes"] = []
    if not selected:
        return
    bill = _bill(selected)
    # Prices, quantities and policies in a simulation are frozen. A carrier
    # switch or manual rate does not invalidate an identical contract bill.
    reusable = {}
    if previous:
        before = next(
            (p for p in previous["proposals"] if p["supplier_id"] == previous["selected_supplier"]),
            None,
        )
        if before and _bill(before) == bill:
            reusable = {q["supplier_id"]: q for q in previous["quotes"] if q["amount"] is not None}

    cache = {} if cache is None else cache
    best = Decimal(selected["total_amount"])
    winner = selected
    for sid in ctx["suppliers"]:
        if sid in reusable:
            comparison["quotes"].append(reusable[sid])
            continue
        own = invited.get(sid)
        quote = dict(supplier_id=sid, in_pool=own is not None, amount=None, reason="")
        comparison["quotes"].append(quote)
        if (
            own
            and own.get("complete")
            and own.get("under_constraint", True)
            and not manual_ok(own)
            and own.get("packing_status") == "FEASIBLE"
            and _bill(own) == bill
        ):
            quote["amount"] = own["total_amount"]
            continue
        try:
            amount, lines, verified = _contract(ctx, units, rates, selected, sid, own, cache)
        except AppError as exc:
            if exc.code == "WORKSPACE_CHANGED":
                raise
            quote["reason"] = exc.message
            continue
        quote["amount"] = str(amount)
        if automatic and own is not None and amount < best:
            # The new winner uses precisely the same bill. References remain valid.
            ctx["verified_layouts"].update(verified)
            own.update(
                lines=lines,
                total_amount=str(amount),
                complete=True,
                packing_status="FEASIBLE",
                incomplete_reasons=[],
                incomplete_reasons_cn="",
            )
            best, winner = amount, own
    if winner is not selected:
        comparison["recommended_supplier"] = comparison["selected_supplier"] = winner["supplier_id"]
        for proposal in invited.values():
            proposal["is_recommended"] = proposal["is_selected"] = proposal is winner
