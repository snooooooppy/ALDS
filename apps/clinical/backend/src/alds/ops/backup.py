"""SQLite 在线备份与恢复。"""

from __future__ import annotations

import argparse
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory

from alds.config.settings import Settings


def backup_database(source: Path, backup_dir: Path, keep: int = 14) -> Path:
    if not source.exists():
        raise FileNotFoundError(f"数据库不存在：{source}")
    if keep < 1:
        raise ValueError("至少保留一份备份")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"alds-{stamp}.db"
    with NamedTemporaryFile(dir=backup_dir, suffix=".tmp", delete=False) as tmp:
        pending = Path(tmp.name)
    try:
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(pending)) as dst:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode=DELETE")
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("备份完整性校验失败")
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)
    _prune(backup_dir, keep)
    return target


def restore_database(backup: Path, target: Path) -> Path:
    if not backup.exists():
        raise FileNotFoundError(f"备份不存在：{backup}")
    if target.exists() or any(
        Path(str(target) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
    ):
        raise FileExistsError("恢复目标须为空，请另选独立数据目录")
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as scratch:
        pending = Path(scratch) / "restored.db"
        with (
            closing(sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(pending)) as dst,
        ):
            src.backup(dst)
            # Restoring an older snapshot must not revive a revoked login.
            if dst.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='clinical_session'"
            ).fetchone():
                with dst:
                    dst.execute("DELETE FROM clinical_session")
                    if dst.execute("SELECT 1 FROM schema_meta WHERE key='tasks'").fetchone():
                        dst.execute("UPDATE order_batch SET editor=NULL, edit_until=NULL")
                    if dst.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='calculation_job'"
                    ).fetchone():
                        dst.execute("""UPDATE calculation_job SET status=CASE
                        WHEN status='cancelling'
                        THEN 'cancelled' ELSE 'interrupted' END,finished=unixepoch(),executor=NULL
                        WHERE status IN ('queued','running','cancelling')""")
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise sqlite3.DatabaseError("恢复完整性校验失败")
        target.hardlink_to(pending)
    return target


def _prune(backup_dir: Path, keep: int) -> None:
    files = sorted(backup_dir.glob("alds-*.db"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="ALDS 本地数据库备份/恢复")
    parser.add_argument("--restore", type=Path, default=None, help="从指定备份文件恢复")
    args = parser.parse_args()

    paths = Settings.from_env().paths
    paths.ensure()
    if args.restore is not None:
        print(restore_database(args.restore, paths.database_path))
    else:
        print(backup_database(paths.database_path, paths.backup_dir))
