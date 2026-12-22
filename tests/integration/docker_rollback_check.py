"""Explicit offline rollback drill. Both images must already be loaded and distinctly tagged."""

import os
import subprocess
from uuid import uuid4

import pytest

_OLD = os.getenv("ALDS_ROLLBACK_IMAGE")
_NEW = "alds-clinical:offline-uat-p1"

_SETUP = """
import sqlite3, sys
from alds.bootstrap.application import create_app
from alds.config.settings import Settings
paths = Settings.from_env().paths
path = paths.database_path
"""

_RESTORE = """
paths.ensure()
assert not path.exists()
path.write_bytes(sys.stdin.buffer.read())
app=create_app()
"""

_VERIFY = """
with sqlite3.connect(path) as db:
    assert db.execute('PRAGMA quick_check').fetchall()==[('ok',)]
    assert db.execute('SELECT COUNT(*) FROM dataset_version').fetchone()[0] >= 3
    row = db.execute("SELECT value FROM preference WHERE key='preferences'").fetchone()
    assert row == ('{"hidden_order_columns":["plan_id"]}',)
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='clinical_account'").fetchone()
"""


def _run(image: str, script: str, data: bytes = b"", mode: str = "0") -> bytes:
    # Each run receives its own volume. Only synthetic database backups cross the boundary.
    volume = "alds-recovery-" + uuid4().hex
    subprocess.run(["docker", "volume", "create", volume], check=True)
    try:
        return subprocess.check_output(
            [
                "docker",
                "run",
                "-i",
                "--rm",
                "--network",
                "none",
                "--pull",
                "never",
                "--platform",
                "linux/amd64",
                "-v",
                volume + ":/var/lib/alds",
                "-e",
                "ALDS_DATA_DIR=/var/lib/alds",
                "-e",
                "ALDS_SERVER=1",
                "-e",
                "ALDS_PUBLIC_HOST=127.0.0.1",
                "-e",
                "ALDS_PUBLIC_SCHEME=http",
                "-e",
                "ALDS_REQUIRE_LOGIN=" + mode,
                image,
                "python",
                "-c",
                _SETUP + script,
            ],
            input=data,
            timeout=120,
        )
    finally:
        subprocess.run(["docker", "volume", "rm", volume], check=True)


@pytest.mark.skipif(not _OLD, reason="set ALDS_ROLLBACK_IMAGE to an isolated old image tag")
def test_old_image_recovery() -> None:
    assert _OLD and _OLD != _NEW
    original = _run(
        _OLD,
        """
from alds.ops.backup import backup_database
app=create_app()
with sqlite3.connect(path) as db:
    db.execute("INSERT OR REPLACE INTO preference VALUES('preferences',?)",
               ('{"hidden_order_columns":["plan_id"]}',))
"""
        + _VERIFY
        + """
sys.stdout.buffer.write(backup_database(path,paths.backup_dir).read_bytes())
""",
    )
    assert original.startswith(b"SQLite format 3")
    backup = _run(
        _NEW,
        _RESTORE
        + """
app.state.accounts.manage('create','operator','synthetic-only')
with sqlite3.connect(path) as db:
    assert db.execute("SELECT COUNT(*) FROM clinical_account").fetchone()==(1,)
    assert db.execute("SELECT COUNT(*) FROM preference WHERE key='preferences.1'").fetchone()==(1,)
before,=(paths.backup_dir/'before-accounts').glob('*.db')
sys.stdout.buffer.write(before.read_bytes())
""",
        original,
        "http-test",
    )
    assert backup.startswith(b"SQLite format 3")
    _run(_OLD, _RESTORE + _VERIFY, backup)
