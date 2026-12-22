"""Append-only evidence for commercial workspaces, separate from shipment sources."""

import hashlib
import json
import secrets
import shutil
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import HTTPException

from .catalog import Catalog

LIVE_LIMIT = 1024**3
DISK_RESERVE = 1024**3


def ensure_space(db: sqlite3.Connection, path: Path, extra: int) -> None:
    used = db.execute(
        "SELECT page_count * page_size FROM pragma_page_count, pragma_page_size"
    ).fetchone()[0]
    if used + extra > LIVE_LIMIT or shutil.disk_usage(path.parent).free < DISK_RESERVE + extra:
        raise HTTPException(507, "商业化 OCR 存储空间不足，请联系管理员扩容或归档")


@contextmanager
def store(path: Path) -> Iterator[sqlite3.Connection]:
    if not path.is_file():
        raise HTTPException(410, "工作区不存在或已过期")
    with closing(sqlite3.connect(path.with_suffix(".ocr.sqlite3"), timeout=2)) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS uploads(sid TEXT PRIMARY KEY, pdf BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS versions(
          sid TEXT NOT NULL, version INTEGER NOT NULL, request TEXT NOT NULL,
          catalog INTEGER NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(sid,version), UNIQUE(sid,request)
        );
        """)
        yield db


def review_key(path: Path) -> bytes:
    # A live draft can be reopened after a container restart. Never persist workspace tokens.
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path.with_suffix(".ocr.sqlite3"))) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS signing(id INTEGER PRIMARY KEY, secret BLOB NOT NULL)"
        )
        db.execute("INSERT OR IGNORE INTO signing VALUES(1,?)", (secrets.token_bytes(32),))
        return bytes(db.execute("SELECT secret FROM signing WHERE id=1").fetchone()[0])


def verify_upload(db: sqlite3.Connection, sid: str) -> bytes:
    row = db.execute("SELECT pdf FROM uploads WHERE sid=?", (sid,)).fetchone()
    if row is None or hashlib.sha256(row[0]).hexdigest() != sid:
        raise HTTPException(404, "找不到完整原文件")
    return bytes(row[0])


def stage(path: Path, data: bytes, *, live: bool = False) -> str:
    if not data.startswith(b"%PDF-") or len(data) > 12 * 1024**2:
        raise HTTPException(422, "仅支持 12 MB 以内的 PDF")
    sid = hashlib.sha256(data).hexdigest()
    with store(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM uploads WHERE sid=?", (sid,)).fetchone():
            if live:
                ensure_space(db, path, len(data))
            else:
                n, size = db.execute(
                    "SELECT COUNT(*),coalesce(sum(length(pdf)),0) FROM uploads"
                ).fetchone()
                if n >= 100 or size + len(data) > 64 * 1024**2:
                    raise HTTPException(413, "示例文件容量不足")
            db.execute("INSERT INTO uploads VALUES(?,?)", (sid, data))
    return sid


def staged(path: Path, sid: str) -> bytes:
    with store(path) as db:
        return verify_upload(db, sid)


def catalog(path: Path) -> tuple[int, Catalog]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        version, raw = db.execute(
            "SELECT version,data FROM catalog ORDER BY version DESC LIMIT 1"
        ).fetchone()
    return version, json.loads(raw)


def previous(path: Path, sid: str, request: str = "", version: int | None = None) -> dict | None:
    with store(path) as db:
        sql = "SELECT version,payload FROM versions WHERE sid=?"
        args: list[str | int] = [sid]
        if version is not None:
            sql += " AND version=?"
            args.append(version)
        elif request:
            sql += " AND request=?"
            args.append(request)
        row = db.execute(sql + " ORDER BY version DESC LIMIT 1", args).fetchone()
    if not row:
        return None
    return dict(version=row[0], **json.loads(row[1]))


def append(path: Path, sid: str, request: str, payload: dict, *, live: bool = False) -> int:
    raw = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    with store(path) as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT count(*) FROM versions WHERE sid=?", (sid,)).fetchone()[0] >= 100:
            raise ValueError("Version limit")
        if live:
            ensure_space(db, path, len(raw.encode()))
        else:
            size = db.execute(
                "SELECT coalesce(sum(length(cast(payload as blob))),0) FROM versions"
            ).fetchone()[0]
            if size + len(raw.encode()) > 64 * 1024**2:
                raise ValueError("Preview storage full")
        version = db.execute(
            "SELECT coalesce(max(version),0)+1 FROM versions WHERE sid=?", (sid,)
        ).fetchone()[0]
        db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?)",
            (sid, version, request, payload["catalog_version"], raw),
        )
    return version
