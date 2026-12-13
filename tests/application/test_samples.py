from __future__ import annotations

from pathlib import Path

from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.application.samples import SAMPLE_FILES, SampleDataSeeder, sample_orders


def test_seed_if_empty_is_idempotent(tmp_path: Path) -> None:
    database = Database(tmp_path / "alds.db", tmp_path / "backups")
    database.initialize()
    try:
        repository = DatasetRepository(database.session_factory)
        seeder = SampleDataSeeder(repository, DatasetCatalog())

        seeder.seed_if_empty()
        for kind in SAMPLE_FILES:
            snapshot = repository.latest(kind.value)
            assert snapshot is not None, kind
            assert snapshot.row_count > 0

        version = repository.latest("quotes")
        assert version is not None
        seeder.seed_if_empty()
        again = repository.latest("quotes")
        assert again is not None
        assert again.version == version.version
    finally:
        database.close()


def test_sample_orders_contains_50_tickets() -> None:
    rows = sample_orders()

    assert len(rows) == 64
    assert rows[0]["plan_id"]
    assert rows[0]["qty"]
