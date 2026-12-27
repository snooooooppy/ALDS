from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings


def local_settings(base: Path) -> Settings:
    return Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(base),
    )


def local_client(base: Path) -> TestClient:
    client = TestClient(create_app(local_settings(base)), base_url="http://127.0.0.1")
    client.headers["X-ALDS-Token"] = client.get("/api/v1/session").json()["token"]
    return client


def enable_https_login(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
