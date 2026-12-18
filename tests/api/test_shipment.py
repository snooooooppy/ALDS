from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook


def test_confirmed_subset_and_archive(client: TestClient) -> None:
    client.post("/api/v1/orders/sample").raise_for_status()
    suppliers = client.get("/api/v1/datasets/suppliers").json()
    ids = []
    for _ in range(4):
        result = client.post(
            "/api/v1/simulations",
            json={"parameters": {"suppliers": suppliers[:2], "mode": "scalar"}},
        ).json()
        sid = result["simulation_id"]
        ids.append(sid)
        url = "/api/v1/simulations/" + sid
        order = result["orders"][0]
        oid = order["order_id"]
        recalc = client.post(url + "/orders/" + oid + "/recalculate?revision=0")
        assert recalc.is_success, recalc.text
        selection = {"revisions": {oid: 1}}
        assert client.post(url + "/shipment", json={"revisions": {oid: 0}}).status_code == 409
        preview = client.post(url + "/shipment", json=selection).json()
        assert preview["order_ids"] == [oid]
        assert preview["cost"]["total"] == 1
        response = client.post(url + "/shipment?confirm=true", json=selection)
        assert response.is_success, response.text
        confirmed = response.json()
        assert confirmed["cost"] == preview["cost"]
        assert client.post(url + "/orders/" + oid + "/recalculate?revision=1").status_code == 409
    recent = client.get("/api/v1/reports").json()
    assert [r["simulation_id"] for r in recent] == ids[:0:-1]
    assert client.get("/api/v1/reports/" + ids[0] + "/simulation").status_code == 404
    for kind in ("appointment", "simulation"):
        data = client.get("/api/v1/reports/" + ids[1] + "/" + kind)
        assert data.is_success
        book = load_workbook(BytesIO(data.content), read_only=True)
        if kind == "appointment":
            rows = list(book.worksheets[0].values)
            assert len(rows) == 2
            assert rows[1][3] == order["plan_no"]
        else:
            assert list(book["成本汇总"].values)[-1][1] == confirmed["saving"]
        book.close()
    assert client.delete("/api/v1/orders/sample").is_success
    assert client.get("/api/v1/reports").json() == []
