"""SQLite 引擎、结构初始化与升级前自动备份。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from alds.adapters.persistence.models import Base, SchemaMeta
from alds.config.constants import SCHEMA_VERSION
from alds.ops.backup import backup_database


def _read_schema_version(path: Path) -> int | None:
    if not path.exists() or path.stat().st_size == 0:
        return None
    connection = sqlite3.connect(path)
    try:
        has_meta = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
        ).fetchone()
        if not has_meta:
            return None
        row = connection.execute(
            "SELECT value FROM schema_meta WHERE key='schema_version'"
        ).fetchone()
        return int(row[0]) if row else None
    finally:
        connection.close()


def check_server_database(path: Path) -> None:
    """Reject incompatible volumes before any schema creation or master-data seeding."""
    from alds.adapters.persistence.repositories import MASTER_BASELINE

    if not path.exists():
        if path.parent.exists():
            raise RuntimeError("数据目录已存在但缺少临床数据库，请检查挂载或恢复备份")
        return
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        if conn.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise RuntimeError("临床数据库完整性检查未通过")
        metadata = dict(conn.execute("SELECT key, value FROM schema_meta"))
        if (metadata.get("schema_version"), metadata.get("master_data_initialized")) != (
            str(SCHEMA_VERSION),
            MASTER_BASELINE,
        ):
            raise RuntimeError("临床数据库版本不兼容，请使用独立新卷或先完成数据迁移")
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not set(Base.metadata.tables).issubset(tables):
            raise RuntimeError("临床数据库缺少业务表，请检查备份")


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


class Database:
    def __init__(self, path: Path, backup_dir: Path) -> None:
        self.path = path
        self.backup_dir = backup_dir
        self.engine = create_engine(f"sqlite+pysqlite:///{path}", future=True)
        _configure_sqlite(self.engine)
        self.session_factory: sessionmaker[Session] = sessionmaker(
            bind=self.engine, expire_on_commit=False
        )

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existing = _read_schema_version(self.path)
        if self.path.exists() and self.path.stat().st_size > 0 and existing != SCHEMA_VERSION:
            backup_database(self.path, self.backup_dir)

        Base.metadata.create_all(self.engine)
        with self.session_factory() as session, session.begin():
            meta = session.get(SchemaMeta, "schema_version")
            if meta is None:
                session.add(SchemaMeta(key="schema_version", value=str(SCHEMA_VERSION)))
            else:
                meta.value = str(SCHEMA_VERSION)

    def close(self) -> None:
        self.engine.dispose()
