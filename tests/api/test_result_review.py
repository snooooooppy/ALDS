"""Result-page order, effective volume, and guarded recommendation resets."""

from decimal import Decimal

from fastapi.testclient import TestClient

from .test_simulations import _order_csv, _order_row, _path_order_id, _seed_datasets


def test_saved_box_is_not_reset_without_confirmation(client: TestClient) -> None:
    _seed_datasets(client)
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
    assert client.post(url + "/commit").is_success
    denied = client.post(reset + "?revision=1")
    assert denied.status_code == 409 and denied.json()["code"] == "RESET_CONFIRMATION_REQUIRED"
    unchanged = client.get(url).json()
    assert unchanged["committed"]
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
