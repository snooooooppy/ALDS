"""Automatic selection shares only verified carton counts inside the current run."""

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
        "strategy": "cost",
        "max_containers": 2,
        "compare_multi_box_cost": False,
    }


OK = {"status": "FEASIBLE", "counts": (("B", 1),)}


def test_only_ticket_identity_is_ignored() -> None:
    _, original = _problem(1)
    key = packing._selection_key(original)
    assert key == packing._selection_key(_problem(2)[1])
    for field, change in [
        ("strategy", "boxes"),
        ("alpha", "0.9"),
        ("temperature", "T2"),
        ("max_containers", 3),
        ("compare_multi_box_cost", True),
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
        assert selected["U0", "S0"] == ((), "UNKNOWN")
        assert selected["U1", "S1"] == ((), "INFEASIBLE")
        assert selected["U299", "S299"] == (OK["counts"], "FEASIBLE")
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
        ("U0", "S0"): ((("B", 1),), "FEASIBLE"),
        ("U1", "S1"): ((("B", 2),), "FEASIBLE"),
    }


def test_helper_start_failure_falls_back_to_primary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(packing, "_worker_count", lambda: 2)
    workers = packing.PackingWorkers()
    assert workers.helper
    attempted = Event()

    def fail():
        attempted.set()
        raise OSError("no additional process available")

    def select(req, *, summary_only):
        assert attempted.wait(3)
        return OK

    monkeypatch.setattr(workers.helper, "_start", fail)
    monkeypatch.setattr(workers.primary, "run", select)
    answers = workers.select([_problem(0), _problem(1, qty=2)], {})
    assert attempted.is_set() and workers.helper.closed.is_set()
    assert all(status == "FEASIBLE" for _, status in answers.values())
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
