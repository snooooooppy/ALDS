"""Daily clinical backup, verified replication and retention. Times are China business days."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import signal
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event

from alds.adapters.persistence.collaboration import Journal
from alds.adapters.persistence.db import Database
from alds.config.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from alds.ops.backup import backup_database, restore_database
from alds.ops.governance import DAY, Governance, disk, setting

ZONE = timezone(timedelta(hours=8))
CONFIG = (
    "ALDS_REQUIRE_LOGIN",
    "ALDS_PUBLIC_HOST",
    "ALDS_PUBLIC_PORT",
    "ALDS_PUBLIC_SCHEME",
    "ALDS_STOP_MIB",
    "ALDS_WARN_MIB",
    "ALDS_REMIND_DAYS",
    "ALDS_FAILED_DAYS",
    "ALDS_ENDED_DAYS",
    "ALDS_REPORT_DAYS",
    "ALDS_LOG_DAYS",
    "ALDS_BACKUP_DAYS",
    "ALDS_BACKUP_HOUR",
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate(path: Path) -> None:
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        if (
            db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("备份完整性校验失败")
        for sid, raw in db.execute("SELECT sid,summary FROM shipment_report WHERE expired IS NULL"):
            expected = set(json.loads(raw).get("files", ["simulation", "appointment"]))
            actual = {
                kind for (kind,) in db.execute("SELECT kind FROM report_file WHERE sid=?", (sid,))
            }
            if not {"simulation", "appointment"} <= expected or actual != expected:
                raise ValueError("备份缺少报表原件")
        for kind, checksum, data in db.execute("SELECT kind,checksum,content FROM report_file"):
            if (
                kind not in ("simulation", "appointment", "remaining")
                or hashlib.sha256(data).hexdigest() != checksum
            ):
                raise ValueError("报表原件校验失败")


def verify(folder: Path) -> None:
    manifest = json.loads((folder / "manifest.json").read_text())
    if folder.name.startswith("alds-") and folder.name != "alds-" + manifest["day"]:
        raise ValueError("备份日期与目录不匹配")
    for name in ("alds.db", "config.json"):
        if (folder / name).is_symlink() or digest(folder / name) != manifest["sha256"][name]:
            raise ValueError("备份文件校验失败")
    config = json.loads((folder / "config.json").read_text())
    if not isinstance(config, dict) or not set(CONFIG).issubset(config):
        raise ValueError("备份配置不完整")
    validate(folder / "alds.db")


def build(path: Path, folder: Path, day: str, source: Path | None = None) -> None:
    if folder.is_symlink():
        raise ValueError("备份目录不能是符号链接")
    if folder.exists():
        verify(folder)
        if source and digest(source / "manifest.json") != digest(folder / "manifest.json"):
            raise ValueError("同日异地备份与本地副本不同")
        return
    folder.parent.mkdir(parents=True, exist_ok=True)
    size = path.stat().st_size
    if shutil.disk_usage(folder.parent).free < size + setting("STOP_MIB", 1024) * 1024**2:
        raise OSError("备份目录空间不足")
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".pending-") as scratch:
        stage = Path(scratch)
        if source:
            for name in ("alds.db", "config.json", "manifest.json"):
                shutil.copyfile(source / name, stage / name)
        else:
            backup_database(path, stage).rename(stage / "alds.db")
            config = {k: os.getenv(k) for k in CONFIG}
            (stage / "config.json").write_text(json.dumps(config, sort_keys=True))
            checks = {name: digest(stage / name) for name in ("alds.db", "config.json")}
            (stage / "manifest.json").write_text(json.dumps(dict(day=day, sha256=checks)))
        verify(stage)
        stage.rename(folder)


def rotate(root: Path) -> None:
    folders = sorted(
        p
        for p in root.glob("alds-????-??-??")
        if p.is_dir()
        and not p.is_symlink()
        and (p / "manifest.json").is_file()
        and (p / "alds.db").is_file()
    )
    for old in folders[: -setting("BACKUP_DAYS", 14)]:
        # Do not delete unrelated files even when the operator shares this mount.
        if {p.name for p in old.iterdir()} == {"manifest.json", "config.json", "alds.db"}:
            verify(old)
            shutil.rmtree(old)


def daily(paths: RuntimePaths, at: datetime, replica: Path | None = None) -> None:
    day = at.astimezone(ZONE).date().isoformat()
    local = paths.backup_dir / "daily"
    target = local / ("alds-" + day)
    if not paths.database_path.is_file():
        raise FileNotFoundError("临床数据库不存在，请核对挂载")
    database = Database(paths.database_path, paths.backup_dir)
    try:
        store = Governance(Journal(database))
        with store.connect() as db:
            if db.execute("SELECT 1 FROM maintenance_run WHERE day=?", (day,)).fetchone():
                return
        build(paths.database_path, target, day)
        if replica:
            if not replica.is_dir() or replica.resolve() == local.resolve():
                raise ValueError("请核对独立备份挂载")
            build(target / "alds.db", replica / target.name, day, target)
        if disk(paths.database_path)["critical"]:
            raise OSError("业务卷空间不足，暂缓清理")
        rotate(local)
        if replica:
            rotate(replica)
        cutoff = at.timestamp() - DAY * setting("LOG_DAYS", 30)
        for file in paths.log_dir.glob("alds.log.*"):
            if file.is_file() and not file.is_symlink() and file.stat().st_mtime < cutoff:
                file.unlink()
        store.cleanup(day, replica is not None, int(at.timestamp()))
    finally:
        database.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    paths = Settings.from_env().paths
    if args.verify:
        verify(args.verify)
        return
    if args.restore:
        verify(args.restore)
        restore_database(args.restore / "alds.db", paths.database_path)
        return
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    if os.getenv("ALDS_REQUIRE_LOGIN") not in ("1", "http-test"):
        if args.once:
            raise ValueError("仅适用于临床个人账号库")
        stop.wait()
        return
    replica = os.getenv("ALDS_REPLICA_DIR")
    hour = int(os.getenv("ALDS_BACKUP_HOUR", "2"))
    if not 0 <= hour <= 23:
        raise ValueError("备份小时必须在 0 至 23 之间")
    while not stop.is_set():
        at = datetime.now(ZONE)
        if at.hour >= hour or args.once:
            try:
                daily(paths, at, Path(replica) if replica else None)
            except Exception:
                if args.once:
                    raise
                logging.exception("临床备份或保留期检查失败，稍后重试")
        if args.once:
            return
        stop.wait(300)


if __name__ == "__main__":
    main()
