"""E2E 服务：临时数据库 + 管理员 + 内置前端，监听 8010。"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / ".e2e-state"

if STATE.exists():
    shutil.rmtree(STATE)
STATE.mkdir(parents=True)

os.environ["ALDS_DB_URL"] = f"sqlite:///{STATE / 'e2e.db'}"
os.environ["ALDS_DATASETS_DIR"] = str(STATE / "datasets")
os.environ["ALDS_COOKIE_SECURE"] = "0"

env = dict(os.environ)

subprocess.run(
    [sys.executable, "-m", "alembic", "upgrade", "head"],
    cwd=ROOT,
    env=env,
    check=True,
)
subprocess.run(
    [
        sys.executable,
        "-c",
        """
from sqlalchemy import select
from alds.adapters.persistence.db import get_session_factory
from alds.adapters.persistence.models import Account
from alds.application.accounts import create_account

with get_session_factory()() as session:
    if session.scalar(select(Account).where(Account.username == "e2e-admin")) is None:
        create_account(session, username="e2e-admin", password="e2e-password", role="admin")
        session.commit()
""",
    ],
    cwd=ROOT,
    env=env,
    check=True,
)

import uvicorn

uvicorn.run("alds.web.main:app", host="127.0.0.1", port=8010, log_level="warning")
