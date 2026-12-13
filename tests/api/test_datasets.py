from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from alds.domain.master import FIELDS

PV = b"sap_code,length_mm,width_mm,height_mm\nZ1,10,20,30\nZ2,12,30,25\n"

QUOTE_COLUMNS = list(FIELDS["quotes"])


def _quote_csv(supplier: str) -> bytes:
    values = dict.fromkeys(QUOTE_COLUMNS, "")
    values.update(
        {
            "supplier_id": supplier,
            "temperature": "2-8℃",
            "volume_range": "0-10",
            "unit_price": "90",
            "origin_city": "苏州",
            "dest_city": "北京",
        }
    )
    lines = [",".join(QUOTE_COLUMNS), ",".join(values[column] for column in QUOTE_COLUMNS)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _upload(name: str, data: bytes) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", (name, data, "text/csv"))]


def _client(base: Path) -> TestClient:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(base),
    )
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    client.headers["X-ALDS-Token"] = client.get("/api/v1/session").json()["token"]
    return client


def test_import_status_preview_and_clear(client: TestClient) -> None:
    response = client.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV))
    assert response.status_code == 200
    assert response.json()["imported"] == 2

    status = client.get("/api/v1/datasets").json()
    pv = next(item for item in status["datasets"] if item["kind"] == "pv")
    assert pv["loaded"] is True
    assert pv["row_count"] == 2
    assert "pv" not in status["missing"]

    preview = client.get("/api/v1/datasets/pv/preview").json()
    assert preview["columns"][0] == "药物SAP编码"
    assert preview["rows"][0][0] == "Z1"
    assert preview["total"] == 2

    assert client.delete("/api/v1/datasets/pv").status_code == 204
    assert client.get("/api/v1/datasets/pv/preview").status_code == 404


def test_missing_required_reported(client: TestClient) -> None:
    missing = client.get("/api/v1/datasets").json()["missing"]

    assert "quotes" in missing
    assert "pv" in missing
    assert "cap" not in missing


def test_invalid_columns_keep_previous(client: TestClient) -> None:
    client.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV))
    bad = b"zone_id,zone_name\nZ3,unknown\n"

    response = client.post("/api/v1/datasets/pv/import", files=_upload("bad.csv", bad))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_COLUMNS_MISMATCH"
    assert client.get("/api/v1/datasets/pv/preview").json()["total"] == 2


def test_duplicate_keys_rejected(client: TestClient) -> None:
    duplicate = PV.replace(b"Z2", b"Z1")
    response = client.post("/api/v1/datasets/pv/import", files=_upload("dup.csv", duplicate))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_DUPLICATE_KEY"
    assert client.get("/api/v1/datasets/pv/preview").status_code == 404


def test_multi_file_only_for_quotes(client: TestClient) -> None:
    response = client.post(
        "/api/v1/datasets/pv/import",
        files=_upload("a.csv", PV) + _upload("b.csv", PV),
    )
    assert response.status_code == 400
    assert response.json()["code"] == "DATASET_MULTI_FILE_NOT_ALLOWED"

    quotes = client.post(
        "/api/v1/datasets/quotes/import",
        files=_upload("s1.csv", _quote_csv("S1")) + _upload("s2.csv", _quote_csv("S2")),
    )
    assert quotes.status_code == 200
    assert quotes.json()["imported"] == 2


def test_template_download(client: TestClient) -> None:
    response = client.get("/api/v1/templates/pv")

    assert response.status_code == 200
    assert response.content[:2] == b"PK"
    assert "attachment" in response.headers["content-disposition"]


def test_restart_restores_datasets_and_preferences(tmp_path: Path) -> None:
    base = tmp_path / "state"
    with _client(base) as first:
        assert (
            first.post("/api/v1/datasets/pv/import", files=_upload("pv.csv", PV)).status_code == 200
        )
        saved = first.put(
            "/api/v1/preferences",
            json={"hidden_order_columns": ["药物名称", "药物名称"]},
        )
        assert saved.json() == {"preferences": {"hidden_order_columns": ["药物名称"]}}

    with _client(base) as second:
        status = second.get("/api/v1/datasets").json()
        pv = next(item for item in status["datasets"] if item["kind"] == "pv")
        assert pv["loaded"] is True
        assert second.get("/api/v1/datasets/pv/preview").json()["total"] == 2
        assert second.get("/api/v1/preferences").json() == {
            "preferences": {"hidden_order_columns": ["药物名称"]}
        }


def test_only_current_contracts_are_available(client: TestClient) -> None:
    repository = client.app.state.workspaces.original.datasets._repository
    repository.save(
        "quotes",
        "old.csv",
        ["supplier_id", "volume_band_id"],
        [{"supplier_id": "old", "volume_band_id": "V1"}],
    )
    status = client.get("/api/v1/datasets").json()
    assert {d["kind"] for d in status["datasets"]} == set(FIELDS)
    assert "quotes" in status["missing"]
    assert client.get("/api/v1/datasets/suppliers").json() == []
    assert client.get("/api/v1/datasets/quotes/preview").status_code == 404
    assert client.get("/api/v1/templates/zones").status_code == 422
    assert (
        client.post(
            "/api/v1/datasets/quotes/import", files=_upload("new.csv", _quote_csv("S1"))
        ).status_code
        == 200
    )
    assert client.get("/api/v1/datasets/suppliers").json() == ["S1"]


def test_current_upload_fixtures_end_to_end(client: TestClient) -> None:
    base = Path(__file__).parents[1] / "fixtures" / "frontend"
    for prefix, kind in (("01_*_S*", "quotes"), ("02_*", "geo"), ("03_*", "pv"), ("04_*", "cap")):
        files = [
            ("files", (path.name, path.read_bytes(), "text/csv"))
            for path in sorted((base / "datasets").glob(prefix + ".csv"))
        ]
        assert len(files) == (3 if kind == "quotes" else 1)
        response = client.post(f"/api/v1/datasets/{kind}/import", files=files)
        assert response.status_code == 200, response.text
    orders = base / "orders" / "订单_50票_64行.csv"
    response = client.post(
        "/api/v1/orders/import", files={"file": (orders.name, orders.read_bytes(), "text/csv")}
    )
    assert response.json()["imported"] == 64
    assert client.post("/api/v1/datasets/validate").json() == []
    suppliers = client.get("/api/v1/datasets/suppliers").json()
    assert len(suppliers) == 3
    result = client.post("/api/v1/simulations", json={"parameters": {"suppliers": suppliers}})
    assert result.status_code == 200, result.text
    assert len(result.json()["orders"]) == 50
    sid = result.json()["simulation_id"]
    assert client.post(f"/api/v1/simulations/{sid}/commit").json()["valid"]


def test_stale_version_rejected_even_for_an_unchanged_row(client: TestClient) -> None:
    base = "/api/v1/datasets/pv"
    client.post(base + "/import", files=_upload("data.csv", PV))
    preview = client.get(base + "/preview").json()
    for index in (0, 1):
        before = preview["rows"][index][:4]
        response = client.patch(
            base + f"/rows/{index}",
            json={
                "before": before,
                "values": before[:-1] + ["88"],
                "expected_version": preview["version"],
            },
        )
        assert response.status_code == (204 if index == 0 else 409)
    latest = client.get(base + "/preview").json()
    assert latest["rows"][0][3] == "88"
    assert latest["rows"][1] == preview["rows"][1]
