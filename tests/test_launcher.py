from __future__ import annotations

import os
import socket
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap import launcher
from alds.bootstrap.application import create_app
from alds.bootstrap.commercial import CommercialService
from alds.config.settings import Settings


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("ALDS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ALDS_COMMERCIAL_PORT", "18501")
    monkeypatch.delenv("ALDS_COMMERCIAL_MODE", raising=False)
    return Settings.from_env()


def test_launcher_owns_only_its_child(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    launch = Mock()
    monkeypatch.setattr(CommercialService, "launch", launch)
    monkeypatch.setattr(launcher, "_is_free", lambda host, port: True)
    with TestClient(create_app(settings, start_commercial=launcher._start_commercial)):
        launch.assert_called_once_with(launcher.resource_root() / "commercial-logistics", 18501)
        launch.return_value.stop.assert_not_called()
    launch.return_value.stop.assert_called_once()


def test_repeat_launch_skips_both_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "_existing_instance", lambda host, port: "http://127.0.0.1/")
    create = Mock()
    monkeypatch.setattr(launcher, "create_app", create)
    launcher.launch_workbench(open_browser=False)
    create.assert_not_called()


@pytest.mark.skipif(os.name != "posix", reason="POSIX TCP 端口复用")
def test_immediate_restart_reuses_port_only_after_listener_closes() -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        host, port = server.getsockname()
        assert not launcher._is_free(host, port)
        with socket.create_connection((host, port), timeout=2) as client:
            connection, _ = server.accept()
            connection.close()
            assert client.recv(1) == b""
    assert launcher._is_free(host, port)


def test_compose_and_frozen_skip_local_launch(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch = Mock()
    monkeypatch.setattr(CommercialService, "launch", launch)
    monkeypatch.setenv("ALDS_COMMERCIAL_MODE", "compose")
    assert launcher._start_commercial(settings) == CommercialService(18501)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert launcher._start_commercial(settings) is None
    launch.assert_not_called()


def test_busy_or_invalid_commercial_port_does_not_start_a_child(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    launch = Mock()
    monkeypatch.setattr(CommercialService, "launch", launch)
    monkeypatch.setattr(launcher, "_is_free", lambda host, port: False)
    assert launcher._start_commercial(settings) is None
    assert launcher._start_commercial(replace(settings, commercial_port=65536)) is None
    launch.assert_not_called()


def test_launch_failure_leaves_clinical_healthy(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launcher, "_is_free", lambda host, port: True)
    monkeypatch.setattr(CommercialService, "launch", Mock(side_effect=FileNotFoundError))
    app = create_app(settings, start_commercial=launcher._start_commercial)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.head("/commercial/").status_code == 503
        assert client.get("/api/v1/health").json()["status"] == "ok"


def test_server_never_starts_local_streamlit(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    start = Mock()
    with TestClient(
        create_app(settings, start_commercial=start), base_url="http://127.0.0.1:8501"
    ) as client:
        assert client.get("/commercial/").status_code == 404
        start.assert_not_called()


def test_startup_uses_custom_commercial_port_from_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ALDS_COMMERCIAL_PORT", raising=False)
    (tmp_path / ".env").write_text("ALDS_COMMERCIAL_PORT=8511\n")
    assert Settings.from_env().commercial_port == 8511
