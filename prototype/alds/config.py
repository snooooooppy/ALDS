"""运行期常量（不涉及路径与 IO）。"""
from __future__ import annotations

SERVER_VERSION = 6
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

DEFAULT_PORT = 18765
PORT_ATTEMPTS = 20

__all__ = [
    "SERVER_VERSION",
    "MAX_UPLOAD_BYTES",
    "DEFAULT_PORT",
    "PORT_ATTEMPTS",
]
