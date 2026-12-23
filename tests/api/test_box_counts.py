"""Cartons are limited by nonempty contents per temperature segment."""

import time
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from .test_simulations import _order_csv, _order_row, _path_order_id, _replace_master

pytestmark = pytest.mark.usefixtures("solver_defaults")


def _simulate(
    client: TestClient, count: int, *, large_price: str | None = None
) -> tuple[str, str, dict]:
    # 400 mm cubes need their own carton in S/M. An optional L can take 2.
    catalog = [("S", "500", "10"), ("M", "510", "12")]
    if large_price:
        catalog.append(("L", "900", large_price))
    _replace_master(
        client,
        pv=[["SAP1", "药品", "2-8℃", "400", "400", "400"]],
        geo=[["A", box, length, "500", "500", "2-8℃"] for box, length, _ in catalog],
        quotes=[["A", "苏州", "北京", "2-8℃", box, price, "24"] for box, _, price in catalog],
    )
    rows = [_order_row("P", "01", str(count))]
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    root = "/api/v1/simulations"
    result = client.post(root, json={"parameters": {"suppliers": ["A"]}}).raise_for_status().json()
    (order,) = result["orders"]
    base = f"{root}/{result['simulation_id']}"
    return base, f"{base}/orders/{_path_order_id(order['order_id'])}", order


@pytest.mark.parametrize("count", [6, 10, 12])
def test_auto_and_fixed_cartons_can_exceed_five(client: TestClient, count: int) -> None:
    base, path, order = _simulate(client, count)
    oid = order["order_id"]
    (auto,) = order["proposals"][0]["segments"]
    assert (auto["box_id"], auto["box_count"]) == ("S", count)
    assert auto["max_box_count"] == count
    assert client.get(base + "/validation").raise_for_status().json()["valid"]
    change = {"unit_id": oid, "box_id": "M", "box_count": count}
    saved = (
        client.patch(path, json={"expected_revision": 0, "segments": [change]})
        .raise_for_status()
        .json()["order"]
    )
    (manual,) = saved["proposals"][0]["segments"]
    assert (manual["box_id"], manual["box_count"]) == ("M", count)
    assert manual["max_box_count"] == count
    assert saved["current_amount"] == f"{12 * count}.00"

    job = client.post(path + "/packing-jobs?revision=1").raise_for_status().json()
    url = "/api/v1/packing-jobs/" + job["job_id"]
    deadline = time.monotonic() + 5
    while client.get(url).raise_for_status().json()["status"] != "DONE":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    plan = client.get(url + "/plans").raise_for_status().json()[0]
    assert len(plan["bins"]) == count
    assert all(b["box_type"] == "M" and b["metrics"]["packed_count"] == 1 for b in plan["bins"])
    last = client.get(f"{url}/plans/1/bins/{count}").raise_for_status().json()
    assert len(last["placements"]) == 1

    batch = (
        client.post(base + "/shipment?confirm=true", json={"revisions": {oid: 1}})
        .raise_for_status()
        .json()
    )
    assert batch["boxes"] == [{"supplier": "A", "box": "M", "count": count}]
    data = client.get(base + "/exports/appointment").raise_for_status().content
    book = load_workbook(BytesIO(data))
    sheet = book["供应商预约信息"]
    assert (sheet["S2"].value, sheet["T2"].value, book["原订单推荐信息"]["AM2"].value) == (
        "M",
        count,
        12 * count,
    )


def test_manual_cartons_must_all_be_used_and_never_exceed_units(client: TestClient) -> None:
    base, path, order = _simulate(client, 10, large_price="9")
    oid = order["order_id"]
    (segment,) = order["proposals"][0]["segments"]
    assert (segment["box_id"], segment["box_count"]) == ("L", 5)
    for name, count in [("L", 6), ("M", 11)]:
        change = {"unit_id": oid, "box_id": name, "box_count": count}
        response = client.patch(path, json={"expected_revision": 0, "segments": [change]})
        assert response.status_code == 422
        assert client.get(base).raise_for_status().json()["orders"][0] == order
    change = {"unit_id": oid, "box_id": "M", "box_count": 10}
    saved = (
        client.patch(path, json={"expected_revision": 0, "segments": [change]})
        .raise_for_status()
        .json()["order"]
    )
    assert saved["current_amount"] == "120.00"


def test_ten_units_allow_the_cheaper_five_cartons_despite_costlier_price_per_box(
    client: TestClient,
):
    # One L carries two units. Eight S and one L would cost 95, all L costs 75.
    _, _, order = _simulate(client, 10, large_price="15")
    assert order["current_amount"] == "75.00"
    (segment,) = order["proposals"][0]["segments"]
    assert (segment["box_id"], segment["box_count"]) == ("L", 5)
