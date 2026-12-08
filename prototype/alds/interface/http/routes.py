"""HTTP 路由表：路径 → 应用服务函数（不含任何计价逻辑）。

``/api/template`` 与 ``/api/export`` 返回二进制，由 handler 特判处理。
"""
from __future__ import annotations

from alds.config import SERVER_VERSION
from alds.adapters import order_data as D
from alds.application.catalog import (
    clear_supplier,
    load_example,
    parse_order,
    preview,
    reset,
    state,
    upload,
    upload_batch,
)
from alds.application.diagnostics import sample_orders_50, selftest
from alds.application.orders import recalc_order, save_order
from alds.application.simulation import simulate


def _ping(_query):
    return {"status": "running", "version": SERVER_VERSION}


GET_ROUTES = {
    "/api/state": lambda q: state(),
    "/api/preview": lambda q: preview(
        q.get("kind", [""])[0], q.get("file", [None])[0], q.get("alpha", [None])[0]),
    "/api/sample_orders": lambda q: D.sample_orders(),
    "/api/sample_orders_50": lambda q: sample_orders_50(),
    "/api/ping": _ping,
}

POST_ROUTES = {
    "/api/parse_order": lambda b: parse_order(b["filename"], b["content_b64"]),
    "/api/upload": lambda b: upload(b["kind"], b["filename"], b["content_b64"]),
    "/api/upload_batch": lambda b: upload_batch(b["kind"], b["files"]),
    "/api/reset": lambda b: reset(b.get("kind")),
    "/api/simulate": lambda b: simulate(b),
    "/api/save_order": lambda b: save_order(b),
    "/api/recalc_order": lambda b: recalc_order(b),
    "/api/selftest": lambda b: selftest(),
    "/api/load_example": lambda b: load_example(),
    "/api/clear_supplier": lambda b: clear_supplier(b.get("supplier_id")),
}


def dispatch_get(path: str, query: dict):
    handler = GET_ROUTES.get(path)
    if handler is None:
        raise FileNotFoundError(path)
    return handler(query)


def dispatch_post(path: str, body: dict):
    handler = POST_ROUTES.get(path)
    if handler is None:
        raise FileNotFoundError(path)
    return handler(body)


__all__ = ["GET_ROUTES", "POST_ROUTES", "dispatch_get", "dispatch_post"]
