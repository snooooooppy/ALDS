"""运行期目录解析：数据库、备份、日志与临时目录。"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from alds.config.constants import APP_NAME


def _default_base_dir() -> Path:
    if sys.platform == "win32":
        root = os.environ.get("LOCALAPPDATA")
        if root:
            return Path(root) / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME.lower()
    return Path.home() / ".local" / "share" / APP_NAME.lower()


@dataclass(frozen=True, slots=True)
class RuntimePaths:
    base_dir: Path
    data_dir: Path
    backup_dir: Path
    log_dir: Path
    temp_dir: Path
    database_path: Path

    @classmethod
    def resolve(cls, base_dir: str | Path | None = None) -> RuntimePaths:
        raw = base_dir or os.environ.get("ALDS_DATA_DIR") or _default_base_dir()
        base = Path(raw).expanduser()
        return cls(
            base_dir=base,
            data_dir=base / "data",
            backup_dir=base / "backups",
            log_dir=base / "logs",
            temp_dir=base / "temp",
            database_path=base / "data" / "alds.db",
        )

    def ensure(self) -> None:
        for path in (self.base_dir, self.data_dir, self.backup_dir, self.log_dir, self.temp_dir):
            path.mkdir(parents=True, exist_ok=True)
