"""导出契约。"""

from __future__ import annotations

from enum import StrEnum

from alds.api.schemas.common import ApiModel


class ExportKind(StrEnum):
    SIMULATION = "simulation"
    APPOINTMENT = "appointment"
    REMAINING = "remaining"
    ZIP = "zip"


class ExportRequest(ApiModel):
    kind: ExportKind
