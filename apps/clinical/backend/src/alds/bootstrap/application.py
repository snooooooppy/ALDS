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
from alds.adapters.persistence.db import Database, check_server_database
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


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "details": [], "request_id": ""},
    )


def _mount_commercial(app: FastAPI) -> None:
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


def _mount_web(app: FastAPI) -> None:
    web_dist = resource_root() / "web" / "dist"
    index = web_dist / "index.html"
    if not index.is_file() and not (web_dist / "clinical/index.html").is_file():
        return
    for prefix in ("", "clinical/"):
        assets = web_dist / prefix / "assets"
        if assets.is_dir():
            static = GZipMiddleware(
                StaticFiles(directory=assets), minimum_size=1024, compresslevel=4
            )
            app.mount(f"/{prefix}assets", static)

    # Keep old clinical bookmarks valid without matching /api/ routes.
    async def redirect_bookmark(request: Request) -> Response:
        return RedirectResponse(request.url.replace(path=f"/clinical{request.url.path}"))

    for bookmark in (
        "master-data",
        "data-preparation",
        "order-verification",
        "simulation-settings",
        "simulation-results",
        "validation-export",
    ):
        app.add_api_route(f"/{bookmark}", redirect_bookmark, include_in_schema=False)

    @app.get("/", include_in_schema=False)
    @app.get("/index.html", include_in_schema=False)
    async def serve_portal() -> Response:
        if index.is_file():
            return FileResponse(index)
        raise HTTPException(status_code=404, detail="Not Found")

    @app.get("/clinical/{rest:path}", include_in_schema=False)
    async def serve_clinical(rest: str) -> Response:
        if rest.split("/", 1)[0] == "api":
            raise HTTPException(status_code=404, detail="Not Found")
        entry = web_dist / "clinical" / ("favicon.svg" if rest == "favicon.svg" else "index.html")
        if entry.is_file():
            return FileResponse(entry)
        raise HTTPException(status_code=404, detail="Not Found")


def create_app(
    settings: Settings | None = None,
    *,
    start_commercial: Callable[[Settings], CommercialService | None] | None = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    server = os.getenv("ALDS_SERVER") == "1"
    public_port = os.getenv("ALDS_PUBLIC_PORT", "8501")
    public_host = os.getenv("ALDS_PUBLIC_HOST", os.getenv("ALDS_SERVER_IP", "alds.local")).lower()
    dev_origins = {f"http://{host}:{app_settings.vite_port}" for host in _ALLOWED_HOSTS}
    authorities = {f"{host}:{public_port}" for host in (*_ALLOWED_HOSTS, public_host)}
    if server:
        check_server_database(app_settings.paths.database_path)
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    database = Database(app_settings.paths.database_path, app_settings.paths.backup_dir)
    database.initialize()

    dataset_repository = DatasetRepository(database.session_factory)
    load_initial_master_data(dataset_repository)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        commercial = start_commercial(app_settings) if start_commercial and not server else None
        _app.state.commercial = commercial
        try:
            yield
        finally:
            _app.state.workspaces.close()
            database.close()
            if commercial is not None:
                commercial.stop()

    production = (
        server or bool(getattr(sys, "frozen", False)) or os.getenv("ALDS_PRODUCTION") == "1"
    )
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
        if server:
            # The gateway passes Host unchanged. Only the container probe uses the internal port.
            probe = request.url.path == f"{API_PREFIX}/health" and host_header == "127.0.0.1:18765"
            if not probe and host_header.lower() not in authorities:
                return _error("INVALID_HOST", "访问地址未配置", 400)
            if request.url.path.rstrip("/") == f"{API_PREFIX}/shutdown":
                return _error("SERVER_MODE", "服务由容器管理", 403)
        elif host not in _ALLOWED_HOSTS:
            return _error("INVALID_HOST", "仅允许通过本机回环地址访问", 400)

        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id

        if request.method not in _SAFE_METHODS and request.url.path.startswith(API_PREFIX):
            token = request.headers.get("X-ALDS-Token", "")
            if not token or not secrets.compare_digest(token, app.state.session_token):
                return _error("INVALID_SESSION_TOKEN", "会话令牌无效", 403)
            origin = request.headers.get("origin")
            allowed = {f"http://{host_header}"}
            if not server:
                allowed.add(f"https://{host_header}")
            if not production and not server:
                allowed.update(dev_origins)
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
    if not server:
        _mount_commercial(app)
    _mount_web(app)
    return app
