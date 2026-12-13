"""本机启动器：选择可用端口并启动回环服务。"""

from __future__ import annotations

import socket
import threading
import webbrowser

import uvicorn

from alds.bootstrap.application import create_app
from alds.config.constants import PORT_SCAN_LIMIT
from alds.config.settings import Settings


def _is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def find_available_port(host: str, start: int, limit: int = PORT_SCAN_LIMIT) -> int:
    for offset in range(limit):
        port = start + offset
        if _is_free(host, port):
            return port
    raise RuntimeError(f"{host}:{start} 起连续 {limit} 个端口均不可用")


def launch_workbench(open_browser: bool = True) -> None:
    settings = Settings.from_env()
    port = find_available_port(settings.host, settings.port)
    url = f"http://{settings.host}:{port}/"
    if open_browser:
        threading.Timer(1.0, webbrowser.open, args=(url,)).start()
    print(f"{settings.host}:{port}  {url}")
    uvicorn.run(create_app(settings), host=settings.host, port=port, log_config=None)


def main() -> None:
    launch_workbench()
