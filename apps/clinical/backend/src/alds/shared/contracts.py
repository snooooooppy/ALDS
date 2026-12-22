"""Shared import and API validation contracts."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
]
"""标识符一律按字符串处理，保留 SAP 编码、中心编号等前导零。"""


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OrderSummary(ApiModel):
    filename: str
    row_count: int = Field(ge=0)
    ticket_count: int = Field(ge=0)
    revision: int = Field(ge=0)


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
