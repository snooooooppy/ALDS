from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings


def test_seeded_sample_data_can_simulate(tmp_path: Path) -> None:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(tmp_path),
    )

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        token = client.get("/api/v1/session").json()["token"]
        client.headers["X-ALDS-Token"] = token

        datasets = client.get("/api/v1/datasets").json()
        assert not datasets["missing"]

        sample = client.post("/api/v1/orders/sample")
        assert sample.status_code == 200
        assert sample.json()["imported"] == 64

        preview = client.get("/api/v1/datasets/quotes/preview").json()
        index = preview["columns"].index("供应商")
        suppliers = sorted({row[index] for row in preview["rows"] if row[index]})

        assert len(suppliers) == 3
        assert client.post("/api/v1/datasets/validate").json() == []
        response = client.post(
            "/api/v1/simulations",
            json={
                "parameters": {
                    "suppliers": suppliers,
                    "default_origin_city": "苏州",
                    "alpha": "0.80",
                    "mode": "enforce_3d",
                }
            },
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert len(body["orders"]) == 50
        assert all(order["status"]["complete"] for order in body["orders"])
        p122 = next(o for o in body["orders"] if o["order_id"].startswith("P122|"))
        assert (p122["selected_supplier_id"], p122["current_amount"]) == ("中集冷云", "241.80")
        assert len(p122["proposals"]) == 3
        for proposal in p122["proposals"]:
            (segment,) = proposal["segments"]
            assert (segment["box_id"], segment["box_count"]) == ("BX56", 1)
        url = "/api/v1/simulations/" + body["simulation_id"]
        assert client.get(url + "/validation").json()["valid"]
        assert client.post(url + "/commit").json()["valid"]
        assert client.get(url + "/exports/simulation").is_success
        assert client.get(url + "/exports/appointment").is_success
        assert body["cost_summary"]["current"]


def test_reordered_sample_rows_use_same_native_stock_and_preserve_line_numbers(
    client: TestClient,
) -> None:
    rows = client.post("/api/v1/orders/sample").raise_for_status().json()["orders"]
    expected = {"P121": ("BX28", "279.00"), "P122": ("BX56", "241.80"), "P124": ("BX28", "390.60")}
    batch = []
    for plan in expected:
        ticket = [r for r in rows if r["plan_id"] == plan]
        batch.extend(ticket)
        batch.extend(dict(r, plan_id=plan + "R") for r in [ticket[1], ticket[0], *ticket[2:]])
    client.put("/api/v1/orders", json={"rows": batch}).raise_for_status()
    params = dict(suppliers=["中集冷云"], alpha="0.80", mode="enforce_3d")
    result = (
        client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status().json()
    )
    assert result["parameters"]["strategy"] == "cost"
    assert len(result["orders"]) == 6
    for order in result["orders"]:
        (proposal,) = order["proposals"]
        (segment,) = proposal["segments"]
        plan = order["order_id"].split("|")[0].removesuffix("R")
        assert (segment["box_id"], order["current_amount"]) == expected[plan]
        assert segment["box_count"] == 1
        assert "optimality" not in segment
        assert segment["termination"] in {"complete", "effort_limit", "time_limit"}
        assert proposal["packing_status"] == "FEASIBLE"


def test_reload_and_exit_preserve_original_data(client: TestClient) -> None:
    from alds.application.samples import sample_orders

    original = [dict(sample_orders()[0], plan_id="ORIGINAL", qty="17")]
    saved = client.put("/api/v1/orders", json={"rows": original}).json()
    assert saved["rows"][0]["plan_id"] == "ORIGINAL"
    data = (
        "物料编码,药品/物料名称,默认存储温区,长（mm）,宽（mm）,高（mm）\nTEST,测试,2-8℃,20,30,40\n"
    ).encode()
    assert client.post(
        "/api/v1/datasets/pv/import", files={"files": ("real.csv", data, "text/csv")}
    ).is_success
    # The PV import advances the version included with the dimension review.
    after_import = client.get("/api/v1/orders").json()
    assert after_import["rows"] == saved["rows"]
    assert after_import["product_version"] == saved["product_version"] + 1
    before = client.get("/api/v1/datasets").json()
    sample = client.post("/api/v1/orders/sample").json()
    assert client.get("/api/v1/datasets").json()["sample_mode"]
    assert client.delete("/api/v1/datasets/pv").status_code == 422
    assert client.delete("/api/v1/datasets/quotes").is_success
    assert client.put("/api/v1/orders", json={"rows": sample["orders"][:1]}).is_success
    assert client.post("/api/v1/orders/sample").json() == sample
    assert client.get("/api/v1/datasets").json()["missing"] == []
    assert client.delete("/api/v1/orders/sample").json() == after_import
    assert client.get("/api/v1/datasets").json() == before
    assert client.get("/api/v1/master").json()["data"]["pv"][-1]["sap_code"] == "TEST"
