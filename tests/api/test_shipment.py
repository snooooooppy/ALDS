from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook


def test_confirmed_subset_and_archive(client: TestClient) -> None:
    client.post("/api/v1/orders/sample").raise_for_status()
    suppliers = ["中集冷云", "生生物流"]
    ids = []
    for _ in range(4):
        result = client.post(
            "/api/v1/simulations",
            json={"parameters": {"suppliers": suppliers, "mode": "scalar"}},
        ).json()
        sid = result["simulation_id"]
        ids.append(sid)
        url = "/api/v1/simulations/" + sid
        assert result["cost_summary"]["current"] == "19782.96"
        assert result["cost_summary"]["benchmark_mean"] == "20784.04"
        assert result["cost_summary"]["benchmark_saving"] == "1001.08"
        assert result["cost_summary"]["pool_difference"] == "1489.04"
        order = next(o for o in result["orders"] if o["plan_no"] == "P101")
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
    first = client.get("/api/v1/reports")
    recent = first.json()
    assert [r["simulation_id"] for r in recent] == ids[:0:-1]
    earlier = client.get("/api/v1/reports", params={"before": first.headers["X-Reports-Before"]})
    assert [r["simulation_id"] for r in earlier.json()] == ids[:1]
    assert "X-Reports-Before" not in earlier.headers
    assert client.get("/api/v1/reports/" + ids[0] + "/simulation").is_success
    assert client.get("/api/v1/reports/missing/simulation").status_code == 404
    for kind in ("appointment", "simulation"):
        data = client.get("/api/v1/reports/" + ids[1] + "/" + kind)
        assert data.is_success
        book = load_workbook(BytesIO(data.content), read_only=True)
        if kind == "appointment":
            rows = list(book.worksheets[0].values)
            assert len(rows) == 2
            assert rows[1][3] == order["plan_no"]
        else:
            archived = recent[-1]["cost"]
            assert archived["benchmark_count"] == archived["pool_count"] == 1
            assert archived["benchmark_saving"] == "10.50"
            assert archived["pool_difference"] == "21.00"
            summary = book["成本汇总"]
            assert summary["B3"].value == 279
            assert summary["B4"].value == 289.5
            assert summary["B5"].value == 10.5
            assert summary["B7"].value == 21
            assert book["竞价池比价"].max_row == 3
            assert book["全库基准分析"].max_row == 4
        book.close()
    assert client.delete("/api/v1/orders/sample").is_success
    assert client.get("/api/v1/reports").json() == []
