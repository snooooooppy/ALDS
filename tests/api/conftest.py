import pytest

from tests.api.support import enable_https_login


@pytest.fixture
def https_server(monkeypatch: pytest.MonkeyPatch) -> None:
    enable_https_login(monkeypatch)
