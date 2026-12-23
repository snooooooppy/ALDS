"""The runtime seed is self-contained, including in the offline package."""

from pathlib import Path

from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository
from alds.application.initial_data import _read_initial_datasets, load_initial_master_data
from alds.domain.master import FIELDS, business_key


def test_initial_business_keys_and_settings():
    tables, zones, settings = _read_initial_datasets()
    assert {k: len(rows) for k, (_, rows) in tables.items()} == {
        "pv": 233,
        "geo": 108,
        "quotes": 24397,
    }
    assert settings == dict(alpha="0.9", mode="enforce_3d", rules={"products": {}, "boxes": []})
    assert len(zones) == 7 and zones[-1]["low"] == "-90"
    for kind, (_, rows) in tables.items():
        assert all(tuple(r) == tuple(FIELDS[kind]) for r in rows)
        assert len(set(business_key(kind, r) for r in rows)) == len(rows)
    assert all(r["enabled"] == "1" for r in tables["geo"][1])
    boxes = {business_key("geo", r) for r in tables["geo"][1]}
    missing = [
        business_key("geo", r) for r in tables["quotes"][1] if business_key("geo", r) not in boxes
    ]
    assert len(missing) == 3050 and len(set(missing)) == 20


def test_initial_data_does_not_reset_operator_edits(tmp_path: Path):
    db = Database(tmp_path / "state.db", tmp_path / "backups")
    db.initialize()
    try:
        repo = DatasetRepository(db.session_factory)
        load_initial_master_data(repo)
        geo = repo.latest("geo")
        row = dict(geo.rows[0], enabled="0")
        saved = repo.save("geo", "维护", geo.columns, [row])
        load_initial_master_data(repo)
        assert repo.latest("geo") == saved
    finally:
        db.close()
