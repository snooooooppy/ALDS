"""领域错误：可映射到 API 的业务错误码。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class DomainError(Exception):
    code: str
    message: str
    detail: dict = field(default_factory=dict)
    status: int = 422

    def __str__(self) -> str:
        return self.message


__all__ = ["DomainError"]
