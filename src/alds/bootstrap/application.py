"""应用装配：中间件、异常处理、路由注册与静态托管。"""

from __future__ import annotations

import secrets
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from os import environ

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from alds import __version__
from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository, PreferencesRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.api.exception_handlers import register_exception_handlers
from alds.api.router import router as api_router
from alds.application.datasets import DatasetService
from alds.application.orders import OrderSession
from alds.application.preferences import PreferencesService
from alds.application.samples import SampleDataSeeder
from alds.application.simulations import SimulationService, SimulationStore
from alds.bootstrap.runtime_paths import resource_root
from alds.config.constants import API_PREFIX, APP_DISPLAY_NAME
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
    web_dist = resource_root() / "web" / "dist"
    index = web_dist / "index.html"
    if not index.is_file():
        return
    assets = web_dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="web-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (web_dist / full_path).resolve()
        if candidate.is_file() and web_dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_env()
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    database = Database(app_settings.paths.database_path, app_settings.paths.backup_dir)
    database.initialize()

    dataset_repository = DatasetRepository(database.session_factory)
    catalog = DatasetCatalog()
    if environ.get("ALDS_SKIP_SAMPLE_SEED") != "1":
        SampleDataSeeder(dataset_repository, catalog).seed_if_empty()
    simulation_store = SimulationStore()
    order_session = OrderSession()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        database.close()

    packaged = bool(getattr(sys, "frozen", False))
    app = FastAPI(
        title=APP_DISPLAY_NAME,
        version=__version__,
        lifespan=lifespan,
        docs_url=None if packaged else "/docs",
        redoc_url=None if packaged else "/redoc",
        openapi_url=None if packaged else "/openapi.json",
    )
    app.state.settings = app_settings
    app.state.database = database
    app.state.session_token = secrets.token_urlsafe(32)
    app.state.dataset_service = DatasetService(
        dataset_repository, catalog, on_change=simulation_store.expire_all
    )
    app.state.order_session = order_session
    app.state.simulation_service = SimulationService(
        simulation_store, dataset_repository, order_session
    )
    app.state.preferences_service = PreferencesService(
        PreferencesRepository(database.session_factory)
    )

    @app.middleware("http")
    async def local_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        host_header = request.headers.get("host", "")
        host = host_header.split(":", 1)[0].lower()
        if host not in _ALLOWED_HOSTS:
            return _error("INVALID_HOST", "仅允许通过本机回环地址访问", 400)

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
                *_DEV_ORIGINS,
            }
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
        if request.url.path.startswith(API_PREFIX):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_exception_handlers(app)
    app.include_router(api_router)
    _mount_web(app)
    return app
