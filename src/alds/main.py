"""ASGI 入口：``uvicorn alds.main:app``。"""

from __future__ import annotations

from alds.bootstrap.application import create_app

app = create_app()
