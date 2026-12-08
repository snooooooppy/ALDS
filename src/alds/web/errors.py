"""统一 API 错误：业务错误码 + HTTP 状态。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ApiError(Exception):
    code: str
    message: str
    status: int = 422
    detail: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message


__all__ = ["ApiError"]
