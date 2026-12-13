"""按 schema 生成下载模板：数据页 + 字段说明；订单另加示例与可编辑字段。"""

from __future__ import annotations

import io

from openpyxl import Workbook

from alds.adapters.spreadsheets.catalog import DatasetKind, get_kind
from alds.adapters.spreadsheets.schemas import CAP4_FIELDS, Field
from alds.adapters.spreadsheets.workbooks import _write_sheet

TEXT_KEYS: dict[str, set[str]] = {
    "orders": {
        "center_id",
        "center_sap",
        "sap_code",
        "irt_order",
        "receiver_phone",
        "backup_receiver",
        "backup_contact",
        "attachment",
        "unique_value",
    },
    "quotes": {"supplier_id", "price_zone_group_id", "volume_band_id"},
    "geo": {"supplier_id", "box_id"},
    "pv": {"sap_code", "unit"},
    "cap": {"supplier_id", "box_id", "sap_code"},
    "packing": {"supplier_id", "zone_id", "box_id", "scheme_id", "sap_code"},
    "region": {"raw_city", "standard_city"},
    "zones": {"zone_id", "price_zone_group_id"},
    "allowed_boxes": {"zone_id", "box_id"},
    "volume_map": {"supplier_id", "price_zone_group_id", "box_id", "volume_band_id"},
}

ORDER_EXAMPLE = [
    {
        "submitter": "张三(ZhangSan)",
        "plan_id": "P001",
        "center_id": "156032",
        "center_sap": "0010000709",
        "drug_name": "IBI363-12mg开盲临床样品",
        "sap_code": "CN04-IBI363019",
        "zone_raw": "2-8℃",
        "unit": "盒",
        "qty": "10",
        "arrival_time": "2026-12-15 10:00",
        "hospital_city": "北京",
        "hospital_name": "北京示例医院",
        "hospital_address": "模拟地址（非真实）",
        "receiver": "模拟收货人",
        "receiver_phone": "13800000000",
        "backup_receiver": "模拟备用联系人",
        "backup_contact": "13900000000",
    },
    {
        "submitter": "张三(ZhangSan)",
        "plan_id": "P001",
        "center_id": "156032",
        "center_sap": "0010000709",
        "drug_name": "IBI363-60mg开盲临床样品",
        "sap_code": "CN04-IBI363020",
        "zone_raw": "2-8℃",
        "unit": "瓶",
        "qty": "20",
        "arrival_time": "2026-12-15 10:00",
        "hospital_city": "北京",
        "hospital_name": "北京示例医院",
        "hospital_address": "模拟地址（非真实）",
        "receiver": "模拟收货人",
        "receiver_phone": "13800000000",
        "backup_receiver": "模拟备用联系人",
        "backup_contact": "13900000000",
    },
    {
        "submitter": "张三(ZhangSan)",
        "plan_id": "P001",
        "center_id": "156032",
        "center_sap": "0010000709",
        "drug_name": "对照用曲氟尿苷替匹嘧啶片（15mg）",
        "sap_code": "CN05-IBI363005",
        "zone_raw": "15~25℃",
        "unit": "盒",
        "qty": "3",
        "arrival_time": "2026-12-15 10:00",
        "hospital_city": "北京",
        "hospital_name": "北京示例医院",
        "hospital_address": "模拟地址（非真实）",
        "receiver": "模拟收货人",
        "receiver_phone": "13800000000",
        "backup_receiver": "模拟备用联系人",
        "backup_contact": "13900000000",
    },
]


def _preformat_text(sheet, fields: tuple[Field, ...], kind: str) -> None:
    text_keys = TEXT_KEYS.get(kind, set())
    for index, field in enumerate(fields, start=1):
        if field.key not in text_keys:
            continue
        for row in range(2, 502):
            sheet.cell(row=row, column=index).number_format = "@"


def _notes_rows(kind: DatasetKind, fields: tuple[Field, ...]) -> list[list]:
    return [
        [field.cn, field.key, "必填" if field.required else "可选", kind.notes.get(field.key, "")]
        for field in fields
    ]


def template_workbook(kind: str, shape: str | None = None) -> bytes:
    meta = get_kind(kind)
    if meta is None:
        raise ValueError(f"未知数据集类型：{kind}")
    fields = CAP4_FIELDS if kind == "cap" and shape == "project" else meta.fields

    workbook = Workbook()
    workbook.remove(workbook.active)
    header = [field.cn for field in fields]

    if kind == "orders":
        _write_sheet(workbook, "订单上传模板", header, [])
        _preformat_text(workbook["订单上传模板"], fields, kind)
        example_rows = [
            [row.get(field.key, "") for field in fields] for row in ORDER_EXAMPLE
        ]
        _write_sheet(workbook, "填写示例", header, example_rows)
        _write_sheet(
            workbook,
            "可编辑字段",
            ["字段", "说明"],
            [[field.cn, "上传后可在网页编辑"] for field in fields],
        )
    else:
        _write_sheet(workbook, meta.label, header, [])
        _preformat_text(workbook[meta.label], fields, kind)
        _write_sheet(
            workbook, "字段说明", ["列名", "字段", "必填", "说明"], _notes_rows(meta, fields)
        )

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def template_filename(kind: str) -> str:
    meta = get_kind(kind)
    label = meta.label if meta is not None else kind
    return f"{label}模板.xlsx"


__all__ = ["ORDER_EXAMPLE", "template_filename", "template_workbook"]
