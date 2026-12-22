"""应用配置读取。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from alds.config.constants import DEFAULT_HOST, DEFAULT_PORT
from alds.config.runtime_paths import RuntimePaths, config_root


@dataclass(frozen=True, slots=True)
class Settings:
    host: str
    port: int
    log_level: str
    paths: RuntimePaths
    commercial_port: int = 8501
    vite_port: int = 5183

    @classmethod
    def from_env(cls) -> Settings:
        root = config_root()
        frozen = bool(getattr(sys, "frozen", False))
        cwd_env = Path.cwd() / ".env"
        env_file = root / ".env" if frozen or not cwd_env.is_file() else cwd_env
        values = dotenv_values(env_file, interpolate=False)
        env_dir = env_file.parent

        def setting(key: str, default: str) -> str:
            return os.environ.get(key, values.get(key) or default)

        env_data_dir = os.environ.get("ALDS_DATA_DIR")
        file_data_dir = values.get("ALDS_DATA_DIR") or ""
        if env_data_dir:
            # 系统环境变量是显式调用，相对路径沿用当前目录语义。
            data_path = (Path.cwd() / Path(env_data_dir).expanduser()).resolve()
        elif file_data_dir:
            # .env 中的相对路径以 .env 所在目录为基准，与启动目录无关。
            data_path = (env_dir / Path(file_data_dir).expanduser()).resolve()
        else:
            data_path = None
        commercial_port = setting("ALDS_COMMERCIAL_PORT", "8501")
        return cls(
            host=setting("ALDS_HOST", DEFAULT_HOST),
            port=int(setting("ALDS_PORT", str(DEFAULT_PORT))),
            log_level=setting("ALDS_LOG_LEVEL", "INFO").upper(),
            paths=RuntimePaths.resolve(data_path),
            commercial_port=int(commercial_port) if commercial_port.isdecimal() else 0,
            vite_port=int(setting("ALDS_VITE_PORT", "5183")),
        )
