"""Manual constraints stay on the selected offer. Carrier replacement uses frozen quotes."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from .test_simulations import _order_csv, _order_row, _path_order_id, _replace_master

_COLD = "2-8℃"
_AMBIENT = "15-25℃"


pytestmark = pytest.mark.usefixtures("solver_defaults")


def _seed(client: TestClient) -> None:
    offers = [
        (supplier, zone, box, price)
        for zone in (_COLD, _AMBIENT)
        for supplier, small, large in [("A", "100", "200"), ("B", "110", "120")]
        for box, price in [("S", small), ("L", large)]
        if (supplier, zone, box) != ("B", _COLD, "L")
    ]
    # Partial coverage cannot compete, even with a very low rate.
    offers.append(("C", _COLD, "S", "1"))
    _replace_master(
        client,
        pv=[["SAP1", "药品", _COLD, "100", "100", "100"]],
        geo=[
            [sid, box, "200", "200", "300" if box == "L" else "200", zone]
            for sid, zone, box, _ in offers
        ],
        quotes=[[sid, "苏州", "北京", zone, box, price, "24"] for sid, zone, box, price in offers],
    )
    rows = [{**_order_row("P", "01", "2"), "运输温区": zone} for zone in (_COLD, _AMBIENT)]
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()


def _simulate(client: TestClient, suppliers: list[str]) -> tuple[str, str, dict]:
    root = "/api/v1/simulations"
    body = (
        client.post(root, json={"parameters": {"suppliers": suppliers}}).raise_for_status().json()
    )
    base = root + "/" + body["simulation_id"]
    (order,) = body["orders"]
    return base, base + "/orders/" + _path_order_id(order["order_id"]), order


def _box(oid: str, zone: str, name: str = "L") -> dict:
    return {"unit_id": f"{oid}#{zone}", "box_id": name, "box_count": 1}


@pytest.mark.parametrize("suppliers", [["A", "B"], ["A"]])
def test_saved_zone_constraints_match_one_combined_edit(
    client: TestClient, suppliers: list[str]
) -> None:
    _seed(client)
    for edits in [[[_COLD, _AMBIENT]], [[_COLD], [_AMBIENT]], [[_AMBIENT], [_COLD]]]:
        base, path, order = _simulate(client, suppliers)
        oid = order["order_id"]
        for revision, zones in enumerate(edits):
            segments = [_box(oid, zone) for zone in zones]
            client.patch(
                path, json={"expected_revision": revision, "segments": segments}
            ).raise_for_status()
        saved = client.get(base).raise_for_status().json()
        assert saved["orders"][0]["current_amount"] == "400.00"
        assert saved["cost_summary"]["current"] == "400.00"
        assert saved["cost_summary"]["benchmark_count"] == 1
        if "B" in suppliers:
            rival = saved["orders"][0]["proposals"][1]
            assert rival["under_constraint"] and rival["total_amount"] == "220.00"
        shipment = client.post(base + "/shipment", json={"revisions": {oid: len(edits)}})
        assert shipment.raise_for_status().json()["cost"]["benchmark_saving"] == "-90.00"
        if "B" in suppliers:
            switch = {"supplier_id": "B", "expected_revision": len(edits)}
            switched = client.patch(path, json=switch).raise_for_status().json()
            assert switched["order"]["current_amount"] == "220.00"
            assert switched["cost_summary"]["pool_alternative"] == "200.00"


def test_constraints_follow_draft_undo_and_replace_only_the_edited_zone(client: TestClient) -> None:
    _seed(client)
    _, path, order = _simulate(client, ["A", "B"])
    oid = order["order_id"]
    cold = {"expected_revision": 0, "segments": [_box(oid, _COLD)]}
    draft = client.post(path + "/preview", json=cold).raise_for_status().json()
    save = {"expected_revision": 0, "draft_id": draft["order"]["draft_id"]}
    client.patch(path, json=save).raise_for_status()
    undo = {"expected_revision": 1, "segments": [_box(oid, _COLD, "S")]}
    draft = client.post(path + "/preview", json=undo).raise_for_status().json()
    assert draft["cost_summary"]["benchmark_mean"] == "210.00"
    discard = {"expected_revision": 1, "draft_id": draft["order"]["draft_id"]}
    client.post(path + "/discard", json=discard).raise_for_status()
    ambient = {"expected_revision": 1, "segments": [_box(oid, _AMBIENT)]}
    edited = client.patch(path, json=ambient).raise_for_status().json()
    assert edited["cost_summary"]["benchmark_mean"] == "310.00"
    reset = client.patch(path, json={**undo, "expected_revision": 2}).raise_for_status().json()
    assert reset["cost_summary"]["pool_alternative"] == "220.00"
    assert reset["cost_summary"]["pool_difference"] == "-80.00"
    assert reset["order"]["current_amount"] == "300.00"


def test_carrier_change_discards_other_carriers_box_constraints(client: TestClient) -> None:
    _seed(client)
    base, path, order = _simulate(client, ["A", "B"])
    oid = order["order_id"]
    cold = {"expected_revision": 0, "segments": [_box(oid, _COLD)]}
    client.patch(path, json=cold).raise_for_status()
    # B uses its original cold-zone S carton and the explicit new ambient-zone rate.
    request = {
        "expected_revision": 1,
        "supplier_id": "B",
        "segments": [{**_box(oid, _AMBIENT), "unit_price": "10"}],
    }
    assert client.patch(path, json=request).is_success
    assert client.get(base).json()["cost_summary"]["current"] == "120.00"


def test_conflicting_requirements_for_one_zone_cannot_silently_replace_each_other(
    client: TestClient,
) -> None:
    _seed(client)
    base, path, order = _simulate(client, ["A"])
    cold = _box(order["order_id"], _COLD)
    segments = [cold, {**cold, "box_id": "S"}]
    response = client.patch(path, json={"expected_revision": 0, "segments": segments})
    assert response.status_code == 422
    assert client.get(base).json()["orders"][0] == order


def test_unverified_rival_never_publishes_a_quote_or_success_for_the_failed_zone(
    client: TestClient,
) -> None:
    _seed(client)
    # B's only cold carton requires a weight that SAP1 lacks.
    rules = {"boxes": [dict(supplier="B", box="S", temperature=_COLD, max_payload_g=500)]}
    sim = (
        client.post(
            "/api/v1/simulations",
            json={"parameters": {"suppliers": ["A", "B"], "rules": rules}},
        )
        .raise_for_status()
        .json()
    )
    oid = sim["orders"][0]["order_id"]
    path = f"/api/v1/simulations/{sim['simulation_id']}/orders/{_path_order_id(oid)}"
    cold = {"expected_revision": 0, "segments": [_box(oid, _COLD, "S")]}
    saved = client.patch(path, json=cold).raise_for_status().json()
    rival = saved["order"]["proposals"][1]
    assert not rival["under_constraint"] and rival["total_amount"] is None
    line = next(s for s in rival["segments"] if s["zone_id"] == _COLD)
    assert line["packing_failure"]["code"] == "INVALID_INPUT"
    assert line["amount"] is None and line["box_count"] == 0 and line["note"] != "OK"
    assert not rival["complete"] and saved["cost_summary"]["benchmark_count"] == 0
    assert client.patch(path, json={"expected_revision": 1, "supplier_id": "B"}).status_code == 422


@pytest.mark.parametrize(("name", "amount", "eligible"), [("L", "300.00", 1), ("S", "200.00", 2)])
def test_manual_request_can_recover_a_priced_zone_only_after_real_validation(
    client: TestClient, name: str, amount: str, eligible: int
) -> None:
    _seed(client)
    worker = client.app.state.workspaces.original.simulations.worker
    select = worker.select

    def timed_out(requests, cache):
        results = select(requests, cache)
        for uid, sid in results:
            if uid.endswith("#" + _COLD):
                results[uid, sid] = dict(status="UNKNOWN", termination="time_limit", message="超时")
        return results

    # Exercise manual / fixed-bill recovery after even the retry budget is exhausted.
    with (
        patch.object(worker, "select", side_effect=timed_out),
        patch("alds.application.cost_search.BATCH_SECONDS", 0),
    ):
        base, path, order = _simulate(client, ["A", "B", "C"])
    assert order["selected_supplier_id"] is None
    oid = order["order_id"]
    box = _box(oid, _COLD, name)
    change = {"expected_revision": 0, "supplier_id": "A", "segments": [box]}
    # The only distribution Packvium finds uses one carton, not two.
    for price in ({}, {"unit_price": "1.00"}):
        bad = {**change, "segments": [{**box, "box_count": 2, **price}]}
        assert client.patch(path, json=bad).status_code == 422
    for sid, bid in [("B", "L"), ("C", "S")]:
        manual = {**_box(oid, _COLD, bid), "unit_price": "1.00"}
        missing = {**change, "supplier_id": sid, "segments": [manual]}
        assert client.patch(path, json=missing).status_code == 422
    assert client.get(base).json()["orders"][0] == order
    with patch.object(worker, "run", wraps=worker.run) as run:
        recovered = client.patch(path, json=change).raise_for_status().json()
    assert run.call_count == eligible
    selected, rival, missing_zone = recovered["order"]["proposals"]
    assert selected["complete"] and selected["packing_status"] == "FEASIBLE"
    assert selected["total_amount"] == amount and not selected["reasons"]
    line = next(s for s in selected["segments"] if s["zone_id"] == _COLD)
    assert not line.get("packing_failure") and "optimality" not in line
    if eligible == 2:
        assert rival["complete"] and rival["total_amount"] == "220.00"
    else:
        assert not rival["under_constraint"] and rival["total_amount"] is None
    assert not missing_zone["under_constraint"] and missing_zone["total_amount"] is None
    assert (
        sum(q["amount"] is not None for q in recovered["cost_summary"]["orders"][0]["quotes"])
        == eligible
    )
    assert recovered["cost_summary"]["current"] == amount
    assert client.get(base + "/validation").json()["valid"]
    assert client.post(base + "/commit").raise_for_status().json()["valid"]
    client.get(base + "/exports/appointment").raise_for_status()
