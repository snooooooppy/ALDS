from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.config.settings import Settings


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ALDS_DATA_DIR", str(tmp_path / "state"))
    settings = Settings.from_env()
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as test_client:
        token = test_client.get("/api/v1/session").json()["token"]
        test_client.headers["X-ALDS-Token"] = token
        yield test_client


@pytest.fixture
def solver_defaults(client: TestClient) -> None:
    """Keep synthetic solver cases independent of published settings from the CSV."""
    repo = client.app.state.workspaces.original.datasets.repository
    repo.save_center(repo.center_state()[0], {}, [], False, {})
