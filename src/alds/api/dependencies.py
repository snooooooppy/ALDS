"""API 依赖。"""

from __future__ import annotations

from typing import cast

from fastapi import Request

from alds.application.datasets import DatasetService
from alds.application.preferences import PreferencesService


def get_request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def get_dataset_service(request: Request) -> DatasetService:
    return cast(DatasetService, request.app.state.dataset_service)


def get_preferences_service(request: Request) -> PreferencesService:
    return cast(PreferencesService, request.app.state.preferences_service)
