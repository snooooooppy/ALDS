import os
import socket
from unittest.mock import Mock

import pytest

from alds.bootstrap import launcher


def test_repeat_launch_skips_both_servers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(launcher, "_existing_instance", lambda host, port: "http://127.0.0.1/")
    create = Mock()
    launcher.launch_workbench(open_browser=False, factory=create)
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
