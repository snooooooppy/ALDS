"""用户偏好契约。"""

from __future__ import annotations

from pydantic import Field

from alds.api.schemas.common import ApiModel, Identifier


class Preferences(ApiModel):
    hidden_order_columns: list[Identifier] = Field(default_factory=list)


class PreferencesResponse(ApiModel):
    preferences: Preferences
