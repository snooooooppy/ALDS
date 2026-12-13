"""订单契约：35 列主契约与旧 34 列兼容说明。

字段名固定使用英文 snake_case；中文表头到英文键的映射由表格适配器负责。
"""

from __future__ import annotations

from pydantic import Field

from alds.api.schemas.common import ApiModel, Identifier


class OrderRow(ApiModel):
    """35 列订单行。数量必须为正整数，禁止静默截断。"""

    submitter: str = ""
    plan_id: Identifier
    center_id: Identifier
    logistics_review: str = ""
    center_sap: Identifier
    drug_name: Identifier
    drug_sap: Identifier
    zone_raw: Identifier
    unit: Identifier
    qty: int = Field(gt=0)
    package_batch: str = ""
    irt_order: str = ""
    arrival_time: str = ""
    special_requirement: str = ""
    hospital_city: Identifier
    hospital_name: Identifier
    hospital_address: str = ""
    receiver: str = ""
    receiver_phone: str = ""
    backup_receiver: str = ""
    backup_contact: str = ""
    attachment: str = ""
    serial_requirement: str = ""
    expiry_requirement: str = ""
    submit_time: str = ""
    update_time: str = ""
    creator: str = ""
    creator_dept: str = ""
    creator_dept_tree: str = ""
    creator_manager: str = ""
    creator_title: str = ""
    creator_email: str = ""
    updater: str = ""
    unique_value: str = ""
    parent_record: str = ""


class OrderImportRequest(ApiModel):
    rows: list[OrderRow] = Field(min_length=1)


class OrderImportResult(ApiModel):
    orders: list[OrderRow]
    imported: int = Field(ge=0)
    warnings: list[str] = Field(default_factory=list)


class OrderRowsUpdate(ApiModel):
    rows: list[OrderRow] = Field(min_length=1)


class OrderListResponse(ApiModel):
    rows: list[OrderRow]


class OrderPatch(ApiModel):
    """单票编辑意图；后端校验后生成新的权威状态。"""

    values: dict[str, str | int] = Field(min_length=1)
