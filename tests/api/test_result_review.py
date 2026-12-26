"""Result-page order, effective volume, and guarded recommendation resets."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from alds.application.packing_service import verify_proposal

from .test_simulations import (
    _create,
    _limit_sap1,
    _order_csv,
    _order_row,
    _path_order_id,
    _seed_all,
    _seed_datasets,
)

pytestmark = pytest.mark.usefixtures("solver_defaults")


def test_recalculation_restores_layout_for_target_without_repacking_other_tickets(
    client: TestClient,
) -> None:
    _seed_all(client)
    sim = _create(client)
    sid = sim["simulation_id"]
    service = client.app.state.workspaces.original.simulations
    session = service._store.get(sid)
    first, second = sim["orders"]
    oid = second["order_id"]
    layouts = session.context["verified_layouts"]
    other = layouts[first["order_id"], "S1"]
    # A reset must retain the original layout, without a fresh solver run.
    target = layouts[oid, "S1"]
    path = f"/api/v1/simulations/{sid}/orders/{_path_order_id(oid)}"
    client.post(path + "/recalculate?revision=0").raise_for_status()
    refreshed = session.context["verified_layouts"]
    assert refreshed[oid, "S1"] is target
    assert refreshed[first["order_id"], "S1"] == other
    units = [u for u in session.result["units"] if u["order_id"] == oid]
    proposal = session.result["comparisons"][1]["proposals"][0]
    result = verify_proposal(session.context, units, proposal)
    assert result["status"] == "FEASIBLE"
    assert {p["instance_id"] for p in result["bins"][0]["placements"]} == {"2-1", "2-2", "2-3"}


def test_saved_box_is_not_reset_without_confirmation(client: TestClient) -> None:
    _seed_datasets(client)
    _limit_sap1(client, "B2", 1, "S1")
    rows = [_order_row("Z", "01", "2"), _order_row("A", "02", "1")]
    assert client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).is_success
    base = "/api/v1/simulations"
    sim = client.post(base, json={"parameters": {"suppliers": ["S1"]}}).json()
    url = base + "/" + sim["simulation_id"]
    first, other = sorted(sim["orders"], key=lambda o: o["source_order"])
    assert [first["plan_no"], other["plan_no"]] == ["Z", "A"]
    oid = first["order_id"]
    path = url + "/orders/" + _path_order_id(oid)
    seg = first["proposals"][0]["segments"][0]
    # Two 1 L products, B1 = 8 L, alpha = 0.80.
    assert Decimal(seg["volume_utilization"]) == Decimal("0.3125")
    preview = client.post(
        path + "/preview",
        json={
            "expected_revision": 0,
            "segments": [{"unit_id": oid, "box_id": "B2", "box_count": 2}],
        },
    )
    assert preview.is_success, preview.text
    adjusted = preview.json()["order"]
    assert adjusted["source_order"] == 1
    ratio = adjusted["proposals"][0]["segments"][0]["volume_utilization"]
    assert Decimal(ratio) == Decimal(2) / Decimal("43.2")
    reset = path + "/recalculate"
    assert client.post(reset + "?revision=0&confirm_reset=true").status_code == 409
    saved = client.patch(
        path, json={"expected_revision": 0, "segments": [], "draft_id": adjusted["draft_id"]}
    ).json()["order"]
    assert saved["current_amount"] == "400.00"
    denied = client.post(reset + "?revision=1")
    assert denied.status_code == 409 and denied.json()["code"] == "RESET_CONFIRMATION_REQUIRED"
    unchanged = client.get(url).json()
    assert not unchanged["committed"]
    assert saved in unchanged["orders"]
    assert client.post(reset + "?revision=0&confirm_reset=true").status_code == 409
    restored = client.post(reset + "?revision=1&confirm_reset=true").json()["order"]
    assert restored["current_amount"] == "100.00"
    assert restored["revision"] == 2 and restored["source_order"] == 1
    assert restored["proposals"][0]["segments"][0] == seg
    final = client.get(url).json()
    assert other in final["orders"]
    assert not final["committed"] and final["committed_at"] is None
    assert client.get(url + "/exports/appointment").status_code == 409
    assert client.post(url + "/commit").is_success
    assert client.post(reset + "?revision=2&confirm_reset=true").json()["code"] == "LOCKED"


def test_peak_uses_fullest_carton_in_uneven_layout(client: TestClient) -> None:
    _seed_datasets(client)
    _limit_sap1(client, "B1", 2, "S1")
    rows = [_order_row("Z", "01", "3")]
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    base = "/api/v1/simulations"
    sim = client.post(base, json={"parameters": {"suppliers": ["S1"]}}).raise_for_status().json()
    oid = sim["orders"][0]["order_id"]
    path = base + "/" + sim["simulation_id"] + "/orders/" + _path_order_id(oid)
    edit = {"expected_revision": 0, "segments": [{"unit_id": oid, "box_id": "B1", "box_count": 2}]}
    preview = client.post(path + "/preview?persist=false", json=edit).raise_for_status().json()
    saved = client.patch(path, json=edit).raise_for_status().json()
    for response in (preview, saved):
        segment = response["order"]["proposals"][0]["segments"][0]
        assert Decimal(segment["volume_utilization"]) == Decimal("0.234375")
        assert segment["peak_box_utilization"] == 0.3125
