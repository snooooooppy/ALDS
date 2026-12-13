"""公共契约：金额、标识符、错误信封、健康检查。"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    WithJsonSchema,
)

from alds.shared.decimal_math import money_str, parse_money

Identifier = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=128),
]
"""标识符一律按字符串处理，保留 SAP 编码、中心编号等前导零。"""

MONEY_SERIALIZATION_PATTERN = r"^-?\d+\.\d{2}$"
MONEY_VALIDATION_PATTERN = r"^-?\d+(?:\.\d{1,2})?$"

Money = Annotated[
    Decimal,
    BeforeValidator(parse_money),
    PlainSerializer(money_str, return_type=str, when_used="json"),
    WithJsonSchema(
        {"type": "string", "pattern": MONEY_SERIALIZATION_PATTERN, "examples": ["123.45"]},
        mode="serialization",
    ),
    WithJsonSchema({"type": "string", "pattern": MONEY_VALIDATION_PATTERN}, mode="validation"),
]
"""金额在 API 上始终是十进制定点字符串，前端不参与金额运算。"""


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ErrorDetail(ApiModel):
    row: int | None = None
    field: str = ""
    value: Any = None


class ErrorResponse(ApiModel):
    code: str
    message: str
    details: list[ErrorDetail] = Field(default_factory=list)
    request_id: str = ""


class HealthResponse(ApiModel):
    status: str
    version: str


class SessionResponse(ApiModel):
    token: str


class ShutdownResponse(ApiModel):
    status: str
