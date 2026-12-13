"""主数据的列契约目录。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from alds.domain.master import FIELDS
from alds.shared.dataset_kinds import DatasetKind
from alds.shared.errors import AppError


@dataclass(frozen=True)
class DatasetSpec:
    kind: DatasetKind
    label: str
    required: bool
    columns: tuple[str, ...]
    labels: Mapping[str, str]
    aliases: Mapping[str, str]
    duplicate_key: tuple[str, ...]


def _core(
    kind: DatasetKind, label: str, required: bool, duplicate_key: tuple[str, ...]
) -> DatasetSpec:
    labels = FIELDS[kind.value]
    columns = tuple(labels)
    return DatasetSpec(
        kind=kind,
        label=label,
        required=required,
        columns=columns,
        labels=labels,
        aliases={**{k: k for k in labels}, **{v: k for k, v in labels.items()}},
        duplicate_key=duplicate_key,
    )


def _build_specs() -> dict[DatasetKind, DatasetSpec]:
    specs = [
        _core(
            DatasetKind.QUOTES,
            "供应商报价",
            True,
            ("supplier_id", "temperature", "volume_range", "origin_city", "dest_city"),
        ),
        _core(DatasetKind.GEO, "箱型规格", True, ("supplier_id", "box_id", "temperature")),
        _core(DatasetKind.PV, "产品尺寸", True, ("sap_code",)),
        _core(DatasetKind.CAP, "装箱数量限制", False, ("supplier_id", "box_id", "sap_code")),
    ]
    return {spec.kind: spec for spec in specs}


class DatasetCatalog:
    def __init__(self) -> None:
        self._specs = _build_specs()

    def kinds(self) -> tuple[DatasetKind, ...]:
        return tuple(self._specs)

    def all(self) -> tuple[DatasetSpec, ...]:
        return tuple(self._specs.values())

    def get(self, kind: DatasetKind) -> DatasetSpec:
        spec = self._specs.get(kind)
        if spec is None:
            raise AppError("UNKNOWN_DATASET_KIND", f"未知数据类别：{kind}", 404)
        return spec
