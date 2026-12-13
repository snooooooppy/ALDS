"""配套数据与基础字典的列契约目录。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from alds.domain import schema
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
    columns = tuple(schema.EXPECTED_EN[kind.value])
    return DatasetSpec(
        kind=kind,
        label=label,
        required=required,
        columns=columns,
        labels=schema.en2cn(kind.value),
        aliases=schema.mapping_for(kind.value),
        duplicate_key=duplicate_key,
    )


def _base(
    kind: DatasetKind,
    label: str,
    required: bool,
    columns: tuple[str, ...],
    labels: Mapping[str, str],
    duplicate_key: tuple[str, ...],
) -> DatasetSpec:
    aliases: dict[str, str] = {column: column for column in columns}
    aliases.update({chinese: english for english, chinese in labels.items()})
    return DatasetSpec(
        kind=kind,
        label=label,
        required=required,
        columns=columns,
        labels=labels,
        aliases=aliases,
        duplicate_key=duplicate_key,
    )


def _build_specs() -> dict[DatasetKind, DatasetSpec]:
    specs = [
        _core(
            DatasetKind.QUOTES,
            "供应商报价",
            True,
            ("supplier_id", "price_zone_group_id", "volume_band_id", "origin_city", "dest_city"),
        ),
        _core(DatasetKind.GEO, "箱型规格", True, ("supplier_id", "box_id")),
        _core(DatasetKind.PV, "产品体积主数据", True, ("sap_code",)),
        _core(DatasetKind.CAP, "产品&箱型适配矩阵", False, ("supplier_id", "box_id", "sap_code")),
        _base(
            DatasetKind.ZONES,
            "业务温区字典",
            True,
            ("zone_id", "price_zone_group_id", "zone_name", "raw_aliases", "is_dry_ice"),
            {
                "zone_id": "温区编码",
                "price_zone_group_id": "报价温区组编码",
                "zone_name": "温区名称",
                "raw_aliases": "原始别名",
                "is_dry_ice": "是否干冰",
            },
            ("zone_id",),
        ),
        _base(
            DatasetKind.REGION,
            "区域字典",
            True,
            ("raw_city", "standard_city", "region_level"),
            {
                "raw_city": "原始城市",
                "standard_city": "标准城市",
                "region_level": "区域层级",
            },
            ("raw_city",),
        ),
        _base(
            DatasetKind.ALLOWED_BOXES,
            "温区允许箱型",
            True,
            ("zone_id", "box_id"),
            {"zone_id": "温区编码", "box_id": "箱型编码"},
            ("zone_id", "box_id"),
        ),
        _base(
            DatasetKind.VOLUME_MAP,
            "箱型体积档映射",
            True,
            ("supplier_id", "price_zone_group_id", "box_id", "volume_band_id"),
            {
                "supplier_id": "供应商编码",
                "price_zone_group_id": "报价温区组编码",
                "box_id": "箱型编码",
                "volume_band_id": "体积档编码",
            },
            ("supplier_id", "price_zone_group_id", "box_id"),
        ),
        _base(
            DatasetKind.PACKING,
            "订单品规明细",
            False,
            (
                "order_id",
                "line_no",
                "sap_code",
                "drug_name",
                "qty",
                "unit",
                "project_id",
                "zone_raw",
                "dest_city",
                "origin_override",
                "business_date",
                "remark",
            ),
            {
                "order_id": "订单号",
                "line_no": "行号",
                "sap_code": "药物SAP编码",
                "drug_name": "药物名称",
                "qty": "数量",
                "unit": "最小包装单位",
                "project_id": "项目编号",
                "zone_raw": "运输温区",
                "dest_city": "目的城市",
                "origin_override": "起运覆盖",
                "business_date": "业务日期",
                "remark": "备注",
            },
            ("order_id", "line_no"),
        ),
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
