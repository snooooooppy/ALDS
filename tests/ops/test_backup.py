from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.config.runtime_paths import RuntimePaths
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


def test_invalid_database_does_not_publish_or_prune(tmp_path: Path) -> None:
    import pytest

    source = tmp_path / "broken.db"
    source.write_bytes(b"invalid database" * 20)
    backups = tmp_path / "backups"
    backups.mkdir()
    old = backups / "alds-valid.db"
    old.touch()
    with pytest.raises(sqlite3.DatabaseError):
        backup_database(source, backups, keep=1)
    assert list(backups.iterdir()) == [old]
    with pytest.raises(ValueError):
        backup_database(source, backups, keep=0)


def test_clinical_backup_reopens_in_fresh_application(client: TestClient, tmp_path: Path) -> None:
    """Restore a live clinical database outside its source directory and restart the app."""
    settings = client.app.state.settings
    url = "/api/v1/preferences"
    saved = client.put(url, json={"hidden_order_columns": ["药物名称"]}).raise_for_status().json()
    initial = client.get("/api/v1/master").raise_for_status().json()
    initial["settings"]["alpha"] = "0.83"
    initial["data"]["pv"][0]["name"] = "合成备份样本"
    master = client.put("/api/v1/master", json=initial).raise_for_status().json()
    logs = client.get("/api/v1/master/logs").raise_for_status().json()
    assert logs["total"] > 0 and master["revision"] != initial["revision"]
    backup = backup_database(settings.paths.database_path, tmp_path / "off-volume")
    client.put(url, json={"hidden_order_columns": []}).raise_for_status()

    paths = RuntimePaths.resolve(tmp_path / "restored")
    restore_database(backup, paths.database_path)
    with TestClient(create_app(replace(settings, paths=paths)), base_url="http://127.0.0.1") as app:
        assert app.get(url).raise_for_status().json() == saved
        restored = app.get("/api/v1/master").raise_for_status().json()
        for key in ("revision", "data", "settings"):
            assert restored[key] == master[key]
        assert app.get("/api/v1/master/logs").raise_for_status().json() == logs
        assert restored["workspace"] != master["workspace"]
        stale = app.put(
            url,
            json={"hidden_order_columns": []},
            headers={"X-ALDS-Token": client.headers["X-ALDS-Token"]},
        )
        assert stale.status_code == 403
    assert client.get(url).raise_for_status().json() != saved
