"""用户偏好接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from alds.api.dependencies import get_preferences_service
from alds.api.schemas.preferences import Preferences, PreferencesResponse
from alds.application.preferences import PreferencesService

router = APIRouter()


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(
    service: PreferencesService = Depends(get_preferences_service),
) -> PreferencesResponse:
    return PreferencesResponse(
        preferences=Preferences(hidden_order_columns=service.get_hidden_columns())
    )


@router.put("/preferences", response_model=PreferencesResponse)
def put_preferences(
    payload: Preferences,
    service: PreferencesService = Depends(get_preferences_service),
) -> PreferencesResponse:
    hidden = service.update_hidden_columns(payload.hidden_order_columns)
    return PreferencesResponse(preferences=Preferences(hidden_order_columns=hidden))
