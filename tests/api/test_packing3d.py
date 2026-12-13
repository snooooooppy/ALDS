import time
from io import BytesIO
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.domain.master import FIELDS


def upload(client: TestClient, kind: str, rows: str) -> int:
    header = ",".join(FIELDS[kind].values())
    data = (header + "\n" + rows + "\n").encode()
    return client.post(
        f"/api/v1/datasets/{kind}/import", files={"files": ("data.csv", data, "text/csv")}
    ).status_code


@pytest.mark.parametrize("value", ["2-8℃、15-25℃", "2-8℃|干冰", "全部适用", "G1", ""])
def test_exact_zone(client: TestClient, value: str) -> None:
    assert upload(client, "geo", f"A,B,28,300,300,300,{value}") == 422
    assert upload(client, "quotes", f"A,{value},0-30,苏州,北京,3") == 422


def test_handwritten_temperature_only_in_quote_import(client: TestClient) -> None:
    assert upload(client, "geo", "A,B,28,300,300,300,2~8℃") == 422
    assert upload(client, "quotes", "A,2~8℃,0-30,苏州,北京,3") == 200
    assert client.get("/api/v1/datasets/quotes/preview").json()["rows"][0][1] == "2-8℃"


def test_contracts(client: TestClient) -> None:
    assert set(client.get("/api/v1/datasets").json()["missing"]) == {"geo"}
    for kind, width in (("quotes", 6), ("geo", 7), ("pv", 4)):
        book = load_workbook(BytesIO(client.get(f"/api/v1/templates/{kind}").content))
        sheet = book.worksheets[0]
        assert sheet.max_column == width
        if kind != "pv":
            assert sheet.data_validations.count == 1
    assert upload(client, "quotes", "A,2-8℃,0-10,苏州,北京,1\nA,2-8℃,10-15,苏州,北京市,2") == 422
    assert (
        upload(client, "quotes", "\n".join(f"S{i},2-8℃,0-10,苏州,北京,1" for i in range(205)))
        == 200
    )
    assert len(client.get("/api/v1/datasets/suppliers").json()) == 205


def test_temperature_price_geometry_and_revision(client: TestClient) -> None:
    sample = client.post("/api/v1/orders/sample").json()["orders"][0]
    sap = sample["drug_sap"]
    rows = [dict(sample, zone_raw=t, qty="1", hospital_city="北京市") for t in ("2-8℃", "15-25℃")]
    assert client.put("/api/v1/orders", json={"rows": rows}).status_code == 200
    assert upload(client, "pv", f"{sap},250,100,100") == 200
    assert (
        upload(client, "quotes", "A,2-8℃,101-130,苏州,北京,301\nA,15-25℃,101-130,苏州,北京,401")
        == 200
    )
    assert upload(client, "geo", "A,B,130,507,507,507,2-8℃\nA,B,130,200,300,300,15-25℃") == 200
    assert client.post("/api/v1/datasets/validate").json() == []
    params = {"suppliers": ["A"], "mode": "enforce_3d"}
    r = client.post("/api/v1/simulations", json={"parameters": params})
    assert r.status_code == 200, r.text
    assert r.json()["orders"][0]["selected_supplier_id"] == "A"
    locked = {**params, "rules": {"products": {sap: {"rotations": ["XYZ"]}}}}
    r = client.post("/api/v1/simulations", json={"parameters": locked})
    assert r.json()["orders"][0]["selected_supplier_id"] is None
    r = client.post(
        "/api/v1/simulations",
        json={
            "parameters": {**params, "rules": {"products": {sap: {"rotations": ["XYZ", "YXZ"]}}}}
        },
    )
    assert r.status_code == 200, r.text
    sim = r.json()
    order = sim["orders"][0]
    assert order["current_amount"] == "702.00"
    assert order["proposals"][0]["packing_status"] == "FEASIBLE"
    path = (
        "/api/v1/simulations/"
        + sim["simulation_id"]
        + "/orders/"
        + quote(order["order_id"], safe="")
    )
    job = client.post(path + "/packing-jobs?revision=0")
    assert job.status_code == 202
    url = "/api/v1/packing-jobs/" + job.json()["job_id"]
    for _ in range(100):
        if client.get(url).json()["status"] == "DONE":
            break
        time.sleep(0.02)
    bins = client.get(url + "/plans").json()[0]["bins"]
    assert len(bins) == 2
    assert {b["temperature"] for b in bins} == {"2-8℃", "15-25℃"}
    for b in bins:
        detail = client.get(url + "/plans/1/bins/" + b["bin_id"]).json()
        assert len(detail["placements"]) == 1
        assert detail["schema_version"] == "1.1"
        assert {"layered", "compact", "balanced"} <= detail["layouts"].keys()
        assert detail["recommended_mode"] in detail["layouts"]
        for layout in detail["layouts"].values():
            assert layout["metrics"]["layers"][0]["count"] == 1
            assert layout["placements"][0]["rotation"] in ("XYZ", "YXZ")
        assert client.get(url + "/plans/1/bins/" + b["bin_id"]).json() == detail
        if b["temperature"] == "15-25℃":
            assert detail["placements"][0]["rotation"] == "YXZ"
    assert (
        client.patch(
            path, json={"supplier_id": "A", "segments": [], "expected_revision": 0}
        ).status_code
        == 200
    )
    assert client.get(url).status_code == 409
    assert client.delete(url).status_code == 204


