"""Ship validated defaults independently of the temporary demo workspace."""

import csv
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.domain.master import validate

INITIAL_SOURCES = {"pv": "产品尺寸.xlsx", "quotes": "供应商报价模板.xlsx"}


def load_initial_master_data(repository: DatasetRepository) -> None:
    repository.initialize_master_data(_read_initial_datasets)
    # Older builds stripped the optional description from the bundled workbook.
    current = repository.latest("pv")
    if (
        not current
        or current.source_file != INITIAL_SOURCES["pv"]
        or all(row.get("name") for row in current.rows)
    ):
        return
    defaults = {r["sap_code"]: r for r in _read_initial_datasets()["pv"][1]}
    rows = [dict(row) for row in current.rows]
    for row in rows:
        source = defaults.get(row["sap_code"])
        if source and not row.get("name") and all(row[k] == source[k] for k in current.columns):
            row["name"] = source["name"]
    if tuple(rows) != current.rows:
        repository.save(
            "pv", current.source_file, current.columns, rows, expected_version=current.version
        )


def _read_initial_datasets() -> dict[str, tuple[str, list[dict[str, str]]]]:
    directory = Path(__file__).resolve().parents[1] / "resources" / "initial"
    datasets = {}
    for kind, source in INITIAL_SOURCES.items():
        with (directory / f"{kind}.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        validate(kind, rows)
        datasets[kind] = (source, rows)
    return datasets
