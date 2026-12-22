"""从随应用发布的三份 CSV 初始化新工作区。"""

import csv
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository

INITIAL_SOURCES = {
    "geo": "箱型规格主数据(1).xlsx",
    "pv": "ALDS-pv.xlsx",
    "quotes": "ALDS-quotes-中集.xlsx",
}


def load_initial_master_data(repository: DatasetRepository) -> None:
    repository.initialize_master_data(_read_initial_datasets)


def _read_initial_datasets() -> dict[str, tuple[str, list[dict[str, str]]]]:
    directory = Path(__file__).resolve().parents[1] / "resources" / "initial"
    datasets = {}
    for kind, source in INITIAL_SOURCES.items():
        with (directory / f"{kind}.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        datasets[kind] = (source, rows)
    return datasets
