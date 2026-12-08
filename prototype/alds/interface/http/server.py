"""线程化本地 HTTP 服务器。"""
from __future__ import annotations

from http.server import ThreadingHTTPServer


class Server(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


__all__ = ["Server"]
