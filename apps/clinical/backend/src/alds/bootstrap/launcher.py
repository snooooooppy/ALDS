"""本机启动器：单实例检测、端口顺延、就绪后打开浏览器。"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import socket
import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import replace

import uvicorn
from fastapi import FastAPI

from alds import __version__
from alds.bootstrap.application import create_app
from alds.config.constants import PORT_SCAN_LIMIT
from alds.config.settings import Settings


def _is_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # 与两个服务的监听方式一致，快速重启时不把 TIME_WAIT 误判为占用。
        if os.name == "posix":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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


def _health(host: str, port: int, timeout: float = 0.6) -> dict[str, object] | None:
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request("GET", "/api/v1/health")
        response = connection.getresponse()
        if response.status != 200:
            return None
        data = json.loads(response.read().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None
    finally:
        connection.close()


def _existing_instance(host: str, port: int) -> str | None:
    data = _health(host, port)
    if data and data.get("status") == "ok" and data.get("version") == __version__:
        return f"http://{host}:{port}/"
    return None


def _open_when_ready(host: str, port: int, url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _health(host, port):
            webbrowser.open(url)
            return
        time.sleep(0.2)


def launch_workbench(
    open_browser: bool = True,
    host: str | None = None,
    port: int | None = None,
    *,
    factory: Callable[[Settings], FastAPI] = create_app,
    default_vite_port: int = 5173,
) -> None:
    settings = Settings.from_env(default_vite_port=default_vite_port)
    host = host or settings.host
    port = port or settings.port

    existing = _existing_instance(host, port)
    if existing:
        print(f"ALDS 已在运行：{existing}")
        if open_browser:
            webbrowser.open(existing)
        return

    port = find_available_port(host, port)
    url = f"http://{host}:{port}/"
    runtime_settings = replace(settings, host=host, port=port)
    if open_browser:
        threading.Thread(target=_open_when_ready, args=(host, port, url), daemon=True).start()

    print(f"ALDS 启动中：{url}")
    print("提示：退出后当次订单与模拟结果将被清除。")
    app = factory(runtime_settings)
    config = uvicorn.Config(app, host=host, port=port, log_config=None)
    server = uvicorn.Server(config)
    app.state.shutdown_hook = lambda: setattr(server, "should_exit", True)
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        print("ALDS 已退出；当次订单与模拟结果已清除。")


def main(
    *, factory: Callable[[Settings], FastAPI] = create_app, default_vite_port: int = 5173
) -> None:
    parser = argparse.ArgumentParser(description="ALDS 临床冷链箱型智能推荐工作台")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--host", default=None, help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=None, help="监听端口，默认 18765")
    args = parser.parse_args()
    launch_workbench(
        open_browser=not args.no_browser,
        host=args.host,
        port=args.port,
        factory=factory,
        default_vite_port=default_vite_port,
    )


if __name__ == "__main__":
    main()
