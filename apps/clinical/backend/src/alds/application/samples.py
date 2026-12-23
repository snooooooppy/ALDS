"""随应用发布的规范化示例数据。"""

from __future__ import annotations

import csv
from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import read_table
from alds.domain import master
from alds.shared.dataset_kinds import DatasetKind
from alds.shared.errors import AppError

SAMPLE_SOURCE = "内置示例"
SAMPLE_FILES = {DatasetKind(kind): f"{kind}.csv" for kind in master.CORE}


def sample_path(filename: str) -> Path:
    path = Path(__file__).resolve().parents[1] / "resources" / "samples" / filename
    if not path.is_file():
        raise AppError("SAMPLE_DATA_MISSING", f"内置示例缺失 {filename}，请更新应用", 500)
    return path


def load_sample_datasets(repository: DatasetRepository, catalog: DatasetCatalog) -> None:
    for kind, filename in SAMPLE_FILES.items():
        with sample_path(filename).open(encoding="utf-8-sig", newline="") as f:
            rows = [master.normalized_row(kind.value, row) for row in csv.DictReader(f)]
        master.validate(kind.value, rows)
        repository.save(kind.value, SAMPLE_SOURCE, catalog.get(kind).columns, rows)


def sample_orders() -> list[dict[str, str]]:
    path = sample_path("orders_50.csv")
    return parse_order_table(read_table(path.read_bytes(), path.name))
