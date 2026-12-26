"""应用装配：中间件、异常处理、路由注册与静态托管。"""

from __future__ import annotations

import ipaddress
import os
import secrets
import sys
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from alds import __version__
from alds.adapters.persistence.accounts import Accounts
from alds.adapters.persistence.calculations import Calculations
from alds.adapters.persistence.collaboration import Journal, Write, write_context
from alds.adapters.persistence.db import Database, check_server_database
from alds.adapters.persistence.plans import Plans
from alds.adapters.persistence.repositories import DatasetRepository, PreferencesRepository
from alds.api.exception_handlers import register_exception_handlers
from alds.api.router import router as api_router
from alds.application.initial_data import load_initial_master_data
from alds.application.preferences import PreferencesService
from alds.bootstrap.workspace import PersonalWorkspaces, Workspaces
from alds.config.constants import API_PREFIX, APP_DISPLAY_NAME
from alds.config.runtime_paths import resource_root
from alds.config.settings import Settings
from alds.infrastructure.logging.setup import configure_logging
from alds.ops.governance import Governance, disk
from alds.shared.errors import AppError

_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def _error(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"code": code, "message": message, "details": [], "request_id": ""},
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


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_env()
    server = os.getenv("ALDS_SERVER") == "1"
    public_port = os.getenv("ALDS_PUBLIC_PORT", "8501")
    public_host = os.getenv("ALDS_PUBLIC_HOST", os.getenv("ALDS_SERVER_IP", "alds.local")).lower()
    dev_origins = {f"http://{host}:{app_settings.vite_port}" for host in _ALLOWED_HOSTS}
    public_scheme = os.getenv("ALDS_PUBLIC_SCHEME", "http") if server else "http"
    if public_scheme not in {"http", "https"}:
        raise ValueError("ALDS_PUBLIC_SCHEME 必须为 http 或 https")
    authorities = {f"{public_host}:{public_port}"}
    login_mode = os.getenv("ALDS_REQUIRE_LOGIN", "0")
    enabled = login_mode != "0"
    if enabled and (
        not server or {"1": "https", "http-test": "http"}.get(login_mode) != public_scheme
    ):
        raise ValueError("个人账号须使用 HTTPS，受控内网 HTTP 测试须显式设置 http-test")
    if login_mode == "http-test":
        address = ipaddress.IPv4Address(public_host)
        if not any(
            address in ipaddress.IPv4Network(net)
            for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")
        ):
            raise ValueError("HTTP 测试账号仅允许内网 IPv4 或回环地址")
    if public_scheme == "http" and not enabled:
        authorities.update(f"{host}:{public_port}" for host in _ALLOWED_HOSTS)
    if server:
        check_server_database(app_settings.paths.database_path)
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    database = Database(app_settings.paths.database_path, app_settings.paths.backup_dir)
    database.initialize()

    accounts = Accounts(database.path, secure=public_scheme == "https")
    accounts.initialize(enabled, database.backup_dir)
    if enabled:
        accounts.bootstrap_admin()
    dataset_repository = DatasetRepository(database.session_factory)
    load_initial_master_data(dataset_repository)
    if enabled:
        journal = Journal(database)
        dataset_repository.enable_collaboration(journal)
        calculations = Calculations(journal)
        calculations.initialize()
        Plans(journal).initialize()
        governance = Governance(journal)
        governance.initialize()
        journal.initialize_tasks()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            _app.state.personal.close()
            _app.state.workspaces.close()
            database.close()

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
    app.state.database = database
    app.state.governance = governance if enabled else None
    app.state.calculations = calculations if enabled else None
    app.state.journal = dataset_repository.journal
    app.state.accounts = accounts if enabled else None
    app.state.personal = PersonalWorkspaces(dataset_repository)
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
        leases = ExitStack()
        request.state.leases = leases
        try:
            return await guarded(request, call_next)
        finally:
            if request.state.user:
                await run_in_threadpool(leases.close)

    async def guarded(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.user = None
        request.state.workspaces = app.state.workspaces
        request.state.preferences = app.state.preferences_service
        request.state.csrf = app.state.session_token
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

        path = request.url.path
        public_auth = request.method == "POST" and path in {
            f"{API_PREFIX}/session/login",
            f"{API_PREFIX}/session/register",
        }
        if (
            app.state.accounts
            and path.startswith(API_PREFIX)
            and path.rstrip("/") != f"{API_PREFIX}/health"
            and not public_auth
        ):
            user = await run_in_threadpool(
                accounts.resolve, request.cookies.get(accounts.cookie, "")
            )
            if user is None:
                return _error("LOGIN_REQUIRED", "请登录临床工作台", 401)
            request.state.user = user
            request.state.csrf = user.csrf
            batch = request.headers.get("X-ALDS-Batch", "")
            if path.startswith(f"{API_PREFIX}/session") or path == f"{API_PREFIX}/batches":
                batch = ""
            demo = request.headers.get("X-ALDS-Sample", "")
            if len(demo) > 128:
                return _error("INVALID_SAMPLE", "示例标识无效", 400)
            try:
                request.state.workspaces = await run_in_threadpool(
                    request.state.leases.enter_context,
                    app.state.personal.lease(user.user_id, batch, demo),
                )
            except AppError as exc:
                return _error(exc.code, exc.message, exc.status_code)
            request.state.preferences = PreferencesService(
                PreferencesRepository(database.session_factory, user.user_id)
            )
        request.state.workspace = request.state.workspaces.current
        if (
            request.state.user
            and request.headers.get("X-ALDS-Sample")
            and request.state.workspace is request.state.workspaces.original
            and not path.startswith(f"{API_PREFIX}/session")
            and path != f"{API_PREFIX}/orders/sample"
        ):
            return _error("SAMPLE_ENDED", "示例已结束，请重新载入示例", 409)
        if public_auth:
            if (
                not app.state.accounts
                or request.headers.get("origin") != f"{public_scheme}://{public_host}:{public_port}"
            ):
                return _error("INVALID_ORIGIN", "登录入口未启用或来源不合法", 403)
        elif path.startswith(API_PREFIX) and (
            request.method not in _SAFE_METHODS
            or (request.state.user and "X-ALDS-Token" in request.headers)
        ):
            token = request.headers.get("X-ALDS-Token", "")
            if (
                not token.isascii()
                or not token
                or not secrets.compare_digest(token, request.state.csrf)
            ):
                return _error(
                    "SESSION_CHANGED" if app.state.accounts else "INVALID_SESSION_TOKEN",
                    "登录会话已变化，请刷新",
                    403,
                )
            origin = request.headers.get("origin")
            allowed = {f"{public_scheme}://{host_header}"}
            if not server:
                allowed.add(f"https://{host_header}")
            if not production and not server:
                allowed.update(dev_origins)
            if (
                origin or request.state.user and request.method not in _SAFE_METHODS
            ) and origin not in allowed:
                return _error("INVALID_ORIGIN", "请求来源不合法", 403)

        expected = request.headers.get("X-ALDS-Workspace")
        if request.state.user and expected and expected != request.state.workspace.workspace_id:
            return _error("WORKSPACE_CHANGED", "工作区已变化，请刷新后重试", 409)
        context = None
        if request.state.user and request.state.workspace is request.state.workspaces.original:
            route = path.removeprefix(API_PREFIX)
            heavy = (
                route in ("/orders/dimensions", "/orders", "/master", "/calculation-jobs")
                or route.startswith("/datasets/")
                or route.endswith(("/import", "/resume", "/publish"))
                or route.startswith("/drafts/")
                or "/batches/" in route
            )
            if request.method not in _SAFE_METHODS and heavy and disk(database.path)["critical"]:
                return _error(
                    "STORAGE_LOW", "磁盘空间不足，暂停新增大文件、测算与归档，请联系管理员", 507
                )
            context = Write(
                request.state.user.user_id,
                request.headers.get("X-ALDS-Master"),
                request.method + " " + path,
                request.state.workspace.orders.batch,
                request.headers.get("X-ALDS-Revision"),
                request.state.user.csrf,
                request.headers.get("X-ALDS-Editor", ""),
            )
        marker = write_context.set(context)
        try:
            response = await call_next(request)
        finally:
            write_context.reset(marker)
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
