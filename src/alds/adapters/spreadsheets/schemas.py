"""五类表格的列契约与表头解析。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    cn: str
    aliases: tuple[str, ...] = ()
    required: bool = True


class HeaderError(ValueError):
    def __init__(self, missing: tuple[str, ...], extra: tuple[str, ...], message: str):
        super().__init__(message)
        self.missing = missing
        self.extra = extra


QUOTES_FIELDS = (
    Field("supplier_id", "供应商编码"),
    Field("supplier_name", "供应商名称"),
    Field("tax_included", "是否含税"),
    Field("price_zone_group_id", "报价温区组编码"),
    Field("group_zones", "组内业务温区"),
    Field("volume_band_id", "体积档编码"),
    Field("band_label", "体积档名称"),
    Field("min_l", "档位下限（L）"),
    Field("max_l", "档位上限（L）"),
    Field("origin_city", "始发城市"),
    Field("dest_city", "目的城市"),
    Field("unit_price", "单价（元/箱）"),
)
QUOTES_EXTRA = {
    "quote_version",
    "effective_from",
    "effective_to",
    "currency",
    "price_type",
    "price_zone_group_name",
    "lead_time_h",
    "surcharge_type",
    "source_ref",
    "remark",
    "报价版本号",
    "生效日期",
    "失效日期",
    "币种",
    "价格类型",
    "报价温区组名称",
    "分项费用类型",
    "时效（小时）",
    "原始出处",
    "备注",
}

GEO_FIELDS = (
    Field("supplier_id", "供应商编码"),
    Field("box_id", "箱型编码"),
    Field("box_name", "箱型名称"),
    Field("nominal_volume_l", "标称容积（L）"),
    Field("inner_l_mm", "箱内长度（mm）"),
    Field("inner_w_mm", "箱内宽度（mm）"),
    Field("inner_h_mm", "箱内高度（mm）"),
    Field("dim_unit", "尺寸单位"),
)
GEO_EXTRA = {
    "effective_volume_l",
    "volume_threshold_factor",
    "alpha_source",
    "alpha_confirmed_by",
    "alpha_confirmed_at",
    "load_threshold_T",
    "data_version",
    "effective_from",
    "effective_to",
    "source",
    "status",
    "remark",
    "系数来源",
    "系数确认人",
    "系数确认日期",
    "装载率阈值",
    "数据版本",
    "数据来源",
    "状态",
    "备注",
}
GEO_BANNED = ("容积折减系数", "有效容积（L）", "有效容积(L)")

PV_FIELDS = (
    Field("sap_code", "药物SAP编码"),
    Field("drug_name", "药物名称"),
    Field("length_mm", "长度（mm）"),
    Field("width_mm", "宽度（mm）"),
    Field("height_mm", "高度（mm）"),
    Field("dim_unit", "尺寸单位"),
    Field("dim_volume_l_calc", "尺寸体积（L）"),
    Field("volume_l_per_unit", "单件体积（L）"),
    Field("packaging_spec", "包装规格"),
    Field("unit", "最小包装单位"),
)
PV_EXTRA = {
    "project_id",
    "volume_source",
    "override_reason",
    "data_version",
    "effective_from",
    "effective_to",
    "source",
    "status",
    "remark",
    "项目编号",
    "体积来源",
    "人工覆盖原因",
    "数据版本",
    "生效日期",
    "失效日期",
    "数据来源",
    "状态",
    "备注",
}

CAP5_FIELDS = (
    Field("supplier_id", "供应商"),
    Field("box_id", "箱型编码"),
    Field("sap_code", "产品"),
    Field("max_qty", "最大装箱数量"),
    Field("unit", "最小包装单位", required=False),
)
CAP4_FIELDS = (
    Field("project_id", "项目编号"),
    Field("box_id", "箱型编码"),
    Field("max_qty", "最大装箱数量"),
    Field("unit", "最小包装单位", required=False),
)

REGION_FIELDS = (
    Field("raw_city", "原始城市"),
    Field("standard_city", "标准城市"),
    Field("region_level", "级别", required=False),
)

ZONES_FIELDS = (
    Field("zone_id", "温区编码"),
    Field("price_zone_group_id", "计价温区组编码"),
    Field("zone_name", "温区名称"),
    Field("raw_aliases", "别名"),
    Field("is_dry_ice", "是否干冰", required=False),
)

ALLOWED_BOX_FIELDS = (
    Field("zone_id", "温区编码"),
    Field("box_id", "箱型编码"),
)

VOLUME_MAP_FIELDS = (
    Field("supplier_id", "供应商编码"),
    Field("price_zone_group_id", "计价温区组编码"),
    Field("box_id", "箱型编码"),
    Field("volume_band_id", "体积档编码"),
)

PACKING_FIELDS = (
    Field("supplier_id", "供应商编码"),
    Field("zone_id", "温区编码"),
    Field("box_id", "箱型编码"),
    Field("scheme_id", "适配方案编号"),
    Field("sap_code", "药品SAP编码"),
    Field("qty_per_box", "每箱件数"),
    Field("evidence", "确认依据"),
    Field("confirmed_by", "确认人", required=False),
    Field("confirmed_at", "确认日期", required=False),
)

ORDER_FIELDS = (
    Field("submitter", "提交人", required=False),
    Field("plan_id", "方案编号"),
    Field("center_id", "中心编号（如：01， 02）", aliases=("中心编号",)),
    Field("logistics_review", "物流部审核修改项", required=False),
    Field("center_sap", "收货中心SAP编号"),
    Field("drug_name", "药物名称", required=False),
    Field("sap_code", "药物SAP编码"),
    Field("zone_raw", "运输温区"),
    Field("unit", "最小包装单位", required=False),
    Field("qty", "数量（不拆盒发货，单只产品请注意数量）", aliases=("数量",)),
    Field("package_batch", "指定包装批次（AP开头）", required=False),
    Field(
        "irt_order",
        "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）",
        aliases=("IRT系统订单号",),
        required=False,
    ),
    Field("arrival_time", "到货时间", required=False),
    Field(
        "special_requirement",
        "特殊要求（无特殊要求就不填）",
        aliases=("特殊要求",),
        required=False,
    ),
    Field("hospital_city", "医院所在城市"),
    Field("hospital_name", "医院名称", required=False),
    Field("hospital_address", "医院地址", required=False),
    Field("receiver", "第一收货人（收货人名字）", aliases=("第一收货人",), required=False),
    Field("receiver_phone", "第一收货人电话", required=False),
    Field("backup_receiver", "Backup收货人", aliases=("backup_receiver",), required=False),
    Field("backup_contact", "Backup联系方式", aliases=("backup_contact",), required=False),
    Field(
        "attachment",
        "申请单附件（需上传已批准版本--PDF）",
        aliases=("申请单附件",),
        required=False,
    ),
    Field("serial_requirement", "医院是否要求药物编码连号", required=False),
    Field("expiry_requirement", "医院对药物效期要求", required=False),
    Field("submit_time", "提交时间", required=False),
    Field("update_time", "更新时间", required=False),
    Field("creator", "创建人", required=False),
    Field("creator_dept", "创建人.部门", required=False),
    Field("creator_dept_tree", "创建人.部门树", required=False),
    Field("creator_manager", "创建人.直属上级", required=False),
    Field("creator_title", "创建人.职位", required=False),
    Field("creator_email", "创建人.邮箱", required=False),
    Field("updater", "更新人", required=False),
    Field("unique_value", "唯一值", required=False),
    Field("parent_record", "父记录", required=False),
)
BACKUP_MERGED = Field(
    "backup_merged",
    "backup收货人及电话",
    aliases=("Backup收货人及电话", "backup_receiver_and_phone"),
    required=False,
)


def _lookup(fields: tuple[Field, ...]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for field in fields:
        for candidate in (field.cn, field.key, *field.aliases):
            lookup[candidate] = field.key
            lookup[candidate.lower()] = field.key
    return lookup


def resolve_header(
    header: list[str],
    fields: tuple[Field, ...],
    *,
    allow_extra: set[str] = frozenset(),
) -> dict[str, int]:
    lookup = _lookup(fields)
    extras = {item.lower() for item in allow_extra}
    mapping: dict[str, int] = {}
    extra_cells: list[str] = []

    for index, cell in enumerate(header):
        name = str(cell or "").strip()
        if not name:
            continue
        key = lookup.get(name) or lookup.get(name.lower())
        if key is None:
            if name.lower() in extras:
                continue
            extra_cells.append(name)
            continue
        if key in mapping:
            raise HeaderError((), (), f"表头列重复：{name}")
        mapping[key] = index

    missing = tuple(field.cn for field in fields if field.key not in mapping)
    if missing or extra_cells:
        detail = []
        if missing:
            detail.append("缺少必需列：" + "、".join(missing))
        if extra_cells:
            detail.append("多出未知列：" + "、".join(extra_cells))
        raise HeaderError(
            missing,
            tuple(extra_cells),
            f"表头需为 {len(fields)} 列中文模板；" + "；".join(detail) + "；请下载新模板后重报",
        )
    return mapping


def normalize_order_header(header: list[str]) -> tuple[str, dict[str, int]]:
    """返回 (模式, 列映射)。模式：``35`` 或 ``34``。"""
    fields = (*ORDER_FIELDS, BACKUP_MERGED)
    lookup = _lookup(fields)
    mapping: dict[str, int] = {}
    extra_cells: list[str] = []

    for index, cell in enumerate(header):
        name = str(cell or "").strip()
        if not name:
            continue
        key = lookup.get(name) or lookup.get(name.lower())
        if key is None:
            extra_cells.append(name)
            continue
        if key in mapping:
            raise HeaderError((), (), f"订单表头列重复：{name}")
        mapping[key] = index

    required35 = {field.key for field in ORDER_FIELDS if field.required}
    expected35 = {field.key for field in ORDER_FIELDS}
    missing35 = sorted(expected35 - set(mapping))
    if not missing35 and not extra_cells:
        return "35", mapping

    expected34 = (expected35 - {"backup_receiver", "backup_contact"}) | {"backup_merged"}
    missing34 = sorted(expected34 - set(mapping))
    if not missing34 and not extra_cells:
        required34 = required35
        if required34 <= set(mapping):
            return "34", mapping

    message = (
        "订单模板须与 35 列表头一致；请下载新模板。"
        f"缺列={missing35[:5]}，多列={extra_cells[:5]}（历史 34 列合并表头亦兼容）"
    )
    raise HeaderError(tuple(missing35), tuple(extra_cells), message)


__all__ = [
    "ALLOWED_BOX_FIELDS",
    "BACKUP_MERGED",
    "CAP4_FIELDS",
    "CAP5_FIELDS",
    "GEO_BANNED",
    "GEO_EXTRA",
    "GEO_FIELDS",
    "HeaderError",
    "Field",
    "ORDER_FIELDS",
    "PACKING_FIELDS",
    "PV_EXTRA",
    "PV_FIELDS",
    "QUOTES_EXTRA",
    "QUOTES_FIELDS",
    "REGION_FIELDS",
    "VOLUME_MAP_FIELDS",
    "ZONES_FIELDS",
    "normalize_order_header",
    "resolve_header",
]
