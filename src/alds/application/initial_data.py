"""Ship validated defaults independently of the temporary demo workspace."""

import csv
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.domain.master import validate

INITIAL_SOURCES = {"pv": "产品尺寸.xlsx", "quotes": "供应商报价模板.xlsx"}


def load_initial_master_data(repository: DatasetRepository) -> None:
    repository.initialize_master_data(_read_initial_datasets)


def _read_initial_datasets() -> dict[str, tuple[str, list[dict[str, str]]]]:
    directory = Path(__file__).resolve().parents[1] / "resources" / "initial"
    datasets = {}
    for kind, source in INITIAL_SOURCES.items():
        with (directory / f"{kind}.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        validate(kind, rows)
        datasets[kind] = (source, rows)
    return datasets
