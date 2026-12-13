"""数据集目录：标签、描述、列与说明的单一真源。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from alds.adapters.spreadsheets.schemas import (
    ALLOWED_BOX_FIELDS,
    CAP5_FIELDS,
    GEO_FIELDS,
    ORDER_FIELDS,
    PACKING_FIELDS,
    PV_FIELDS,
    QUOTES_FIELDS,
    REGION_FIELDS,
    VOLUME_MAP_FIELDS,
    ZONES_FIELDS,
    Field,
)


@dataclass(frozen=True)
class DatasetKind:
    key: str
    label: str
    description: str
    fields: tuple[Field, ...]
    required: bool = True
    multi: bool = False
    optional: bool = False
    notes: Mapping[str, str] = field(default_factory=dict)


DATASET_KINDS: tuple[DatasetKind, ...] = (
    DatasetKind(
        key="orders",
        label="待分析订单信息",
        description="35 列订单模板；支持新旧/英文表头，Backup 合并列自动拆分。全部列可在线编辑。",
        fields=ORDER_FIELDS,
        notes={
            "plan_id": "方案编号（项目号），也是容量矩阵的项目键",
            "center_id": "中心编号，保留前导零",
            "center_sap": "收货中心 SAP 编号，保留前导零",
            "sap_code": "药物 SAP 编码，用于关联产品体积主数据",
            "zone_raw": "运输温区，一行只能填一个温区",
            "qty": "正整数，不拆盒发货",
            "hospital_city": "医院所在城市，需在区域字典内",
            "hospital_address": "同一票必须一致",
            "arrival_time": "同一票到货日期必须一致",
        },
    ),
    DatasetKind(
        key="quotes",
        label="供应商报价",
        description="12 列中文报价模板；可一次导入多家供应商，整票比价按供应商并列展示。",
        fields=QUOTES_FIELDS,
        multi=True,
        notes={
            "supplier_id": "供应商主键",
            "price_zone_group_id": "计价温区组",
            "volume_band_id": "体积档编码，按箱型标称容积落档",
            "origin_city": "始发城市",
            "dest_city": "目的城市",
            "unit_price": "元/箱，数值",
        },
    ),
    DatasetKind(
        key="geo",
        label="箱型规格",
        description="8 列模板：供应商箱型、标称容积与箱内尺寸；有效容积由 α 计算，不在上传列中。",
        fields=GEO_FIELDS,
        notes={
            "box_id": "与体积档映射、温区白名单一致",
            "nominal_volume_l": "落体积档只用标称容积",
            "dim_unit": "mm 或 cm",
        },
    ),
    DatasetKind(
        key="pv",
        label="产品体积主数据",
        description="10 列模板：按 SAP 维护外尺寸；导入时按外尺寸重算单件体积，填报值只作提示。",
        fields=PV_FIELDS,
        notes={
            "sap_code": "主键，订单按此关联",
            "volume_l_per_unit": "可留空；装箱使用按外尺寸重算的值",
            "unit": "最小包装单位，订单留空时继承",
        },
    ),
    DatasetKind(
        key="cap",
        label="产品&箱型适配矩阵",
        description="5 列模板（供应商×箱型×SAP）；兼容旧 4 列项目矩阵。缺失不阻断，按几何推导。",
        fields=CAP5_FIELDS,
        required=False,
        optional=True,
        notes={"sap_code": "产品 SAP，不是项目编号", "max_qty": "每箱参考上限"},
    ),
    DatasetKind(
        key="region",
        label="区域字典",
        description="原始城市 → 标准城市；订单与报价的城市都按此归一。",
        fields=REGION_FIELDS,
        notes={"raw_city": "订单/报价中的写法", "standard_city": "标准城市名"},
    ),
    DatasetKind(
        key="zones",
        label="业务温区字典",
        description="温区编码、计价温区组、标准名称与别名；温区按数值区间解析。",
        fields=ZONES_FIELDS,
        notes={"zone_id": "内部温区键", "price_zone_group_id": "计价分组"},
    ),
    DatasetKind(
        key="allowed_boxes",
        label="温区允许箱型",
        description="温区 × 箱型白名单；不在白名单的箱型不能作为候选。",
        fields=ALLOWED_BOX_FIELDS,
    ),
    DatasetKind(
        key="volume_map",
        label="体积档映射",
        description="供应商 × 计价温区组 × 箱型 → 体积档；决定箱型按哪一档报价。",
        fields=VOLUME_MAP_FIELDS,
        notes={"volume_band_id": "与报价的体积档编码一致"},
    ),
    DatasetKind(
        key="packing",
        label="装箱适配数据",
        description="供应商确认的混装组合：供应商×温区×箱型×方案编号，记录每箱各 SAP 件数。",
        fields=PACKING_FIELDS,
        required=False,
        optional=True,
        notes={
            "scheme_id": "同一组合的多个 SAP 行共用",
            "qty_per_box": "该方案下每箱最多件数",
            "evidence": "供应商书面确认等依据",
        },
    ),
)

_BY_KEY = {kind.key: kind for kind in DATASET_KINDS}


def get_kind(key: str) -> DatasetKind | None:
    return _BY_KEY.get(key)


def catalog_payload() -> list[dict]:
    return [
        {
            "key": kind.key,
            "label": kind.label,
            "description": kind.description,
            "required": kind.required,
            "optional": kind.optional,
            "multi": kind.multi,
            "template": True,
            "columns": [
                {
                    "key": field.key,
                    "cn": field.cn,
                    "required": field.required,
                    "note": kind.notes.get(field.key, ""),
                }
                for field in kind.fields
            ],
        }
        for kind in DATASET_KINDS
    ]


__all__ = ["DATASET_KINDS", "DatasetKind", "catalog_payload", "get_kind"]
