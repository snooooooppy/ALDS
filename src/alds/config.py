"""运行期配置：全部来自环境变量，带安全的默认值。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = ROOT / "state"
DATASETS_DIR = Path(os.environ.get("ALDS_DATASETS_DIR", STATE_DIR / "datasets"))
MAX_UPLOAD_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class Settings:
    db_url: str
    session_ttl_hours: int = 12
    cookie_secure: bool = True
    cookie_name: str = "alds_session"
    csrf_cookie_name: str = "alds_csrf"


def load_settings() -> Settings:
    db_url = os.environ.get("ALDS_DB_URL")
    if not db_url:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        db_url = f"sqlite:///{STATE_DIR / 'alds.db'}"
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    return Settings(
        db_url=db_url,
        session_ttl_hours=int(os.environ.get("ALDS_SESSION_TTL_HOURS", "12")),
        cookie_secure=os.environ.get("ALDS_COOKIE_SECURE", "1") != "0",
    )
