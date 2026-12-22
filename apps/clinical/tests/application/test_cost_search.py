"""Business proof boundaries and the shared retry deadline."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from alds.application import cost_search as search
from alds.application import packing_service as packing
from alds.application.simulation_engine import _confirm_order
from alds.domain.packing3d.layers import DEFAULT_ROTATIONS, ROTATIONS

from .test_single_carton_cost import _box, _request


def _problem():
    item = dict(line="1", sap_code="A", qty=2, rotations=["XYZ"], size=(1000, 1000, 1000))
    return _request([item], [_box("M", 150, (40,) * 3), _box("S", 100, (30,) * 3)])


def _verified(name):
    return dict(status="FEASIBLE", counts=((name, 1),), layout=name.encode())


def _retry(req, initial, run):
    worker = SimpleNamespace(
        primary=SimpleNamespace(run=run, closed=SimpleNamespace(is_set=lambda: False)), helper=None
    )
    ticket = ("u", "A")
    results = {ticket: initial}
    search.refine(worker, [(ticket, req)], results, {})
    return results[ticket]


def test_80_percent_is_inclusive_and_only_excludes_single_cartons():
    req = _problem()
    req["alpha"] = "0.8"
    small = _box("S", 100, (10, 10, 25))
    assert packing._can_try_single(req, small)
    req["bins"] = [_box("S", 100, (10, 10, 24)), _box("M", 150, (40,) * 3)]
    assert not packing._can_try_single(req, req["bins"][0])
    run = Mock(side_effect=AssertionError("No retry necessary"))
    assert _retry(req, _verified("M"), run)["minimum_cost_confirmed"]
    req["bins"][1]["cost_minor"] = 250
    assert search._targets(req, _verified("M")) == [None]


def test_parallel_bound_respects_extra_rotations():
    item = dict(size=(25000, 18000, 12000), qty=4, rotations=DEFAULT_ROTATIONS)
    assert packing._parallel_limit(item, (30400,) * 3) == 3
    assert packing._parallel_limit(dict(item, rotations=ROTATIONS), (30400,) * 3) is None


def test_mixed_carton_floor_prices_whole_packs_conservatively():
    req = _request(
        [dict(size=(15000, 10000, 8000), qty=300, rotations=DEFAULT_ROTATIONS, sap_code="A")],
        [
            _box("S", 279000, (304,) * 3),
            _box("M", 362700, (383,) * 3),
            _box("L", 585900, (507,) * 3),
        ],
        "0.8",
    )
    assert packing.cost_bound(req, {}) == 4 * 585900


def test_price_prefix_suffices_even_when_height_is_not_optimal():
    req = _problem()
    result = dict(
        status="FEASIBLE",
        bins=[dict(box_type="M")],
        optimality=dict(code="not_proven", lower_bound=[0, 150, 1, 123, 456], gap_key=4),
    )
    assert packing.minimum_cost_confirmed(req, result)
    result["optimality"]["lower_bound"] = [0, 100]
    assert not packing.minimum_cost_confirmed(req, result)


@pytest.mark.parametrize("level", ["observed", "inferred", "unknown_due_to_limit", "proven"])
def test_only_a_proof_can_exclude_an_unresolved_single(level):
    run = Mock(
        return_value=dict(status="UNKNOWN", refusals=[dict(reason="policy_rule", level=level)])
    )
    result = _retry(_problem(), _verified("M"), run)
    assert result["minimum_cost_confirmed"] == (level == "proven")
    assert result["pending_boxes"] == ([] if level == "proven" else ["S"])
    assert run.call_count == (1 if level == "proven" else 3)
    assert result["layout"] == b"M"


def test_retry_replaces_a_timeout_and_stops_at_cheapest_valid_layout():
    run = Mock(side_effect=[dict(status="UNKNOWN"), _verified("M"), _verified("S")])
    result = _retry(_problem(), dict(status="UNKNOWN"), run)
    assert result["minimum_cost_confirmed"]
    assert result["layout"] == b"S"
    assert [(entry["stage"], entry["box"]) for entry in result["search_history"]] == [
        (1, "S"),
        (1, "M"),
        (2, "S"),
    ]


def test_shared_deadline_keeps_best_result(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(search, "monotonic", lambda: now[0])
    monkeypatch.setattr(search, "BATCH_SECONDS", 0.25)

    def timeout(req, seconds, summary_only):
        assert seconds == 0.25
        now[0] += seconds
        return dict(status="UNKNOWN")

    run = Mock(side_effect=timeout)
    result = _retry(_problem(), _verified("M"), run)
    assert result["pending_boxes"] == ["S"] and run.call_count == 1


def test_unresolved_carrier_only_matters_if_whole_ticket_can_be_cheaper():
    units = [dict(unit_id="cold"), dict(unit_id="warm")]
    comparison = dict(
        selected_supplier="A",
        proposals=[dict(supplier_id="A", total_amount="2.00"), dict(supplier_id="B")],
    )
    answers = {(u["unit_id"], sid): dict(catalog_floor=1000) for u in units for sid in ("A", "B")}
    answers["cold", "B"].update(catalog_floor=800, pending_boxes=["S"])
    _confirm_order(comparison, units, answers)
    assert comparison["minimum_cost_confirmed"] is False
    assert comparison["cost_review"] == [dict(supplier="B", boxes=["S"])]
    answers["warm", "B"]["catalog_floor"] = 1195
    _confirm_order(comparison, units, answers)
    assert comparison["minimum_cost_confirmed"] is True


@pytest.mark.parametrize("stage", [1, 2, 3])
def test_real_retry_validates_every_placement(stage):
    req = _problem()
    req["items"].append(
        dict(line="2", sap_code="B", qty=1, rotations=DEFAULT_ROTATIONS, size=(800, 800, 800))
    )
    result = packing.solve(
        dict(req, search_stage=stage, bins=req["bins"][1:], max_containers=1), 0.5
    )
    assert result["status"] == "FEASIBLE"
    (box,) = result["bins"]
    assert box["metrics"]["packed_count"] == 3
    assert box["checks"]["top_loading"] == "PASS"
