"""SQLite 在线备份、校验与保留策略。"""

from __future__ import annotations

import argparse
import os
import sqlite3
import tarfile
from datetime import UTC, datetime
from pathlib import Path


def sqlite_path(db_url: str) -> Path:
    prefix = "sqlite:///"
    if not db_url.startswith(prefix):
        raise ValueError("仅支持 sqlite:/// 数据库备份")
    return Path(db_url[len(prefix) :])


def _check_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        result = connection.execute("PRAGMA integrity_check").fetchone()
    finally:
        connection.close()
    if not result or result[0] != "ok":
        raise RuntimeError(f"备份完整性校验失败：{result}")


def backup(
    db_url: str,
    out_dir: Path,
    *,
    retention: int = 14,
    datasets_dir: Path | None = None,
    stamp: str | None = None,
) -> Path:
    source = sqlite_path(db_url)
    if not source.exists():
        raise FileNotFoundError(f"数据库不存在：{source}")

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    target = out / f"alds-{stamp}.db"
    temp = out / f".alds-{stamp}.db.tmp"

    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(temp)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    _check_database(temp)
    temp.replace(target)

    if datasets_dir is not None and Path(datasets_dir).exists():
        with tarfile.open(out / f"datasets-{stamp}.tar.gz", "w:gz") as archive:
            archive.add(datasets_dir, arcname="datasets")

    prune(out, retention)
    return target


def prune(out_dir: Path, retention: int) -> None:
    backups = sorted(Path(out_dir).glob("alds-*.db"))
    for stale in backups[:-retention] if retention > 0 else backups:
        stamp = stale.stem.removeprefix("alds-")
        stale.unlink(missing_ok=True)
        (Path(out_dir) / f"datasets-{stamp}.tar.gz").unlink(missing_ok=True)


def verify(db_path: Path) -> dict:
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"备份文件不存在：{path}")
    connection = sqlite3.connect(path)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        tables = connection.execute(
            "select count(*) from sqlite_master where type='table'"
        ).fetchone()[0]
        revisions = 0
        try:
            revisions = connection.execute("select count(*) from revision").fetchone()[0]
        except sqlite3.OperationalError:
            revisions = 0
    finally:
        connection.close()
    return {"integrity": integrity, "tables": tables, "revisions": revisions}


def _default_db_url() -> str:
    value = os.environ.get("ALDS_DB_URL")
    if value:
        return value
    return f"sqlite:///{Path('state') / 'alds.db'}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="alds-backup", description="ALDS 备份工具")
    sub = parser.add_subparsers(dest="command", required=True)

    backup_parser = sub.add_parser("backup", help="在线备份数据库与数据集文件")
    backup_parser.add_argument("--db-url", default=_default_db_url())
    backup_parser.add_argument("--out", type=Path, required=True)
    backup_parser.add_argument("--retention", type=int, default=14)
    backup_parser.add_argument("--datasets", type=Path, default=None)

    verify_parser = sub.add_parser("verify", help="校验备份完整性")
    verify_parser.add_argument("--db", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "backup":
        target = backup(
            args.db_url,
            args.out,
            retention=args.retention,
            datasets_dir=args.datasets,
        )
        print(f"已备份：{target}")
        return 0

    if args.command == "verify":
        result = verify(args.db)
        print(
            f"integrity={result['integrity']} tables={result['tables']} "
            f"revisions={result['revisions']}"
        )
        return 0 if result["integrity"] == "ok" else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
