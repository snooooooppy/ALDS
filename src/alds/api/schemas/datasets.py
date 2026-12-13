"""配套数据与基础字典契约。"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from alds.api.schemas.common import ApiModel


class DatasetKind(StrEnum):
    QUOTES = "quotes"
    GEO = "geo"
    PV = "pv"
    CAP = "cap"
    ZONES = "zones"
    REGION = "region"
    ALLOWED_BOXES = "allowed_boxes"
    VOLUME_MAP = "volume_map"
    PACKING = "packing"


class DatasetStatus(ApiModel):
    kind: DatasetKind
    label: str
    required: bool = False
    loaded: bool = False
    row_count: int = Field(default=0, ge=0)
    updated_at: str | None = None
    source: str | None = None


class DatasetStatusResponse(ApiModel):
    datasets: list[DatasetStatus]


class DatasetPreview(ApiModel):
    kind: DatasetKind
    columns: list[str]
    rows: list[list[str]]
    total: int = Field(ge=0)


class ImportResult(ApiModel):
    kind: DatasetKind
    imported: int = Field(ge=0)
    replaced: bool
    warnings: list[str] = Field(default_factory=list)
