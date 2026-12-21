from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings

DIST_INDEX = Path(__file__).resolve().parents[2] / "web" / "dist" / "index.html"


def _settings(base: Path) -> Settings:
    return Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(base),
    )


def test_mutation_requires_session_token(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path)), base_url="http://127.0.0.1") as client:
        rejected = client.put("/api/v1/preferences", json={"hidden_order_columns": []})
        assert rejected.status_code == 403
        assert rejected.json()["code"] == "INVALID_SESSION_TOKEN"

        token = client.get("/api/v1/session").json()["token"]
        accepted = client.put(
            "/api/v1/preferences",
            json={"hidden_order_columns": []},
            headers={"X-ALDS-Token": token},
        )
        assert accepted.status_code == 200


def test_non_loopback_host_rejected(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path)), base_url="http://evil.example") as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 400
        assert response.json()["code"] == "INVALID_HOST"


def test_office_ip_is_explicit_and_still_checks_origin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "http://192.0.2.10:8501"
    monkeypatch.setenv("ALDS_SERVER_IP", "192.0.2.10")
    with TestClient(create_app(_settings(tmp_path)), base_url=url) as client:
        assert client.get("/api/v1/health", headers={"Host": "192.0.2.11"}).status_code == 400
        token = client.get("/api/v1/session").json()["token"]
        for origin, status in [(url, 200), ("http://192.0.2.11:8501", 403)]:
            response = client.put(
                "/api/v1/preferences",
                json={"hidden_order_columns": []},
                headers={"X-ALDS-Token": token, "Origin": origin},
            )
            assert response.status_code == status


def test_cross_origin_write_rejected(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path)), base_url="http://127.0.0.1") as client:
        token = client.get("/api/v1/session").json()["token"]
        response = client.put(
            "/api/v1/preferences",
            json={"hidden_order_columns": []},
            headers={"X-ALDS-Token": token, "Origin": "http://evil.example"},
        )
        assert response.status_code == 403
        assert response.json()["code"] == "INVALID_ORIGIN"


def test_shutdown_requires_token(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path)), base_url="http://127.0.0.1") as client:
        assert client.post("/api/v1/shutdown").status_code == 403
        token = client.get("/api/v1/session").json()["token"]
        response = client.post("/api/v1/shutdown", headers={"X-ALDS-Token": token})
        assert response.status_code == 200
        assert response.json()["status"] == "shutting-down"


@pytest.mark.skipif(not DIST_INDEX.is_file(), reason="web/dist 尚未构建")
def test_static_index_is_served(tmp_path: Path) -> None:
    with TestClient(create_app(_settings(tmp_path)), base_url="http://127.0.0.1") as client:
        response = client.get("/")
        assert response.status_code == 200
        assert 'id="root"' in response.text
        assert response.headers["cache-control"] == "no-store"
        assert client.get("/index.html").headers["cache-control"] == "no-store"
        assert client.get("/api/v1/not-found").status_code == 404


def test_production_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_PRODUCTION", "1")
    app = create_app(_settings(tmp_path))
    assert app.docs_url is app.redoc_url is app.openapi_url is None
    with TestClient(app, base_url="http://127.0.0.1:18765") as client:
        token = client.get("/api/v1/session").json()["token"]
        for port, expected in [(5173, 403), (18765, 200)]:
            response = client.put(
                "/api/v1/preferences",
                json={"hidden_order_columns": []},
                headers={"X-ALDS-Token": token, "Origin": f"http://127.0.0.1:{port}"},
            )
            assert response.status_code == expected
