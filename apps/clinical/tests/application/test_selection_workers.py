"""Automatic selection shares verified layouts and native results inside a run."""

from copy import deepcopy
from threading import Barrier, Event
from unittest.mock import Mock, patch

import pytest

from alds.application import packing_worker as packing
from alds.shared.errors import AppError


def _problem(n: int, *, qty: int = 1) -> packing.Problem:
    ticket = (f"U{n}", f"S{n}")
    return ticket, {
        "unit_id": ticket[0],
        "supplier": ticket[1],
        "temperature": "T",
        "alpha": "0.8",
        "items": [dict(sap_code="A", size=[20, 30, 40], qty=qty, line=str(n), rotations=["XYZ"])],
        "bins": [
            dict(box_type="B", size=[120, 180, 240], limits={"A": 10}, rule={}, cost_minor=500)
        ],
        "max_containers": 2,
    }


OK = {"status": "FEASIBLE", "counts": (("B", 1),)}


def test_only_ticket_identity_is_ignored() -> None:
    _, original = _problem(1)
    key = packing._selection_key(original)
    assert key == packing._selection_key(_problem(2)[1])
    for field, change in [
        ("alpha", "0.9"),
        ("temperature", "T2"),
        ("max_containers", 3),
    ]:
        assert packing._selection_key({**original, field: change}) != key
    for kind, field, change in [
        ("items", "sap_code", "A2"),
        ("items", "rotations", ["XYZ", "YXZ"]),
        ("items", "qty", 2),
        ("items", "size", [25, 30, 40]),
        ("items", "weight_g", 3),
        ("bins", "limits", {"A": 1}),
        ("bins", "cost_minor", 501),
        ("bins", "box_type", "C"),
        ("bins", "rule", {"max_payload_g": 50}),
        ("bins", "size", [121, 180, 240]),
    ]:
        req = deepcopy(original)
        req[kind][0][field] = change
        assert packing._selection_key(req) != key
    rows = original["items"] + [dict(original["items"][0], qty=2)]
    assert packing._selection_key(dict(original, items=rows)) != packing._selection_key(
        dict(original, items=rows[::-1])
    )


def test_failures_are_independent_and_success_spans_chunks_and_scopes() -> None:
    workers = packing.PackingWorkers()
    cache = {}
    with patch.object(
        workers.primary,
        "run",
        side_effect=[
            {"status": "UNKNOWN"},
            {"status": "INFEASIBLE"},
            OK,
            OK,
        ],
    ) as run:
        selected = workers.select((_problem(n) for n in range(300)), cache)
        assert selected["U0", "S0"] == {"status": "UNKNOWN"}
        assert selected["U1", "S1"] == {"status": "INFEASIBLE"}
        assert selected["U299", "S299"] == OK
        assert len(cache) == 1
        workers.select([_problem(300)], cache)
        assert run.call_count == 3
        workers.select([_problem(0)], {})
        assert run.call_count == 4


def test_two_concurrent_consumers_keep_ticket_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(packing, "_worker_count", lambda: 2)
    workers = packing.PackingWorkers()
    entered = Barrier(2, timeout=3)

    def select(worker, req, *, summary_only):
        assert summary_only
        entered.wait()
        return dict(OK, counts=(("B", req["items"][0]["qty"]),))

    monkeypatch.setattr(packing.Worker, "run", select)
    assert workers.select([_problem(0), _problem(1, qty=2)], {}) == {
        ("U0", "S0"): OK,
        ("U1", "S1"): dict(OK, counts=(("B", 2),)),
    }


def test_helper_start_failure_falls_back_to_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(packing, "_worker_count", lambda: 2)
    workers = packing.PackingWorkers()
    primary_tickets = []
    attempted = Event()

    def fail():
        attempted.set()
        raise OSError("no additional process available")

    def select(req, *, summary_only):
        assert attempted.wait(3)
        assert summary_only
        primary_tickets.append((req["unit_id"], req["supplier"]))
        return OK

    monkeypatch.setattr(workers.helpers[0], "_start", fail)
    monkeypatch.setattr(workers.primary, "run", select)
    answers = workers.select([_problem(0), _problem(1, qty=2)], {})
    assert attempted.is_set() and workers.helpers[0].closed.is_set()
    assert sorted(primary_tickets) == [("U0", "S0"), ("U1", "S1")]
    assert answers == {("U0", "S0"): OK, ("U1", "S1"): OK}
    workers.close()
    with pytest.raises(AppError, match="工作区已切换"):
        workers.select([_problem(0)], {})


