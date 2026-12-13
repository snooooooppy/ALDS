"""订单契约：35 列。

字段名固定使用英文 snake_case；中文表头到英文键的映射由表格适配器负责。
"""

from __future__ import annotations

from pydantic import Field

from alds.shared.contracts import ApiModel
from alds.shared.contracts import OrderRow as OrderRow


class OrderImportRequest(ApiModel):
    rows: list[OrderRow] = Field(min_length=1)


class OrderImportResult(ApiModel):
    orders: list[OrderRow]
    imported: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)


class OrderRowsUpdate(ApiModel):
    revision: int | None = None
    rows: list[OrderRow] = Field(min_length=1)


class OrderListResponse(ApiModel):
    filename: str = ""
    revision: int = 0
    warnings: list[str] = Field(default_factory=list)
    rows: list[OrderRow]


class OrderPatch(ApiModel):
    """单票编辑意图；后端校验后生成新的权威状态。"""

    values: dict[str, str | int] = Field(min_length=1)
