"""Shipment comparisons cover the dispatched tickets and all eligible tariffs."""

from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application.simulation_presenter import cost

from .test_simulations import (
    _limit_sap1,
    _order_csv,
    _order_id,
    _order_row,
    _path_order_id,
    _replace_master,
    _seed_all,
)


def _two_zone_quotes(client: TestClient, suppliers: list[str]) -> tuple[dict, str]:
    # Both carriers quote the same boxes in the first zone, different boxes in the second.
    offers = [
        ("S1", "2-8℃", "B1", "100"),
        ("S2", "2-8℃", "B1", "120"),
        ("S1", "2-8℃", "B4", "100"),
        ("S2", "2-8℃", "B4", "120"),
        ("S1", "2-8℃", "B3", "160"),
        ("S2", "2-8℃", "B3", "180"),
        ("S1", "15-25℃", "B1", "100"),
        ("S2", "15-25℃", "B2", "120"),
    ]
    _replace_master(
        client,
        pv=[["SAP1", "药品", "2-8℃", "100", "100", "100"]],
        geo=[
            [sid, box, "200", "200", "300" if box == "B3" else "200", zone]
            for sid, zone, box, _ in offers
        ],
        quotes=[[sid, "苏州", "北京", zone, box, price, "24"] for sid, zone, box, price in offers],
    )
    _limit_sap1(client, "B4", 1, "S1", "S2")
    rows = [{**_order_row("P", "01", "2"), "运输温区": zone} for zone in ("2-8℃", "15-25℃")]
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    sim = (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": suppliers}})
        .raise_for_status()
        .json()
    )
    oid = sim["orders"][0]["order_id"]
    return sim, f"/api/v1/simulations/{sim['simulation_id']}/orders/{_path_order_id(oid)}"


@pytest.mark.parametrize("suppliers", [["S1", "S2"], ["S1"]])
def test_price_reset_restores_independent_quotes(client: TestClient, suppliers: list[str]) -> None:
    sim, path = _two_zone_quotes(client, suppliers)
    order = sim["orders"][0]
    assert sim["cost_summary"]["benchmark_mean"] == "220.00"
    assert sim["cost_summary"]["orders"][0]["quotes"][1]["amount"] == "240.00"
    segment = {"unit_id": order["order_id"] + "#2-8℃", "box_id": "B1", "box_count": 1}
    client.patch(
        path, json={"expected_revision": 0, "segments": [{**segment, "unit_price": "45"}]}
    ).raise_for_status()
    draft = (
        client.post(
            path + "/preview",
            json={"expected_revision": 1, "segments": [{**segment, "reset_price": True}]},
        )
        .raise_for_status()
        .json()
    )
    assert draft["cost_summary"] == sim["cost_summary"]
    saved = (
        client.patch(path, json={"expected_revision": 1, "draft_id": draft["order"]["draft_id"]})
        .raise_for_status()
        .json()
    )
    assert saved["order"]["proposals"] == order["proposals"]
    assert saved["cost_summary"] == sim["cost_summary"]


@pytest.mark.parametrize(
    ("box", "count", "current", "rival"),
    [("B4", 2, "300.00", "240.00"), ("B3", 1, "260.00", "240.00")],
)
def test_price_reset_reprices_only_changed_packing(
    client: TestClient, box: str, count: int, current: str, rival: str
) -> None:
    sim, path = _two_zone_quotes(client, ["S1", "S2"])
    oid = sim["orders"][0]["order_id"]
    segment = {"unit_id": oid + "#15-25℃", "box_id": "B1", "box_count": 1}
    client.patch(
        path, json={"expected_revision": 0, "segments": [{**segment, "unit_price": "45"}]}
    ).raise_for_status()
    change = {"unit_id": oid + "#2-8℃", "box_id": box, "box_count": count}
    client.patch(path, json={"expected_revision": 1, "segments": [change]}).raise_for_status()
    result = (
        client.patch(
            path, json={"expected_revision": 2, "segments": [{**segment, "reset_price": True}]}
        )
        .raise_for_status()
        .json()
    )
    assert result["order"]["current_amount"] == current
    assert result["order"]["proposals"][1]["total_amount"] == rival
    assert result["cost_summary"]["pool_alternative"] == "240.00"
    assert result["cost_summary"]["benchmark_count"] == 1


