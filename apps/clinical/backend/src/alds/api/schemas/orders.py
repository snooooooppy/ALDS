"""订单契约：35 列。

字段名固定使用英文 snake_case；中文表头到英文键的映射由表格适配器负责。
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from alds.shared.contracts import ApiModel, Identifier, OrderDraftRow
from alds.shared.contracts import OrderRow as OrderRow


class OrderImportRequest(ApiModel):
    rows: list[OrderRow] = Field(min_length=1)


class OrderImportResult(ApiModel):
    batch_id: str | None = None
    sheet: str = ""
    source_rows: list[int] = Field(default_factory=list)
    orders: list[OrderDraftRow]
    imported: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)


class OrderRowsUpdate(ApiModel):
    revision: int | None = None
    origin: Identifier | None = None
    suppliers: list[Identifier] | None = None
    rows: list[OrderDraftRow] = Field(min_length=1)


class DimensionItem(ApiModel):
    sap_code: str
    name: str
    temperature: str
    unit: str
    conflict: bool
    line_numbers: list[int]
    ticket_count: int
    known: bool
    temporary: bool
    length_mm: str
    width_mm: str
    height_mm: str


class OrderListResponse(ApiModel):
    number: str = ""
    product_version: int = 0
    dimension_items: list[DimensionItem] = Field(default_factory=list)
    filename: str = ""
    revision: int = 0
    warnings: list[str] = Field(default_factory=list)
    sheet: str = ""
    source_rows: list[int] = Field(default_factory=list)
    origin: str = "苏州"
    suppliers: list[str] = Field(default_factory=list)
    rows: list[OrderDraftRow]


class OrderPatch(ApiModel):
    """单票编辑意图；后端校验后生成新的权威状态。"""

    values: dict[str, str | int] = Field(min_length=1)


class DimensionInput(ApiModel):
    length_mm: str = Field(min_length=1, max_length=20)
    width_mm: str = Field(min_length=1, max_length=20)
    height_mm: str = Field(min_length=1, max_length=20)


class DimensionUpdate(ApiModel):
    revision: int = Field(ge=1)
    product_version: int = Field(ge=0)
    sap_code: Identifier
    action: Literal["temporary", "clear", "publish"]
    dimensions: DimensionInput | None = None
    name: str = Field(default="", max_length=256)
    temperature: str = Field(default="", max_length=128)
