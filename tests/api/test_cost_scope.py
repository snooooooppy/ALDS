"""Shipment comparisons cover the dispatched tickets and all eligible tariffs."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application.simulation_presenter import cost

from .test_simulations import (
    QUOTE_COLUMNS,
    _csv,
    _order_id,
    _path_order_id,
    _seed_all,
    _upload,
)


@pytest.mark.parametrize(
    ("supplier", "current", "gap", "saving"),
    [
        ("S1", "100.00", "10.00", "0.00"),
        ("S2", "90.00", "0.00", "10.00"),
    ],
)
def test_subset_uses_all_tariffs_without_inviting_other_carriers(
    client: TestClient, supplier: str, current: str, gap: str, saving: str
) -> None:
    _seed_all(client)
    run = client.post("/api/v1/simulations", json={"parameters": {"suppliers": [supplier]}}).json()
    sid = run["simulation_id"]
    url = f"/api/v1/simulations/{sid}"
    oid = _order_id("P002", "02")
    full = {"revisions": {o["order_id"]: 0 for o in run["orders"]}}
    selected = {"revisions": {oid: 0}}
    preview = client.post(url + "/shipment", json=selected).json()
    amounts = preview["cost"]
    assert amounts["orders"] == [o for o in run["cost_summary"]["orders"] if o["order_id"] == oid]
    assert amounts["best"] == "90.00"
    assert amounts["worst"] == "100.00"
    assert amounts["current"] == current
    assert amounts["gap"] == gap
    assert preview["saving"] == saving
    assert preview["comparable_count"] == amounts["total"] == 1
    assert {box["supplier"] for box in preview["boxes"]} == {supplier}
    # Re-expanding the selection must still find the other ticket and all its tariffs.
    assert client.post(url + "/shipment", json=full).json()["cost"] == run["cost_summary"]
    confirmed = client.post(url + "/shipment?confirm=true", json=selected).json()
    assert confirmed["cost"] == amounts
    assert client.get("/api/v1/reports").json()[0] == confirmed
    download = client.get(f"/api/v1/reports/{sid}/simulation")
    workbook = load_workbook(BytesIO(download.content))
    for sheet, carrier, value in [("成本最优", "S2", "90.00"), ("成本最差", "S1", "100.00")]:
        rows = list(workbook[sheet].values)
        assert len(rows) == 3
        assert rows[1][:3] == (oid, carrier, value)
        assert rows[-1][2] == value
    assert workbook["成本汇总"]["B3"].value == current
    assert list(workbook["成本汇总"].values)[-1][1] == saving
    appointment = load_workbook(BytesIO(client.get(url + "/exports/appointment").content))
    assert appointment.active.max_row == 2
    assert appointment.active["B2"].value == supplier
    assert appointment.active["D2"].value == "P002"


@pytest.mark.parametrize("has_tariff", [True, False])
def test_manual_amount_never_becomes_the_benchmark(client: TestClient, has_tariff: bool) -> None:
    _seed_all(client)
    params = {"suppliers": ["S1"], "default_origin_city": "苏州" if has_tariff else "南京"}
    run = client.post("/api/v1/simulations", json={"parameters": params}).json()
    url = "/api/v1/simulations/" + run["simulation_id"]
    oid = _order_id("P002", "02")
    saved = client.patch(
        url + "/orders/" + _path_order_id(oid),
        json={
            "expected_revision": 0,
            "supplier_id": "S1",
            "segments": [{"unit_id": oid, "box_id": "B1", "box_count": 1, "unit_price": "75.01"}],
        },
    )
    assert saved.is_success, saved.text
    batch = client.post(url + "/shipment?confirm=true", json={"revisions": {oid: 1}}).json()
    amounts = batch["cost"]
    assert amounts["current"] == "75.01"
    assert amounts["comparable"] is has_tariff
    assert batch["comparable_count"] == int(has_tariff)
    assert batch["saving"] == ("24.99" if has_tariff else "0.00")
    assert amounts["gap"] == ("-14.99" if has_tariff else "0.00")
    workbook = load_workbook(BytesIO(client.get(url + "/exports/simulation").content))
    assert workbook["成本汇总"]["B3"].value == "75.01"
    assert workbook["成本汇总"]["B5"].value == ("-14.99" if has_tariff else "不可比")
    if has_tariff:
        assert (amounts["best"], amounts["worst"]) == ("90.00", "100.00")
    else:
        assert amounts["orders"][0]["best"] is amounts["orders"][0]["worst"] is None
        assert workbook["成本最优"]["C2"].value == "无可比方案"


def test_tied_carriers_are_reported_once_per_ticket(client: TestClient) -> None:
    _seed_all(client)
    rows = [[s, "2-8℃", "0-100", "苏州", "北京", "110.00"] for s in ("S1", "S2")]
    _upload(client, "quotes", _csv(QUOTE_COLUMNS, rows))
    run = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}}).json()
    url = "/api/v1/simulations/" + run["simulation_id"]
    oid = _order_id("P002", "02")
    batch = client.post(url + "/shipment?confirm=true", json={"revisions": {oid: 0}}).json()
    assert batch["cost"]["orders"][0]["n_complete"] == 2
    assert batch["cost"]["best"] == batch["cost"]["worst"] == "110.00"
    workbook = load_workbook(BytesIO(client.get(url + "/exports/simulation").content))
    for title in ["成本最优", "成本最差"]:
        sheet = workbook[title]
        assert sheet.max_row == 3
        assert set(sheet["B2"].value.split("、")) == {"S1", "S2"}
        assert sheet["C2"].value == sheet["C3"].value == "110.00"


def test_gap_uses_same_tickets_even_when_coverage_counts_match() -> None:
    # One ticket has an independent price only, a second only an actual manual amount.
    offer = {"supplier_id": "A", "total_amount": "10.00", "complete": True}
    manual = {
        "supplier_id": "A",
        "total_amount": "50.00",
        "manual_quote": {"released": True, "source": "人工填写单价"},
    }
    result = {
        "comparisons": [
            {"order_id": "shared", "selected_supplier": "A", "proposals": [offer]},
            {"order_id": "manual", "selected_supplier": "A", "proposals": [manual]},
        ],
        "_universe": {
            "comparisons": [
                {"order_id": "shared", "proposals": [dict(offer, total_amount="8.50")]},
                {"order_id": "other", "proposals": [offer]},
            ]
        },
    }
    summary = cost(result, ["shared", "manual", "other"])
    assert summary["current"] == "60.00"
    assert summary["best"] == "18.50"
    assert summary["gap"] == "1.50"
