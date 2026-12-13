from __future__ import annotations

from pathlib import Path

import pytest

from alds.config.constants import DEFAULT_PORT
from alds.config.settings import Settings


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "project"
    (root / "web").mkdir(parents=True)
    monkeypatch.setattr("alds.config.settings.config_root", lambda: root)
    for key in ("ALDS_HOST", "ALDS_PORT", "ALDS_LOG_LEVEL", "ALDS_DATA_DIR"):
        monkeypatch.delenv(key, raising=False)
    return root


def test_reads_project_env_from_subdirectory(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / ".env").write_text("ALDS_PORT=19001\nALDS_DATA_DIR=state\n", encoding="utf-8")
    monkeypatch.chdir(project / "web")

    settings = Settings.from_env()

    assert settings.port == 19001
    assert settings.paths.base_dir == (project / "state").resolve()


def test_current_directory_env_takes_precedence(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / ".env").write_text("ALDS_PORT=19001\n", encoding="utf-8")
    (project / "web" / ".env").write_text("ALDS_PORT=19002\n", encoding="utf-8")
    monkeypatch.chdir(project / "web")

    assert Settings.from_env().port == 19002


def test_relative_environment_data_dir_uses_current_directory(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(project / "web")
    monkeypatch.setenv("ALDS_DATA_DIR", "custom-state")

    assert Settings.from_env().paths.base_dir == (project / "web" / "custom-state").resolve()


def test_defaults_without_env(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(project / "web")

    assert Settings.from_env().port == DEFAULT_PORT