def test_switch_back_clears_another_carriers_override(client: TestClient) -> None:
    sim, path = _two_zone_quotes(client, ["S1", "S2"])
    oid = sim["orders"][0]["order_id"]
    segment = {"unit_id": oid + "#2-8℃", "box_id": "B1", "box_count": 1}
    for revision, sid in enumerate(("S2", "S1")):
        client.patch(
            path,
            json={
                "expected_revision": revision,
                "supplier_id": sid,
                "segments": [{**segment, "unit_price": "45"}],
            },
        ).raise_for_status()
    restored = (
        client.patch(
            path, json={"expected_revision": 2, "segments": [{**segment, "reset_price": True}]}
        )
        .raise_for_status()
        .json()
    )
    assert restored["order"]["proposals"][1]["total_amount"] == "240.00"
    assert restored["cost_summary"] == sim["cost_summary"]
    switched = (
        client.patch(path, json={"expected_revision": 3, "supplier_id": "S2"})
        .raise_for_status()
        .json()
    )
    assert switched["order"]["current_amount"] == "240.00"


@pytest.mark.parametrize(
    ("supplier", "current", "saving"),
    [
        ("S1", "100.00", "-5.00"),
        ("S2", "90.00", "5.00"),
    ],
)
def test_subset_uses_all_tariffs_without_inviting_other_carriers(
    client: TestClient, supplier: str, current: str, saving: str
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
    assert amounts["benchmark_mean"] == "95.00"
    assert amounts["current"] == current
    assert amounts["benchmark_saving"] == saving
    assert amounts["benchmark_count"] == amounts["total"] == 1
    assert amounts["pool_count"] == 0 and amounts["pool_difference"] is None
    assert {box["supplier"] for box in preview["boxes"]} == {supplier}
    # Re-expanding the selection must still find the other ticket and all its tariffs.
    assert client.post(url + "/shipment", json=full).json()["cost"] == run["cost_summary"]
    confirmed = client.post(url + "/shipment?confirm=true", json=selected).json()
    assert confirmed["cost"] == amounts
    assert client.get("/api/v1/reports").json()[0] == confirmed
    download = client.get(f"/api/v1/reports/{sid}/simulation")
    workbook = load_workbook(BytesIO(download.content))
    rows = list(workbook["全库基准分析"].values)
    assert len(rows) == 3
    assert {row[:3] for row in rows[1:]} == {(oid, "S1", 100), (oid, "S2", 90)}
    assert workbook["成本汇总"]["B3"].value == float(current)
    assert workbook["成本汇总"]["B5"].value == float(saving)
    appointment = load_workbook(BytesIO(client.get(url + "/exports/appointment").content))
    assert appointment["原订单推荐信息"].max_row == 2
    assert appointment["原订单推荐信息"]["AJ2"].value == supplier
    assert appointment["原订单推荐信息"]["B2"].value == "P002"


def test_manual_amount_never_becomes_the_benchmark(client: TestClient) -> None:
    _seed_all(client)
    params = {"suppliers": ["S1"], "default_origin_city": "苏州"}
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
    assert amounts["benchmark_count"] == 1 and amounts["pool_count"] == 0
    assert amounts["benchmark_mean"] == "95.00"
    assert amounts["benchmark_saving"] == "19.99"
    assert amounts["pool_difference"] is None
    workbook = load_workbook(BytesIO(client.get(url + "/exports/simulation").content))
    assert workbook["成本汇总"]["B3"].value == 75.01
    assert workbook["成本汇总"]["B5"].value == 19.99


def test_manual_rate_cannot_create_a_missing_benchmark(client: TestClient) -> None:
    _seed_all(client)
    params = {"suppliers": ["S1"], "default_origin_city": "南京"}
    response = client.post("/api/v1/simulations", json={"parameters": params})
    assert response.status_code == 422
    assert response.json()["code"] == "ORDER_LINES_EXCLUDED"
    assert "南京 至 北京" in response.json()["message"]
    assert client.get("/api/v1/reports").json() == []


def test_tied_carriers_are_reported_once_per_ticket(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(
        client,
        quotes=[
            [supplier, "苏州", "北京", "2-8℃", box, "110.00", "24"]
            for supplier in ("S1", "S2")
            for box in ("B1", "B2")
        ],
    )
    run = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}}).json()
    url = "/api/v1/simulations/" + run["simulation_id"]
    oid = _order_id("P002", "02")
    batch = client.post(url + "/shipment?confirm=true", json={"revisions": {oid: 0}}).json()
    assert batch["cost"]["benchmark_count"] == 1
    assert batch["cost"]["benchmark_mean"] == "110.00"
    assert batch["cost"]["benchmark_saving"] == "0.00"
    workbook = load_workbook(BytesIO(client.get(url + "/exports/simulation").content))
    sheet = workbook["全库基准分析"]
    assert sheet.max_row == 3
    assert {sheet["B2"].value, sheet["B3"].value} == {"S1", "S2"}
    assert sheet["C2"].value == sheet["C3"].value == 110
    assert workbook["成本汇总"]["B5"].value == 0


