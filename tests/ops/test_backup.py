import sqlite3
from pathlib import Path

import pytest

from alds.ops.backup import backup, prune, verify


def _make_db(path: Path) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.execute("create table sample (id integer primary key, name text)")
        connection.execute("insert into sample (name) values ('a'), ('b')")
        connection.execute("create table revision (revision_no integer)")
        connection.execute("insert into revision values (0)")
        connection.commit()
    finally:
        connection.close()


def test_backup_and_verify(tmp_path) -> None:
    db = tmp_path / "alds.db"
    _make_db(db)
    out = tmp_path / "backups"

    target = backup(f"sqlite:///{db}", out, stamp="20260101-000000")
    assert target.exists()
    result = verify(target)
    assert result["integrity"] == "ok"
    assert result["tables"] >= 2
    assert result["revisions"] == 1

    connection = sqlite3.connect(target)
    try:
        assert connection.execute("select count(*) from sample").fetchone()[0] == 2
    finally:
        connection.close()


def test_backup_includes_datasets_and_prunes(tmp_path) -> None:
    db = tmp_path / "alds.db"
    _make_db(db)
    datasets = tmp_path / "datasets"
    datasets.mkdir()
    (datasets / "quotes-abc.csv").write_text("x", encoding="utf-8")
    out = tmp_path / "backups"

    for stamp in ("20260101-000000", "20260102-000000", "20260103-000000"):
        backup(
            f"sqlite:///{db}",
            out,
            retention=2,
            datasets_dir=datasets,
            stamp=stamp,
        )

    assert (out / "alds-20260103-000000.db").exists()
    assert (out / "alds-20260102-000000.db").exists()
    assert not (out / "alds-20260101-000000.db").exists()
    assert not (out / "datasets-20260101-000000.tar.gz").exists()
    assert (out / "datasets-20260103-000000.tar.gz").exists()


def test_verify_rejects_missing(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        verify(tmp_path / "missing.db")


def test_prune_keeps_requested_count(tmp_path) -> None:
    for stamp in ("a", "b", "c"):
        (tmp_path / f"alds-{stamp}.db").write_text("", encoding="utf-8")
    prune(tmp_path, 2)
    assert sorted(path.name for path in tmp_path.glob("alds-*.db")) == [
        "alds-b.db",
        "alds-c.db",
    ]
