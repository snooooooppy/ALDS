"""主数据契约。"""

from __future__ import annotations

from pydantic import Field

from alds.api.schemas.common import ApiModel
from alds.shared.contracts import OrderSummary
from alds.shared.dataset_kinds import DatasetKind

__all__ = [
    "DatasetKind",
    "DatasetPreview",
    "DatasetStatus",
    "DatasetStatusResponse",
    "ImportResult",
]


class DatasetStatus(ApiModel):
    kind: DatasetKind
    label: str
    columns: list[str]
    version: int = Field(ge=0)
    required: bool = False
    loaded: bool = False
    row_count: int = Field(default=0, ge=0)
    blocked_count: int = Field(default=0, ge=0)
    disabled_count: int = Field(default=0, ge=0)
    available_count: int = Field(default=0, ge=0)
    updated_at: str | None = None
    source: str | None = None


class DatasetStatusResponse(ApiModel):
    master_revision: str | None = None
    origins: list[str] = []
    box_count: int = 0
    sap_count: int = 0
    suppliers: list[str]
    order_summary: OrderSummary
    workspace_id: str
    temperatures: list[str]
    sample_mode: bool = False
    datasets: list[DatasetStatus]
    missing: list[DatasetKind]


class DatasetPreview(ApiModel):
    kind: DatasetKind
    version: int
    page_size: int
    columns: list[str]
    rows: list[list[str]]
    total: int = Field(ge=0)


class ImportResult(ApiModel):
    kind: DatasetKind
    imported: int = Field(ge=0)
    replaced: bool
    added_temperatures: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
