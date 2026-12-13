"""应用装配：中间件、异常处理、路由注册。"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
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
from alds.application.simulations import SimulationService, SimulationStore
from alds.config.constants import APP_DISPLAY_NAME
from alds.config.settings import Settings
from alds.infrastructure.logging.setup import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_env()
    app_settings.paths.ensure()
    configure_logging(app_settings.paths.log_dir, app_settings.log_level)

    database = Database(app_settings.paths.database_path, app_settings.paths.backup_dir)
    database.initialize()

    dataset_repository = DatasetRepository(database.session_factory)
    simulation_store = SimulationStore()
    order_session = OrderSession()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        database.close()

    app = FastAPI(title=APP_DISPLAY_NAME, version=__version__, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.database = database
    app.state.dataset_service = DatasetService(
        dataset_repository, DatasetCatalog(), on_change=simulation_store.expire_all
    )
    app.state.order_session = order_session
    app.state.simulation_service = SimulationService(
        simulation_store, dataset_repository, order_session
    )
    app.state.preferences_service = PreferencesService(
        PreferencesRepository(database.session_factory)
    )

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
