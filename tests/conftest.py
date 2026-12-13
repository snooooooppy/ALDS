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
    with TestClient(create_app(settings)) as test_client:
        yield test_client
