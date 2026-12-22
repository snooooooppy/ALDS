from pathlib import Path

import pytest
from alds_integration.launcher import create_app
from fastapi.testclient import TestClient


def test_dev_routes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    site = tmp_path / "web/dist/commercial"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("commercial")
    monkeypatch.setenv("ALDS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr("alds_integration.launcher.resource_root", lambda: tmp_path)
    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/commercial").text == "commercial"
        assert client.get("/commercial/orders").text == "commercial"
        assert client.get("/commercial/api/v1/unknown").status_code == 404
        assert client.get("/commercial/assets/unknown.js").status_code == 404
    monkeypatch.setenv("ALDS_SERVER", "1")
    with TestClient(create_app(), base_url="http://127.0.0.1:8501") as client:
        assert client.get("/commercial/").status_code == 404
