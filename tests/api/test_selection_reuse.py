from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from alds.application.packing_service import verify_proposal
from alds.shared.errors import AppError

from .test_simulations import _seed_all


def test_pricing_and_preview_are_specific_to_ticket_and_supplier(client: TestClient) -> None:
    _seed_all(client)
    row = client.get("/api/v1/orders").json()["rows"][1]
    rows = [dict(row, plan_id=k) for k in ("X", "Y")]
    client.put("/api/v1/orders", json={"rows": rows}).raise_for_status()
    service = client.app.state.workspaces.original.simulations
    primary = service.worker.primary
    with patch.object(primary, "run", wraps=primary.run) as run:
        response = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
        body = response.raise_for_status().json()
        # Shared layout for identical cargo. S2 only needs a contract lookup on the same box.
        assert run.call_count == 1
    assert not primary.cache
    assert body["cost_summary"]["current"] == "200.00"
    assert body["cost_summary"]["benchmark_mean"] == "190.00"
    session = service._store.get(body["simulation_id"])
    for n, order in enumerate(session.result["comparisons"], 1):
        units = [u for u in session.result["units"] if u["order_id"] == order["order_id"]]
        layout = verify_proposal(session.context, units, order["proposals"][0])
        assert {p["instance_id"].split("-")[0] for p in layout["bins"][0]["placements"]} == {str(n)}


def test_switch_stops_solvers_and_resumes_saved_workspace(client, monkeypatch) -> None:
    monkeypatch.setattr("alds.application.packing_worker._worker_count", lambda: 2)
    _seed_all(client)
    workspaces = client.app.state.workspaces
    service = workspaces.original.simulations
    workers = service.worker
    workers.close()
    workers.resume()
    run = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1", "S2"]}})
    sid = run.raise_for_status().json()["simulation_id"]
    primary, helper = workers.primary, workers.helpers[0]
    old_jobs = service.jobs
    assert primary.proc and helper.proc
    client.post("/api/v1/orders/sample").raise_for_status()
    assert primary.closed.is_set() and helper.closed.is_set()
    assert primary.proc is None and helper.proc is None
    client.delete("/api/v1/orders/sample").raise_for_status()
    session = service._store.get(sid)
    order = session.result["comparisons"][0]
    units = [u for u in session.result["units"] if u["order_id"] == order["order_id"]]
    with pytest.raises(AppError, match="工作区已切换"):
        old_jobs.submit(session, order["order_id"], 0, False)
    assert service.jobs is not old_jobs
    assert verify_proposal(session.context, units, order["proposals"][0])["status"] == "FEASIBLE"
    # The original layout is still available after resuming, without another solver call.
    assert workers.primary.proc is None and workers.primary is not primary


def test_manual_repack_replays_its_verified_coordinates_without_changing_automatic_proof(
    client: TestClient,
) -> None:
    _seed_all(client)
    body = (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
        .raise_for_status()
        .json()
    )
    order = body["orders"][1]
    oid = order["order_id"]
    (segment,) = order["proposals"][0]["segments"]
    assert segment["box_id"] == "B1" and "optimality" not in segment
    sid = body["simulation_id"]
    service = client.app.state.workspaces.original.simulations
    session = service._store.get(sid)
    updated = (
        client.patch(
            f"/api/v1/simulations/{sid}/orders/{oid}",
            json={
                "expected_revision": 0,
                "segments": [{"unit_id": segment["unit_id"], "box_id": "B2", "box_count": 1}],
            },
        )
        .raise_for_status()
        .json()["order"]
    )
    assert "optimality" not in updated["proposals"][0]["segments"][0]
    units = [u for u in session.result["units"] if u["order_id"] == oid]
    comparison = next(c for c in session.result["comparisons"] if c["order_id"] == oid)
    with patch.object(service.worker, "run", side_effect=AssertionError("repacked saved layout")):
        manual = verify_proposal(session.context, units, comparison["proposals"][0])
        automatic = verify_proposal(
            session.context, units, session.recommendations[oid]["proposals"][0]
        )
    assert manual["bins"][0]["box_type"] == "B2"
    assert automatic["bins"][0]["box_type"] == "B1"
    for result in [manual, automatic]:
        assert len(result["bins"][0]["placements"]) == 3
