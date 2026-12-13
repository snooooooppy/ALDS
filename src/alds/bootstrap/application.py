"""应用装配：中间件、异常处理、路由注册。"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from starlette.responses import Response

from alds import __version__
from alds.api.exception_handlers import register_exception_handlers
from alds.api.router import router as api_router
from alds.config.constants import APP_DISPLAY_NAME
from alds.config.settings import Settings
from alds.infrastructure.logging.setup import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_env()
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    app = FastAPI(title=APP_DISPLAY_NAME, version=__version__)
    app.state.settings = app_settings

    @app.middleware("http")
    async def add_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    register_exception_handlers(app)
    app.include_router(api_router)
    return app