def test_differences_omit_unmatched_tickets():
    offer = {"supplier_id": "A", "total_amount": "10.00", "complete": True}
    manual = {
        "supplier_id": "A",
        "total_amount": "50.00",
        "manual_quote": {"released": True, "source": "人工填写单价"},
    }
    shared = [
        dict(supplier_id=s, in_pool=True, amount=p, reason="")
        for s, p in [("A", "10.00"), ("B", "8.50")]
    ]
    result = {
        "comparisons": [
            {
                "order_id": "shared",
                "selected_supplier": "A",
                "proposals": [offer],
                "quotes": shared,
            },
            {"order_id": "manual", "selected_supplier": "A", "proposals": [manual]},
            {"order_id": "other", "selected_supplier": None, "proposals": [], "quotes": shared},
        ],
    }
    summary = cost(result, ["shared", "manual", "other"])
    assert summary["current"] == "60.00"
    assert summary["benchmark_saving"] == "-0.75"
    assert summary["pool_difference"] == "-1.50"
    assert summary["benchmark_count"] == summary["pool_count"] == 1


def test_37_selected_35_comparable_and_single_ticket_draft(client: TestClient) -> None:
    _replace_master(
        client,
        pv=[["SAP1", "示例药品", "2-8℃", "100", "100", "100"]],
        geo=[[s, "B1", "200", "200", "200", "2-8℃"] for s in ("S1", "S2")],
        quotes=[
            ["S1", "苏州", "北京", "2-8℃", "B1", "279.00", "24"],
            ["S2", "苏州", "北京", "2-8℃", "B1", "300.00", "24"],
            ["S1", "苏州", "上海", "2-8℃", "B1", "100.00", "24"],
        ],
    )
    rows = [_order_row(f"P{i:02}", "01", "1") for i in range(40)]
    for row in rows[35:37]:
        row["医院所在城市"] = "上海"
    for row in rows[37:]:
        row["药物SAP编码"] = "MISSING"
    client.post(
        "/api/v1/orders/import", files={"file": ("forty.csv", _order_csv(rows))}
    ).raise_for_status()
    root = "/api/v1/simulations"
    result = (
        client.post(root, json={"parameters": {"suppliers": ["S1", "S2"]}})
        .raise_for_status()
        .json()
    )
    base = root + "/" + result["simulation_id"]
    orders = [o["order_id"] for o in result["orders"]]
    assert len(orders) == 37 and len(result["pending_orders"]) == 3
    target = base + "/orders/" + _path_order_id(orders[0])

    def summary(ids, draft=None):
        return (
            client.post(
                base + "/shipment", json={"revisions": dict.fromkeys(ids, 0), "draft_id": draft}
            )
            .raise_for_status()
            .json()["cost"]
        )

    all_orders = summary(orders)
    assert (all_orders["current"], all_orders["pool_count"], all_orders["pool_difference"]) == (
        "9965.00",
        35,
        "735.00",
    )
    comparable = summary(orders[1:])
    assert (comparable["total"], comparable["pool_count"], comparable["pool_difference"]) == (
        36,
        34,
        "714.00",
    )
    solo = summary(orders[:-1])
    assert (solo["total"], solo["pool_count"], solo["pool_difference"]) == (36, 35, "735.00")
    assert summary(orders[-2:])["pool_difference"] is None
    draft = None
    for price, saving in (("300.00", "0.00"), ("362.70", "-62.70")):
        segment = dict(unit_id=orders[0], box_id="B1", box_count=1, unit_price=price)
        preview = (
            client.post(
                target + "/preview",
                json={"expected_revision": 0, "draft_id": draft, "segments": [segment]},
            )
            .raise_for_status()
            .json()
        )
        draft = preview["order"]["draft_id"]
        selected = summary(orders[:1], draft)
        assert selected["pool_difference"] == saving and selected["pool_count"] == 1
        assert selected["orders"][0]["quotes"][0]["amount"] == "279.00"
        assert comparable == summary(orders[1:])
    assert summary(orders, draft)["current"] == "10048.70"
    assert summary(orders, draft)["pool_difference"] == "651.30"
    for stale in (None, "stale"):
        response = client.post(
            base + "/shipment", json={"revisions": dict.fromkeys(orders, 0), "draft_id": stale}
        )
        assert response.status_code == 409 and response.json()["code"] == "DRAFT_CONFLICT"
    assert (
        client.post(
            target + "/recalculate?revision=0&confirm_reset=true&draft_id=stale"
        ).status_code
        == 409
    )
    restored = (
        client.post(
            target + "/recalculate",
            params={"revision": 0, "confirm_reset": True, "draft_id": draft},
        )
        .raise_for_status()
        .json()
    )
    assert restored["order"]["draft_id"] is None
    assert restored["cost_summary"] == all_orders
