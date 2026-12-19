"""Regression checks for repeated work in simulations and single-ticket edits."""

import json
from copy import deepcopy
from dataclasses import replace
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient

from alds.api.schemas.simulations import SimulationResponse
from alds.application import simulation_presenter, simulations
from alds.application.simulation_validation import validate_session
from alds.domain import packing, pricing

from .test_simulations import _create, _order_id, _path_order_id, _seed_all


def test_in_memory_normalization_matches_canonical_json() -> None:
    line = {"price": Decimal("12.345"), "boxes": [("B", 2)]}
    raw = {"units": [line, line], "by_route": {("S1", "北京"): Decimal("0.80")}}
    normalized = packing.canonical_data(raw)
    assert normalized == json.loads(packing.canonical_json(raw))
    assert normalized["units"][0]["price"] == "12.345"
    assert normalized["by_route"] == {"('S1', '北京')": "0.80"}
    normalized["units"][0]["boxes"][0][1] = 3
    assert normalized["units"][1]["boxes"] == [["B", 2]]
    assert line["boxes"] == [("B", 2)]


def test_one_rate_index_and_no_full_snapshot_serialization_on_edits(client: TestClient) -> None:
    _seed_all(client)
    params = {"suppliers": ["S1"]}
    with (
        patch.object(pricing, "build_rate_index", wraps=pricing.build_rate_index) as index,
        patch.object(packing, "canonical_json", wraps=packing.canonical_json) as serialize,
    ):
        run = (
            client.post("/api/v1/simulations", json={"parameters": params})
            .raise_for_status()
            .json()
        )
        sid = run["simulation_id"]
        session = client.app.state.workspaces.original.simulations._store.get(sid)
        target, _ = run["orders"]
        oid = target["order_id"]
        before = deepcopy(session.result)
        other_dispatch = [row for row in before["dispatch"] if row["order_id"] != oid]
        assert other_dispatch
        url = f"/api/v1/simulations/{sid}/orders/{_path_order_id(oid)}"
        segment = {"unit_id": oid, "box_id": "B1", "box_count": 2}
        for revision, edit in enumerate((segment, dict(segment, unit_price="123.456"))):
            client.patch(
                url, json={"expected_revision": revision, "segments": [edit]}
            ).raise_for_status()
            assert session.result["batch"] == before["batch"]
            assert session.result["units"] == before["units"]
            assert session.result["comparisons"][1] == before["comparisons"][1]
            assert [
                row for row in session.result["dispatch"] if row["order_id"] != oid
            ] == other_dispatch
        # S1 executes one B2 (200 vs 190) and one B1 (100 vs 90).
        # S2's cheaper two-B1 solution for the first order has a different bill.
        assert [row["benchmark_mean"] for row in run["cost_summary"]["orders"]] == [
            "195.00",
            "95.00",
        ]
        assert run["cost_summary"]["benchmark_mean"] == "290.00"
        assert run["cost_summary"]["current"] == "300.00"
        index.assert_called_once()
        serialize.assert_not_called()


def test_validation_rejects_missing_duplicate_and_foreign_units(client: TestClient) -> None:
    _seed_all(client)
    run = _create(client)
    original = client.app.state.workspaces.original.simulations._store.get(run["simulation_id"])
    reads = 0

    class Unit(dict):
        def __getitem__(self, key):
            nonlocal reads
            if key == "order_id":
                reads += 1
            return super().__getitem__(key)

    result = deepcopy(original.result)
    result["units"] = [Unit(unit) for unit in result["units"]]
    session = replace(original, result=result)
    assert validate_session(session)["valid"]
    assert reads == len(result["units"])
    ticket = session.result["comparisons"][0]
    proposal = next(
        p for p in ticket["proposals"] if p["supplier_id"] == ticket["selected_supplier"]
    )
    (line,) = proposal["lines"]
    for lines in ([], [line, line], [dict(line, unit_id=_order_id("P002", "02"))]):
        proposal["lines"] = lines
        blockers = validate_session(session)["blockers"]
        assert [(b["order_id"], b["code"]) for b in blockers] == [
            (ticket["order_id"], "UNIT_COVERAGE")
        ]


def test_serialized_view_tracks_drafts_revisions_commit_and_expiration(client: TestClient) -> None:
    _seed_all(client)
    with (
        patch.object(simulation_presenter, "view", wraps=simulation_presenter.view) as render,
        patch.object(
            SimulationResponse, "model_validate", wraps=SimulationResponse.model_validate
        ) as validate,
    ):
        created = client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1", "S2"]}}
        ).raise_for_status()
        initial = created.json()
        url = "/api/v1/simulations/" + initial["simulation_id"]
        order = initial["orders"][0]
        path = url + "/orders/" + _path_order_id(order["order_id"])
        first = client.get(url).raise_for_status()
        assert first.content == created.content
        assert first.headers["cache-control"] == created.headers["cache-control"] == "no-store"
        assert first.headers["content-type"] == "application/json"
        assert render.call_count == validate.call_count == 1

        draft = {"expected_revision": 0}
        for supplier in ("S1", "S2"):
            preview = client.post(path + "/preview", json=dict(draft, supplier_id=supplier))
            edited = preview.raise_for_status().json()["order"]
            draft["draft_id"] = edited["draft_id"]
            assert client.get(url).json()["orders"][0] == edited
        client.post(path + "/discard", json=draft).raise_for_status()
        assert client.get(url).json() == initial
        saved = client.patch(path, json={"expected_revision": 0, "supplier_id": "S1"})
        assert client.get(url).json()["orders"][0] == saved.raise_for_status().json()["order"]
        committed = client.post(url + "/commit").raise_for_status().json()
        current = client.get(url).json()
        assert current["committed"] and current["committed_at"] == committed["committed_at"]
        assert client.get(url).json() == current
        assert render.call_count == validate.call_count == 6

        latest = _create(client)
        assert client.get(url).json() == dict(current, expired=True)
        assert client.get("/api/v1/simulations/" + latest["simulation_id"]).json() == latest
        assert render.call_count == validate.call_count == 8


def test_oversized_response_is_returned_without_caching(client: TestClient) -> None:
    _seed_all(client)
    with (
        patch.object(simulations, "MAX_CACHED_VIEW_BYTES", 1),
        patch.object(simulation_presenter, "view", wraps=simulation_presenter.view) as render,
    ):
        run = _create(client)
        url = "/api/v1/simulations/" + run["simulation_id"]
        assert client.get(url).json() == client.get(url).json() == run
        assert render.call_count == 3
