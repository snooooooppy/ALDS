"""Bounded follow-up for unresolved automatic tariffs, before freezing any bill."""

from collections import deque
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from math import prod
from time import monotonic

from alds.application.packing_service import _can_try_single, cost_bound
from alds.application.packing_worker import (
    Candidate,
    PackingWorkers,
    Problem,
    Worker,
    _selection_key,
)
from alds.config.constants import PACKING_ITEM_LIMIT
from alds.domain.packing3d.geometry import Row
from alds.shared.errors import AppError

ROUND_SECONDS = (0.5, 2.0, 5.0)
BATCH_SECONDS = 30.0


def _rank(req: Row, answer: Row) -> tuple[int, int, int]:
    catalog = {b["box_type"]: b for b in req["bins"]}
    counts = answer["counts"]
    return (
        sum(catalog[k]["cost_minor"] * n for k, n in counts),
        sum(n for _, n in counts),
        sum(prod(catalog[k]["size"]) * n for k, n in counts),
    )


def _targets(req: Row, answer: Row) -> list[Row | None]:
    if answer["status"] not in ("FEASIBLE", "UNKNOWN", "VALIDATION_FAILED"):
        return []
    if sum(i["qty"] for i in req["items"]) > PACKING_ITEM_LIMIT:
        return []
    total = _rank(req, answer)[0] if answer.get("counts") else None
    if total is not None and (
        answer.get("minimum_cost_confirmed") or total == cost_bound(req, answer)
    ):
        return []
    candidates = sorted(
        (
            b
            for b in req["bins"]
            if (total is None or b["cost_minor"] < total)
            and b["box_type"] not in answer.get("excluded_singles", ())
            and _can_try_single(req, b)
        ),
        key=lambda b: (b["cost_minor"], prod(b["size"]), b["box_type"]),
    )
    targets: list[Row | None] = list(candidates)
    if req["max_containers"] > 1 and (
        total is None or 2 * min(b["cost_minor"] for b in req["bins"]) < total
    ):
        targets.append(None)  # Unrestricted catalog, including mixed cartons.
    return targets


def _attempt(
    worker: Worker, req: Row, previous: Row, box: Row | None, stage: int, deadline: float
) -> Row:
    start = monotonic()
    seconds = min(ROUND_SECONDS[stage - 1], deadline - start)
    if seconds <= 0:
        return previous
    query = dict(req, search_stage=stage, search_deadline=deadline)
    if box is not None:
        query.update(bins=[box], max_containers=1)
    candidate = worker.run(query, seconds, summary_only=True)
    # A single-carton certificate never describes the full pricing problem.
    if box is not None:
        candidate.pop("optimality", None)
        candidate.pop("minimum_cost_confirmed", None)
    better = candidate.get("counts") and (
        not previous.get("counts") or _rank(req, candidate) < _rank(req, previous)
    )
    best = dict(candidate if better else previous)
    for field in ("single_attempts", "expanded_attempts"):
        if field in previous:
            best[field] = previous[field]
    excluded = list(previous.get("excluded_singles", ()))
    if box and any(r["level"] == "proven" for r in candidate.get("refusals", ())):
        excluded.append(box["box_type"])
    best["excluded_singles"] = excluded
    best["catalog_floor"] = max(cost_bound(req, previous), cost_bound(req, candidate))
    best["search_history"] = [
        *previous.get("search_history", ()),
        dict(
            stage=stage,
            box=box["box_type"] if box else None,
            elapsed_ms=round((monotonic() - start) * 1000),
            status=candidate["status"],
            termination=candidate.get("termination"),
            refusals=candidate.get("refusals", []),
        ),
    ]
    if best.get("counts"):
        best["minimum_cost_confirmed"] = _rank(req, best)[0] == cost_bound(req, best)
    return best


def refine(
    workers: PackingWorkers,
    problems: Iterable[Problem],
    results: dict[Candidate, Row],
    cache: dict[str, Row],
) -> None:
    """Each group has one owner per round. Never overwrite a cheaper verified layout."""
    deadline = monotonic() + BATCH_SECONDS
    groups: dict[str, list[Candidate]] = {}
    pending: dict[str, Row] = {}
    for ticket, req in problems:
        if not req or not req["bins"]:
            continue
        answer = results[ticket]
        floor = cost_bound(req, answer)
        answer["catalog_floor"] = floor
        if answer.get("counts") and _rank(req, answer)[0] == floor:
            answer["minimum_cost_confirmed"] = True
        if not _targets(req, answer):
            continue
        key = _selection_key(req)
        group = groups.setdefault(key, [])
        # Earlier failures can precede a successful solve for an identical request.
        # In that case always refine the cheapest incumbent in the group.
        if (
            group
            and answer.get("counts")
            and (
                not results[group[0]].get("counts")
                or _rank(req, answer) < _rank(req, results[group[0]])
            )
        ):
            group.insert(0, ticket)
        else:
            group.append(ticket)
        pending[key] = req

    def priority(key: str) -> tuple[bool, int, str]:
        answer = results[groups[key][0]]
        priced = bool(answer.get("counts"))
        gap = _rank(pending[key], answer)[0] - answer["catalog_floor"] if priced else 0
        return priced, -gap, key

    def drain(worker: Worker, stage: int, queue: deque[str]) -> None:
        while monotonic() < deadline:
            try:
                key = queue.popleft()
            except IndexError:
                return
            if workers.primary.closed.is_set():
                raise AppError("WORKSPACE_CHANGED", "工作区已切换，请重新测算", 409)
            req = pending[key]
            tickets = groups[key]
            answer = results[tickets[0]]
            for box in _targets(req, answer):
                if monotonic() >= deadline or answer.get("minimum_cost_confirmed"):
                    break
                if box not in _targets(req, answer):
                    continue
                answer = _attempt(worker, req, answer, box, stage, deadline)
            if answer.get("counts"):
                cache[key] = answer
            for ticket in tickets:
                if answer.get("counts") or ticket == tickets[0]:
                    results[ticket] = answer

    if pending:
        with ThreadPoolExecutor(max_workers=1) as executor:
            for stage in range(1, len(ROUND_SECONDS) + 1):
                queue = deque(sorted(pending, key=priority))
                if monotonic() >= deadline:
                    break
                helper = workers.helper
                extra = (
                    executor.submit(drain, helper, stage, queue)
                    if helper and not helper.closed.is_set() and len(queue) > 1
                    else None
                )
                drain(workers.primary, stage, queue)
                if extra:
                    extra.result()
    for key, req in pending.items():
        for ticket in groups[key]:
            answer = results[ticket]
            answer["catalog_floor"] = cost_bound(req, answer)
            answer["pending_boxes"] = [
                b["box_type"] if b else "多箱组合" for b in _targets(req, answer)
            ]
