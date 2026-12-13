"""SQLite 在线备份与恢复。"""

from __future__ import annotations

import argparse
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from alds.bootstrap.runtime_paths import RuntimePaths


def backup_database(source: Path, backup_dir: Path, keep: int = 14) -> Path:
    if not source.exists():
        raise FileNotFoundError(f"数据库不存在：{source}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = backup_dir / f"alds-{stamp}.db"
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    _prune(backup_dir, keep)
    return target


def restore_database(backup: Path, target: Path) -> Path:
    if not backup.exists():
        raise FileNotFoundError(f"备份不存在：{backup}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(backup) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    return target


def _prune(backup_dir: Path, keep: int) -> None:
    files = sorted(backup_dir.glob("alds-*.db"))
    for old in files[:-keep] if keep > 0 else files:
        old.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="ALDS 本地数据库备份/恢复")
    parser.add_argument("--restore", type=Path, default=None, help="从指定备份文件恢复")
    args = parser.parse_args()

    paths = RuntimePaths.resolve()
    paths.ensure()
    if args.restore is not None:
        print(restore_database(args.restore, paths.database_path))
    else:
        print(backup_database(paths.database_path, paths.backup_dir))
