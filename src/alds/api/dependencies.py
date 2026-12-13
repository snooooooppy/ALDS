"""API 依赖。"""

from __future__ import annotations

from typing import cast

from fastapi import Request

from alds.application.datasets import DatasetService
from alds.application.orders import OrderSession
from alds.application.preferences import PreferencesService
from alds.application.simulations import SimulationService


def get_request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def get_dataset_service(request: Request) -> DatasetService:
    return cast(DatasetService, request.app.state.dataset_service)


def get_preferences_service(request: Request) -> PreferencesService:
    return cast(PreferencesService, request.app.state.preferences_service)


def get_order_session(request: Request) -> OrderSession:
    return cast(OrderSession, request.app.state.order_session)


def get_simulation_service(request: Request) -> SimulationService:
    return cast(SimulationService, request.app.state.simulation_service)
