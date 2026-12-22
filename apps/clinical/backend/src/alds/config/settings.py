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
    vite_port: int = 5173

    @staticmethod
    def env_file() -> Path:
        root = config_root()
        frozen = bool(getattr(sys, "frozen", False))
        cwd_env = Path.cwd() / ".env"
        return root / ".env" if frozen or not cwd_env.is_file() else cwd_env

    @classmethod
    def from_env(cls, *, default_vite_port: int = 5173) -> Settings:
        env_file = cls.env_file()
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
        return cls(
            host=setting("ALDS_HOST", DEFAULT_HOST),
            port=int(setting("ALDS_PORT", str(DEFAULT_PORT))),
            log_level=setting("ALDS_LOG_LEVEL", "INFO").upper(),
            paths=RuntimePaths.resolve(data_path),
            vite_port=int(setting("ALDS_VITE_PORT", str(default_vite_port))),
        )
