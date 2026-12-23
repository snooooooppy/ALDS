"""首次启动一次性载入完整的临床主数据基线。"""

import csv
import json
from pathlib import Path
from typing import Any

from alds.adapters.persistence.repositories import DatasetRepository
from alds.application.master_center import COLUMNS
from alds.domain.master import validate

INITIAL_SOURCES = {"geo": "箱型规格", "pv": "产品主数据", "quotes": "供应商报价"}


def load_initial_master_data(repository: DatasetRepository) -> None:
    repository.initialize_master_data(_read_initial_datasets)


def _read_initial_datasets() -> tuple[
    dict[str, tuple[str, list[dict[str, str]]]], list[dict[str, str]], dict[str, Any]
]:
    directory = Path(__file__).resolve().parents[1] / "resources" / "initial"

    def read(kind: str) -> list[dict[str, str]]:
        fields = COLUMNS[kind]
        with (directory / f"{kind}.csv").open(encoding="utf-8-sig", newline="") as file:
            reader = csv.reader(file)
            if next(reader) != list(fields.values()):
                raise ValueError(f"初始化数据列不匹配 {kind}")
            return [dict(zip(fields, row, strict=True)) for row in reader]

    zones = read("zones")
    active = [z["temperature"] for z in zones if z["enabled"] == "1"]
    datasets = {}
    for kind, source in INITIAL_SOURCES.items():
        rows = read(kind)
        validate(kind, rows, active)
        datasets[kind] = (f"MasterData - {source}.csv", rows)
    with (directory / "settings.csv").open(encoding="utf-8-sig", newline="") as file:
        settings = {r["设置项"]: r["值"] for r in csv.DictReader(file)}
    return (
        datasets,
        zones,
        dict(alpha=settings["alpha"], mode=settings["mode"], rules=json.loads(settings["rules"])),
    )
