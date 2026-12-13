from __future__ import annotations

import sqlite3
from pathlib import Path

from alds.ops.backup import backup_database, restore_database


def test_backup_database_copies_rows(tmp_path: Path) -> None:
    source = tmp_path / "alds.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE t (x INTEGER)")
        connection.execute("INSERT INTO t VALUES (1)")

    target = backup_database(source, tmp_path / "backups", keep=2)

    assert target.exists()
    with sqlite3.connect(target) as connection:
        assert connection.execute("SELECT x FROM t").fetchone() == (1,)


def test_backup_prunes_old_files(tmp_path: Path) -> None:
    source = tmp_path / "alds.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE t (x INTEGER)")
    backups = tmp_path / "backups"
    backups.mkdir()

    created = [backup_database(source, backups, keep=1) for _ in range(3)]

    assert created[-1].exists()
    assert len(list(backups.glob("alds-*.db"))) == 1


def test_restore_database(tmp_path: Path) -> None:
    source = tmp_path / "alds.db"
    with sqlite3.connect(source) as connection:
        connection.execute("CREATE TABLE t (x INTEGER)")
        connection.execute("INSERT INTO t VALUES (7)")
    backup = backup_database(source, tmp_path / "backups")

    restored = restore_database(backup, tmp_path / "restored.db")

    with sqlite3.connect(restored) as connection:
        assert connection.execute("SELECT x FROM t").fetchone() == (7,)
