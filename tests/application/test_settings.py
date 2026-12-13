from pathlib import Path

import pytest

from alds.config.settings import Settings


def test_dotenv_and_environment_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ALDS_LOG_LEVEL", raising=False)
    monkeypatch.delenv("ALDS_DATA_DIR", raising=False)
    monkeypatch.setenv("ALDS_PORT", "19876")
    (tmp_path / ".env").write_text(
        "ALDS_PORT=19875\nALDS_LOG_LEVEL=debug\nALDS_DATA_DIR=workspace\n", encoding="utf-8"
    )
    settings = Settings.from_env()
    assert settings.port == 19876
    assert settings.log_level == "DEBUG"
    assert settings.paths.base_dir == tmp_path / "workspace"
