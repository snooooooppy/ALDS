"""应用配置读取。"""

from __future__ import annotations

import os
from dataclasses import dataclass

from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.constants import DEFAULT_HOST, DEFAULT_PORT


@dataclass(frozen=True, slots=True)
class Settings:
    host: str
    port: int
    log_level: str
    paths: RuntimePaths

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            host=os.environ.get("ALDS_HOST", DEFAULT_HOST),
            port=int(os.environ.get("ALDS_PORT", DEFAULT_PORT)),
            log_level=os.environ.get("ALDS_LOG_LEVEL", "INFO").upper(),
            paths=RuntimePaths.resolve(),
        )
