from __future__ import annotations

from pathlib import Path

from alds.adapters.persistence.db import Database
from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.application.samples import SAMPLE_FILES, load_sample_datasets, sample_orders


def test_sample_tables(tmp_path: Path) -> None:
    database = Database(tmp_path / "alds.db", tmp_path / "backups")
    database.initialize()
    try:
        repository = DatasetRepository(database.session_factory)
        load_sample_datasets(repository, DatasetCatalog())
        for kind in SAMPLE_FILES:
            snapshot = repository.latest(kind.value)
            assert snapshot is not None, kind
            assert snapshot.row_count > 0

    finally:
        database.close()


def test_sample_orders_contains_50_tickets() -> None:
    rows = sample_orders()

    assert len(rows) == 64
    assert len({r["plan_id"] for r in rows}) == 50
    assert rows[0]["qty"]