def test_edit_and_roundtrip(client: TestClient) -> None:
    row = ["A", "-25至-15℃", "0-10", "苏州", "北京", "100"]
    assert upload(client, "quotes", ",".join(row)) == 200
    base = "/api/v1/datasets/quotes"
    after = row[:-1] + ["102"]
    assert client.patch(base + "/rows/0", json={"before": row, "values": after}).status_code == 204
    assert client.patch(base + "/rows/0", json={"before": row, "values": after}).status_code == 409
    export = client.get(base + "/export").content
    assert client.post(base + "/import", files={"files": ("rates.xlsx", export)}).status_code == 200
    assert client.get(base + "/preview").json()["rows"] == [after]


def test_enforced_adjustment_and_stale_session(client: TestClient) -> None:
    row = client.post("/api/v1/orders/sample").json()["orders"][0]
    assert client.put("/api/v1/orders", json={"rows": [row]}).status_code == 200
    supplier = client.get("/api/v1/datasets/suppliers").json()[0]
    res = client.post(
        "/api/v1/simulations", json={"parameters": {"suppliers": [supplier], "mode": "enforce_3d"}}
    ).json()
    order = res["orders"][0]
    segment = order["proposals"][0]["segments"][0]
    base = "/api/v1/simulations/" + res["simulation_id"]
    path = base + "/orders/" + quote(order["order_id"], safe="")
    bad = {
        "expected_revision": 0,
        "segments": [{"unit_id": segment["unit_id"], "box_id": segment["box_id"], "box_count": 6}],
    }
    assert client.patch(path, json=bad).status_code == 422
    assert client.get(base).json()["orders"][0]["revision"] == 0
    job = client.post(path + "/packing-jobs?revision=0").json()
    url = "/api/v1/packing-jobs/" + job["job_id"]
    for _ in range(100):
        if client.get(url).json()["status"] == "DONE":
            break
        time.sleep(0.03)
    assert len(client.get(url + "/plans").json()) >= 2
    client.put("/api/v1/orders", json={"rows": [row]})
    assert client.get(url).status_code == 409


def test_supported_mix_selects_56l_before_70l(client: TestClient) -> None:
    sample = client.post("/api/v1/orders/sample").json()["orders"][0]
    rows = [
        dict(sample, drug_sap=sap, qty=qty, zone_raw="2-8℃", hospital_city="合肥市")
        for sap, qty in [("CN04-IBI310020", "80"), ("CN04-IBI310019", "20")]
    ]
    assert client.put("/api/v1/orders", json={"rows": rows}).status_code == 200
    assert upload(client, "pv", "CN04-IBI310020,53,38,76\nCN04-IBI310019,110,52,85") == 200
    boxes = [(28, 295, "132.8"), (56, 380, "141.1"), (70, 410, "170.15")]
    geo = "\n".join(f"A,B{v},{v},{d},{d},{d},2-8℃" for v, d, _ in boxes)
    quotes = "\n".join(f"A,2-8℃,{v}-{v},苏州,合肥,{price}" for v, _, price in boxes)
    assert upload(client, "geo", geo) == 200
    assert upload(client, "quotes", quotes) == 200
    params = {"suppliers": ["A"], "mode": "enforce_3d", "alpha": "0.80"}
    r = client.post("/api/v1/simulations", json={"parameters": params})
    assert r.status_code == 200, r.text
    (order,) = r.json()["orders"]
    assert order["current_amount"] == "141.10"
    assert order["proposals"][0]["packing_status"] == "FEASIBLE"
