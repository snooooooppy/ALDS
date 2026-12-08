"""CLI 启动：端口顺延、``/api/ping`` 自检、自动打开浏览器。"""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
import webbrowser

from alds.config import DEFAULT_PORT, PORT_ATTEMPTS, SERVER_VERSION
from alds.infra import paths
from alds.application.catalog import ensure_templates
from alds.interface.http.handler import Handler
from alds.interface.http.server import Server


def _probe(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r:
            j = json.loads(r.read())
            return j.get("ok") and j.get("data", {}).get("version") == SERVER_VERSION
    except Exception:
        return False


def main():
    paths.UPLOADS.mkdir(parents=True, exist_ok=True)
    ensure_templates()
    srv, port = None, DEFAULT_PORT
    for i in range(PORT_ATTEMPTS):
        cand = DEFAULT_PORT + i
        try:
            candidate = Server(("127.0.0.1", cand), Handler)
        except OSError:
            continue
        th = threading.Thread(target=candidate.serve_forever, daemon=True)
        th.start()
        if _probe(cand):
            srv, port = candidate, cand
            break
        candidate.shutdown()
        candidate.server_close()
    if srv is None:
        raise SystemExit("18765–18784 端口均不可用")
    url = f"http://127.0.0.1:{port}/"
    print("=" * 66)
    print("箱型推荐工作台 v6 · 本地离线服务")
    print(f"访问地址: {url}")
    print(f"上传目录: {paths.UPLOADS}\n模板目录: {paths.TEMPLATES}")
    print("停止服务: 在本窗口按 Ctrl+C")
    print("=" * 66, flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        srv.shutdown()
        srv.server_close()
    return 0


__all__ = ["main", "_probe"]
