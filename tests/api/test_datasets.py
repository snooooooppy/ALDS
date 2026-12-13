from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from alds.domain import schema

ZONES = (
    "zone_id,price_zone_group_id,zone_name,raw_aliases,is_dry_ice\n"
    "Z1,G1,2-8℃,2~8,false\n"
    "Z2,G1,15-25℃,15~25,false\n"
).encode()

QUOTE_COLUMNS = list(schema.EXPECTED_EN["quotes"])


def _quote_csv(supplier: str) -> bytes:
    values = dict.fromkeys(QUOTE_COLUMNS, "")
    values.update(
        {
            "supplier_id": supplier,
            "price_zone_group_id": "G1",
            "volume_band_id": "V1",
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
    response = client.post("/api/v1/datasets/zones/import", files=_upload("zones.csv", ZONES))
    assert response.status_code == 200
    assert response.json()["imported"] == 2

    status = client.get("/api/v1/datasets").json()
    zones = next(item for item in status["datasets"] if item["kind"] == "zones")
    assert zones["loaded"] is True
    assert zones["row_count"] == 2
    assert "zones" not in status["missing"]

    preview = client.get("/api/v1/datasets/zones/preview").json()
    assert preview["columns"][0] == "温区编码"
    assert preview["rows"][0][0] == "Z1"
    assert preview["total"] == 2

    assert client.delete("/api/v1/datasets/zones").status_code == 204
    assert client.get("/api/v1/datasets/zones/preview").status_code == 404


def test_missing_required_reported(client: TestClient) -> None:
    missing = client.get("/api/v1/datasets").json()["missing"]

    assert "quotes" in missing
    assert "zones" in missing
    assert "cap" not in missing


def test_invalid_columns_keep_previous(client: TestClient) -> None:
    client.post("/api/v1/datasets/zones/import", files=_upload("zones.csv", ZONES))
    bad = b"zone_id,zone_name\nZ3,unknown\n"

    response = client.post("/api/v1/datasets/zones/import", files=_upload("bad.csv", bad))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_COLUMNS_MISMATCH"
    assert client.get("/api/v1/datasets/zones/preview").json()["total"] == 2


def test_duplicate_keys_rejected(client: TestClient) -> None:
    duplicate = (
        b"zone_id,price_zone_group_id,zone_name,raw_aliases,is_dry_ice\n"
        b"Z1,G1,a,x,false\n"
        b"Z1,G1,b,y,false\n"
    )

    response = client.post("/api/v1/datasets/zones/import", files=_upload("dup.csv", duplicate))

    assert response.status_code == 422
    assert response.json()["code"] == "DATASET_DUPLICATE_KEY"
    assert client.get("/api/v1/datasets/zones/preview").status_code == 404


def test_multi_file_only_for_quotes(client: TestClient) -> None:
    response = client.post(
        "/api/v1/datasets/zones/import",
        files=_upload("a.csv", ZONES) + _upload("b.csv", ZONES),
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
    response = client.get("/api/v1/templates/zones")

    assert response.status_code == 200
    assert response.content[:2] == b"PK"
    assert "attachment" in response.headers["content-disposition"]


def test_restart_restores_datasets_and_preferences(tmp_path: Path) -> None:
    base = tmp_path / "state"
    with _client(base) as first:
        assert (
            first.post(
                "/api/v1/datasets/zones/import", files=_upload("zones.csv", ZONES)
            ).status_code
            == 200
        )
        saved = first.put(
            "/api/v1/preferences",
            json={"hidden_order_columns": ["药物名称", "药物名称"]},
        )
        assert saved.json() == {"preferences": {"hidden_order_columns": ["药物名称"]}}

    with _client(base) as second:
        status = second.get("/api/v1/datasets").json()
        zones = next(item for item in status["datasets"] if item["kind"] == "zones")
        assert zones["loaded"] is True
        assert second.get("/api/v1/datasets/zones/preview").json()["total"] == 2
        assert second.get("/api/v1/preferences").json() == {
            "preferences": {"hidden_order_columns": ["药物名称"]}
        }
