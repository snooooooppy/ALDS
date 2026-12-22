"""API 依赖。"""

from __future__ import annotations

from typing import cast

from fastapi import Request

from alds.application.datasets import DatasetService
from alds.application.orders import OrderSession
from alds.application.preferences import PreferencesService
from alds.application.simulations import SimulationService
from alds.shared.errors import AppError


def get_dataset_service(request: Request) -> DatasetService:
    expected = request.headers.get("X-ALDS-Workspace")
    if expected is not None and expected != request.state.workspace.workspace_id:
        raise AppError("WORKSPACE_CHANGED", "工作区已切换，请刷新后重试", 409)
    return cast(DatasetService, request.state.workspace.datasets)


def get_preferences_service(request: Request) -> PreferencesService:
    return cast(PreferencesService, request.state.preferences)


def get_order_session(request: Request) -> OrderSession:
    return cast(OrderSession, request.state.workspace.orders)


def get_simulation_service(request: Request) -> SimulationService:
    service = cast(SimulationService, request.state.workspace.simulations)
    sid = request.path_params.get("simulation_id")
    if (
        sid
        and "/simulations/" in request.url.path
        and request.state.user
        and request.state.workspace is request.state.workspaces.original
    ):
        request.state.leases.enter_context(service.pin(sid))
        service.reopen(
            request.app.state.calculations,
            request.state.user.user_id,
            request.state.workspace.orders.batch,
            sid,
        )
    return service


def require_maintenance(request: Request) -> None:
    user = request.state.user
    if user and not user.maintain and request.state.workspace is request.state.workspaces.original:
        raise AppError("MAINTENANCE_REQUIRED", "需要主数据维护权限", 403)


def get_maintenance_service(request: Request) -> DatasetService:
    require_maintenance(request)
    service = get_dataset_service(request)
    if (
        service.repository.journal
        and request.method != "GET"
        and "/datasets/" in request.url.path
        and request.headers.get("X-ALDS-Master") != service.repository.revision()
    ):
        raise AppError("STALE_DATA", "请先刷新主数据，核对版本后重试", 409)
    return service