@pytest.mark.parametrize("cores, expected", [(None, 1), (3, 1), (4, 2), (32, 2)])
def test_worker_count_respects_available_cores(monkeypatch, cores, expected) -> None:
    monkeypatch.delattr(packing.os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(packing.os, "cpu_count", lambda: cores)
    assert packing._worker_count() == expected


def test_cancel_terminates_only_current_process_and_drops_result() -> None:
    worker = packing.Worker()
    cancelled = Event()
    proc = Mock()
    worker.proc = proc
    worker.pipe = Mock()
    worker.pipe.poll.side_effect = lambda timeout: cancelled.set()
    assert worker.run({"x": 1}, cancel=cancelled)["status"] == "UNKNOWN"
    proc.terminate.assert_called_once()
    assert not worker.cache and worker.proc is None and not worker.closed.is_set()
    assert worker.run({"x": 1}, cancel=cancelled)["status"] == "UNKNOWN"
    assert worker.proc is None


@pytest.mark.parametrize("exit_early", [False, True])
def test_timeout_and_broken_pipe_allow_a_fresh_process(exit_early: bool) -> None:
    worker = packing.Worker()
    worker.proc = Mock()
    worker.pipe = Mock()
    worker.pipe.poll.return_value = exit_early
    worker.pipe.recv.side_effect = EOFError()
    with patch.object(packing, "monotonic", side_effect=[10, 14]):
        result = worker.run({"x": 1}, seconds=2)
    assert result["status"] == ("ENGINE_ERROR" if exit_early else "UNKNOWN")
    assert not worker.cache and worker.proc is None

    def restart():
        worker.proc = Mock()
        worker.pipe = Mock()
        worker.pipe.recv.return_value = OK

    with patch.object(worker, "_start", restart):
        assert worker.run({"x": 1}, summary_only=True) == OK
    assert not worker.cache
    worker.close()


def test_shared_native_layout_replays_with_the_right_order_line_and_no_second_solve() -> None:
    from alds.application.packing_service import verify_proposal

    workers = packing.PackingWorkers()
    try:
        jobs = [_problem(11, qty=2), _problem(22, qty=2)]
        for _, req in jobs:
            req["bins"][0]["size"] = [20, 30, 100]
        cache = {}
        selected = workers.select(jobs, cache)
        assert len(cache) == 1
        for (uid, sid), req in jobs[::-1]:
            answer = selected[uid, sid]
            assert answer["optimality"]["code"]
            assert answer["counts"] == (("B", 1),)
            ctx = {
                "worker": workers,
                "geo_by_zone": {"T": {(sid, "B"): {"nominal_volume_l": 1}}},
                "verified_layouts": {(uid, sid): answer},
            }
            unit = {
                "unit_id": uid,
                "zone_id": "T",
                "lines": [dict(line_no=req["items"][0]["line"], sap_code="A", qty=2)],
            }
            proposal = {
                "supplier_id": sid,
                "lines": [{"unit_id": uid, "boxes": [{"box_id": "B", "n": 1}]}],
            }
            with patch.object(workers, "run", side_effect=AssertionError("unnecessary re-solve")):
                result = verify_proposal(ctx, [unit], proposal)
            base, top = result["bins"][0]["placements"]
            assert {base["instance_id"], top["instance_id"]} == {f"{uid[1:]}-1", f"{uid[1:]}-2"}
            assert top["supported_by"] == [base["instance_id"]]
    finally:
        workers.close()


def test_configured_worker_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(packing.os, "sched_getaffinity", raising=False)
    monkeypatch.setattr(packing.os, "cpu_count", lambda: 3)
    monkeypatch.setenv("ALDS_PACKING_WORKERS", "4")
    assert packing._worker_count() == 3
    monkeypatch.setenv("ALDS_PACKING_WORKERS", "1")
    assert packing._worker_count() == 1
    monkeypatch.setenv("ALDS_PACKING_WORKERS", "5")
    with pytest.raises(ValueError, match="ALDS_PACKING_WORKERS"):
        packing._worker_count()
