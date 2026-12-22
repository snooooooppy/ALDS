from __future__ import annotations

import http.client
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest
from alds_integration.commercial import CommercialService
from alds_integration.launcher import create_app
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ALDS_DATA_DIR", str(tmp_path))
    with TestClient(create_app(), base_url="http://127.0.0.1") as test:
        yield test


def test_no_service_does_not_fall_back_to_spa(client: TestClient) -> None:
    assert client.head("/commercial/").status_code == 503
    entry = client.get("/commercial/")
    assert entry.status_code == 503
    assert "商业化服务暂不可用" in entry.text
    assert entry.headers["cache-control"] == "no-store"
    assert client.get("/api/v1/health").json()["status"] == "ok"


@pytest.mark.parametrize("compose", [True, False])
def test_portal_checks_streamlit_before_redirecting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, compose: bool
) -> None:
    process = Mock()
    process.poll.return_value = None
    service = CommercialService(18501, None if compose else process)
    client.app.state.commercial = service
    connection = Mock()
    response = connection.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = b"ok"
    monkeypatch.setattr(http.client, "HTTPConnection", connection)

    assert client.head("/commercial/").status_code == 204
    host, port = ("commercial", 8501) if compose else ("127.0.0.1", 18501)
    assert connection.call_args.args == (host, port)
    connection.return_value.request.assert_called_with("GET", "/_stcore/health")
    redirect = client.get("/commercial/", follow_redirects=False)
    assert redirect.status_code == 302
    assert redirect.headers["location"] == "http://127.0.0.1:18501/"
    assert redirect.headers["cache-control"] == "no-store"

    response.read.return_value = b"html"
    assert client.get("/commercial/", follow_redirects=False).status_code == 503
    connection.return_value.request.side_effect = TimeoutError
    assert client.head("/commercial/").status_code == 503
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_dead_child_does_not_redirect_to_another_process(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = Mock()
    process.poll.return_value = 1
    client.app.state.commercial = CommercialService(8501, process)
    connection = Mock()
    monkeypatch.setattr(http.client, "HTTPConnection", connection)
    assert client.get("/commercial/", follow_redirects=False).status_code == 503
    connection.assert_not_called()
