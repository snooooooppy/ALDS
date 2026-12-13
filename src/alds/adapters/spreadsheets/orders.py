"""订单上传：兼容 34 / 35 列表头，统一输出 35 个字段。"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from alds.adapters.spreadsheets.reader import Table
from alds.domain import schema
from alds.shared.errors import AppError

ORDER_CN_TO_EN = {
    "提交人": "submitter",
    "方案编号": "plan_id",
    "中心编号（如：01， 02）": "center_id",
    "物流部审核修改项": "logistics_review",
    "收货中心SAP编号": "center_sap",
    "药物名称": "drug_name",
    "药物SAP编码": "drug_sap",
    "运输温区": "zone_raw",
    "最小包装单位": "unit",
    "数量（不拆盒发货，单只产品请注意数量）": "qty",
    "指定包装批次（AP开头）": "package_batch",
    "IRT系统订单号（杉互艾尔通、Calyx、Endpoint等）": "irt_order",
    "到货时间": "arrival_time",
    "特殊要求（无特殊要求就不填）": "special_requirement",
    "医院所在城市": "hospital_city",
    "医院名称": "hospital_name",
    "医院地址": "hospital_address",
    "第一收货人（收货人名字）": "receiver",
    "第一收货人电话": "receiver_phone",
    "Backup收货人": "backup_receiver",
    "Backup联系方式": "backup_contact",
    "申请单附件（需上传已批准版本--PDF）": "attachment",
    "医院是否要求药物编码连号": "serial_requirement",
    "医院对药物效期要求": "expiry_requirement",
    "提交时间": "submit_time",
    "更新时间": "update_time",
    "创建人": "creator",
    "创建人.部门": "creator_dept",
    "创建人.部门树": "creator_dept_tree",
    "创建人.直属上级": "creator_manager",
    "创建人.职位": "creator_title",
    "创建人.邮箱": "creator_email",
    "更新人": "updater",
    "唯一值": "unique_value",
    "父记录": "parent_record",
}

REQUIRED_FIELDS = (
    "plan_id",
    "center_id",
    "center_sap",
    "drug_sap",
    "zone_raw",
    "qty",
    "hospital_city",
)


def _validate_row(row: dict[str, str], index: int) -> None:
    for key in REQUIRED_FIELDS:
        if not row.get(key, "").strip():
            raise AppError(
                "ORDER_REQUIRED_EMPTY",
                f"订单第 {index} 行缺少必填字段：{key}",
                422,
                [{"row": index, "field": key, "value": ""}],
            )
    try:
        value = Decimal(row["qty"].strip())
    except (InvalidOperation, ValueError) as exc:
        raise AppError(
            "ORDER_QTY_INVALID",
            f"订单第 {index} 行数量不是数字",
            422,
            [{"row": index, "field": "qty", "value": row.get("qty", "")}],
        ) from exc
    if not value.is_finite() or value != value.to_integral_value() or value <= 0:
        raise AppError(
            "ORDER_QTY_INVALID",
            f"订单第 {index} 行数量必须为正整数",
            422,
            [{"row": index, "field": "qty", "value": row.get("qty", "")}],
        )
    row["qty"] = str(int(value))


def parse_order_table(table: Table, *, warnings: list[str] | None = None) -> list[dict[str, str]]:
    try:
        _mode, canonical = schema.normalize_order_header(list(table.headers))
    except ValueError as exc:
        raise AppError("ORDER_HEADERS_MISMATCH", str(exc), 422) from exc

    rows: list[dict[str, str]] = []
    for index, values in enumerate(table.rows, start=2):
        raw = dict(zip(canonical, values, strict=True))
        if schema.BACKUP_MERGED in raw:
            split = schema.split_backup(raw[schema.BACKUP_MERGED])
            raw[schema.BACKUP_NAME_COL] = split.name
            raw[schema.BACKUP_CONTACT_COL] = split.contact
            if split.need_review and warnings is not None:
                warnings.append(f"第 {index} 行备用联系方式待复核，原文保留在 Backup收货人")
        row = {ORDER_CN_TO_EN[column]: raw.get(column, "") for column in schema.ORDER_COLUMNS}
        _validate_row(row, index)
        rows.append(row)
    if not rows:
        raise AppError("ORDERS_EMPTY", "订单文件没有数据行", 422)
    return rows
