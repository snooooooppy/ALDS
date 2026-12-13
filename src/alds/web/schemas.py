"""API 请求/响应模型。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AccountCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=256)
    role: Literal["operator", "admin"] = "operator"


class AccountPatchRequest(BaseModel):
    status: Literal["active", "disabled"] | None = None
    password: str | None = Field(default=None, min_length=8, max_length=256)


class DatasetRowPatch(BaseModel):
    index: int = Field(ge=0)
    values: dict = Field(default_factory=dict)


class DatasetRowsRequest(BaseModel):
    expected_sha256: str | None = None
    patches: list[DatasetRowPatch] = Field(min_length=1)


class BatchCreateRequest(BaseModel):
    dataset_version_ids: dict[str, int | list[int]]
    alpha: str = Field(default="0.80")
    origin_city: str = Field(default="苏州", min_length=1)
    supplier_ids: list[str] = Field(default_factory=list)


class PreviewRequest(BaseModel):
    changes: dict = Field(default_factory=dict)


class SaveRequest(BaseModel):
    changes: dict = Field(default_factory=dict)
    expected_order_version: int = Field(ge=1)
    mutation_id: str | None = Field(default=None, max_length=64)
    reason: str | None = None


class BulkChangeItem(BaseModel):
    order_id: str = Field(min_length=1, max_length=256)
    expected_order_version: int = Field(ge=1)
    changes: dict = Field(default_factory=dict)


class BulkPreviewRequest(BaseModel):
    items: list[BulkChangeItem] = Field(min_length=1)


class BulkChangeRequest(BaseModel):
    items: list[BulkChangeItem] = Field(min_length=1)
    mutation_id: str = Field(min_length=1, max_length=64)
    reason: str | None = None


class ReleaseRequest(BaseModel):
    reason: str = Field(min_length=1)
    revision_no: int | None = None
    expected_revision_no: int | None = None


class ExportRequest(BaseModel):
    revision_no: int | None = None
    kind: Literal["result", "appointment"] = "result"


__all__ = [
    "AccountCreateRequest",
    "AccountPatchRequest",
    "BatchCreateRequest",
    "BulkChangeItem",
    "BulkChangeRequest",
    "BulkPreviewRequest",
    "DatasetRowPatch",
    "DatasetRowsRequest",
    "ExportRequest",
    "PreviewRequest",
    "ReleaseRequest",
    "SaveRequest",
]
