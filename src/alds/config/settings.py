"""应用配置读取。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from alds.config.constants import DEFAULT_HOST, DEFAULT_PORT
from alds.config.runtime_paths import RuntimePaths


@dataclass(frozen=True, slots=True)
class Settings:
    host: str
    port: int
    log_level: str
    paths: RuntimePaths

    @classmethod
    def from_env(cls) -> Settings:
        directory = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path.cwd()
        values = dotenv_values(directory / ".env", interpolate=False)

        def setting(key: str, default: str) -> str:
            return os.environ.get(key, values.get(key) or default)

        data_dir = setting("ALDS_DATA_DIR", "")
        base = Path.cwd() if "ALDS_DATA_DIR" in os.environ else directory
        data_path = (base / Path(data_dir).expanduser()).resolve() if data_dir else None
        return cls(
            host=setting("ALDS_HOST", DEFAULT_HOST),
            port=int(setting("ALDS_PORT", str(DEFAULT_PORT))),
            log_level=setting("ALDS_LOG_LEVEL", "INFO").upper(),
            paths=RuntimePaths.resolve(data_path),
        )
