"""内置示例数据：首次启动填充配套数据，并提供 50 票示例订单。"""

from __future__ import annotations

from pathlib import Path

from alds.adapters.persistence.repositories import DatasetRepository
from alds.adapters.spreadsheets.catalog import DatasetCatalog
from alds.adapters.spreadsheets.orders import parse_order_table
from alds.adapters.spreadsheets.reader import read_table
from alds.shared.dataset_kinds import DatasetKind
from alds.shared.errors import AppError

SAMPLE_SOURCE = "内置示例"
SAMPLE_FILES: dict[DatasetKind, str] = {
    DatasetKind.QUOTES: "quotes.csv",
    DatasetKind.GEO: "geo.csv",
    DatasetKind.PV: "pv.csv",
    DatasetKind.CAP: "cap.csv",
    DatasetKind.ZONES: "zones.csv",
    DatasetKind.REGION: "region.csv",
    DatasetKind.ALLOWED_BOXES: "allowed_boxes.csv",
    DatasetKind.VOLUME_MAP: "volume_map.csv",
}


def samples_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "resources" / "samples"


class SampleDataSeeder:
    def __init__(self, repository: DatasetRepository, catalog: DatasetCatalog) -> None:
        self._repository = repository
        self._catalog = catalog

    def seed_if_empty(self) -> None:
        """仅对尚无任何版本的类别写入内置示例，不覆盖用户数据。"""
        for kind, filename in SAMPLE_FILES.items():
            if self._repository.latest(kind.value) is not None:
                continue
            path = samples_dir() / filename
            if not path.is_file():
                continue
            table = read_table(path.read_bytes(), path.name)
            spec = self._catalog.get(kind)
            rows = [
                {column: row.get(column, "") for column in spec.columns}
                for row in (dict(zip(table.headers, values, strict=True)) for values in table.rows)
            ]
            self._repository.save(kind.value, SAMPLE_SOURCE, spec.columns, rows)


def sample_orders() -> list[dict[str, str]]:
    path = samples_dir() / "orders_50.csv"
    if not path.is_file():
        raise AppError(
            "SAMPLE_DATA_MISSING",
            "内置示例订单缺失，请重新安装或更新应用后重试",
            500,
        )
    table = read_table(path.read_bytes(), path.name)
    return parse_order_table(table)
