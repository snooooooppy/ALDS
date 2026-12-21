"""应用装配：中间件、异常处理、路由注册与静态托管。"""

from __future__ import annotations

import os
import secrets
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from alds import __version__
from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository, PreferencesRepository
from alds.api.exception_handlers import register_exception_handlers
from alds.api.router import router as api_router
from alds.application.initial_data import load_initial_master_data
from alds.application.preferences import PreferencesService
from alds.bootstrap.commercial import CommercialService
from alds.bootstrap.workspace import Workspaces
from alds.config.constants import API_PREFIX, APP_DISPLAY_NAME
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings
from alds.infrastructure.logging.setup import configure_logging

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_ALLOWED_HOSTS = {"127.0.0.1", "localhost"}
_DEV_ORIGINS = {"http://127.0.0.1:5173", "http://localhost:5173"}


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "details": [], "request_id": ""},
    )


def _mount_web(app: FastAPI) -> None:
    @app.api_route("/commercial/", methods=["GET", "HEAD"], include_in_schema=False)
    def commercial_entry(request: Request) -> Response:
        service: CommercialService | None = app.state.commercial
        headers = {"Cache-Control": "no-store"}
        if service is None or not service.ready():
            return PlainTextResponse(
                "商业化服务暂不可用，请返回首页稍后重试。", status_code=503, headers=headers
            )
        if request.method == "HEAD":
            return Response(status_code=204, headers=headers)
        return RedirectResponse(
            f"http://127.0.0.1:{service.port}/", status_code=302, headers=headers
        )

    web_dist = resource_root() / "web" / "dist"
    index = web_dist / "index.html"
    if not index.is_file():
        return
    assets = web_dist / "assets"
    if assets.is_dir():
        static = GZipMiddleware(StaticFiles(directory=assets), minimum_size=1024, compresslevel=4)
        app.mount("/assets", static, name="web-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (web_dist / full_path).resolve()
        if candidate.is_file() and web_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(
    settings: Settings | None = None,
    *,
    start_commercial: Callable[[Settings], CommercialService | None] | None = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    allowed_hosts = _ALLOWED_HOSTS.copy()
    if public_ip := os.getenv("ALDS_SERVER_IP"):
        allowed_hosts.add(public_ip)
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    database = Database(app_settings.paths.database_path, app_settings.paths.backup_dir)
    database.initialize()

    dataset_repository = DatasetRepository(database.session_factory)
    load_initial_master_data(dataset_repository)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        commercial = start_commercial(app_settings) if start_commercial else None
        _app.state.commercial = commercial
        try:
            yield
        finally:
            _app.state.workspaces.close()
            database.close()
            if commercial is not None:
                commercial.stop()

    production = bool(getattr(sys, "frozen", False)) or os.getenv("ALDS_PRODUCTION") == "1"
    app = FastAPI(
        title=APP_DISPLAY_NAME,
        version=__version__,
        lifespan=lifespan,
        docs_url=None if production else "/docs",
        redoc_url=None if production else "/redoc",
        openapi_url=None if production else "/openapi.json",
    )
    app.state.settings = app_settings
    app.state.commercial = None
    app.state.database = database
    app.state.workspaces = Workspaces(dataset_repository)
    app.state.session_token = secrets.token_urlsafe(32)
    app.state.preferences_service = PreferencesService(
        PreferencesRepository(database.session_factory)
    )

    @app.middleware("http")
    async def local_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request.state.workspace = request.app.state.workspaces.current
        host_header = request.headers.get("host", "")
        host = host_header.split(":", 1)[0].lower()
        if host not in allowed_hosts:
            return _error("INVALID_HOST", "请求主机不在允许范围内", 400)

        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id

        if request.method not in _SAFE_METHODS and request.url.path.startswith(API_PREFIX):
            token = request.headers.get("X-ALDS-Token", "")
            if not token or not secrets.compare_digest(token, app.state.session_token):
                return _error("INVALID_SESSION_TOKEN", "会话令牌无效", 403)
            origin = request.headers.get("origin")
            allowed = {
                f"http://{host_header}",
                f"https://{host_header}",
            }
            if not production:
                allowed.update(_DEV_ORIGINS)
            if origin and origin not in allowed:
                return _error("INVALID_ORIGIN", "请求来源不合法", 403)

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'",
        )
        if request.url.path.startswith(API_PREFIX) or response.headers.get(
            "content-type", ""
        ).startswith("text/html"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_exception_handlers(app)
    app.include_router(api_router)
    _mount_web(app)
    return app
