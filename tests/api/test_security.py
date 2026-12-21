from __future__ import annotations

import sqlite3
from contextlib import closing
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


@pytest.mark.skipif(not DIST_INDEX.is_file(), reason="web/dist 尚未构建")
def test_entrypoints_and_legacy_links(client: TestClient) -> None:
    portal = client.get("/").raise_for_status().text
    for name in ("clinical", "commercial"):
        path = f"/{name}/"
        entry = client.get(path).raise_for_status()
        assert path + "assets/" in entry.text
        assert entry.text != portal
        assert client.get(f"{path}api/v1/unknown").status_code == 404
        assert client.get(f"{path}assets/unknown.js").status_code == 404
    old = client.get("/master-data?source=bookmark", follow_redirects=False)
    assert old.status_code == 307
    assert old.headers["location"].endswith("/clinical/master-data?source=bookmark")
    assert client.get("/clinical/master-data").text == client.get("/clinical/").text


def test_server_gateway_and_restart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "logistics.test")
    monkeypatch.setenv("ALDS_PUBLIC_PORT", "18501")
    origin = "http://logistics.test:18501"
    settings = _settings(tmp_path)
    with TestClient(create_app(settings), base_url=origin) as client:
        for host in ("evil.example:18501", "logistics.test:8501", "127.0.0.1:18765"):
            assert client.get("/api/v1/session", headers={"Host": host}).status_code == 400
        token = client.get("/api/v1/session").json()["token"]
        client.headers["X-ALDS-Token"] = token
        assert client.post("/api/v1/shutdown").status_code == 403
        for source, expected in [("http://localhost:18501", 403), (origin, 200)]:
            response = client.put(
                "/api/v1/preferences",
                json={"hidden_order_columns": ["药物名称"]},
                headers={"Origin": source},
            )
            assert response.status_code == expected
    with TestClient(create_app(settings), base_url=origin) as restarted:
        assert restarted.get("/api/v1/preferences").json()["preferences"][
            "hidden_order_columns"
        ] == ["药物名称"]


@pytest.mark.parametrize("schema,baseline", [("1", "2"), ("2", "2"), ("3", "4")])
def test_server_rejects_incompatible_database_before_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schema: str, baseline: str
) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    settings = _settings(tmp_path)
    settings.paths.ensure()
    with pytest.raises(RuntimeError, match="缺少临床数据库"):
        create_app(settings)
    path = settings.paths.database_path
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE schema_meta (key TEXT, value TEXT)")
        db.executemany(
            "INSERT INTO schema_meta VALUES (?, ?)",
            [("schema_version", schema), ("master_data_initialized", baseline)],
        )
        db.commit()
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="版本不兼容"):
        create_app(settings)
    assert path.read_bytes() == before
