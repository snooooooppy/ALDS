"""把五类表格解析成规范行，并做行级校验。"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from alds.adapters.spreadsheets.backup import split_backup
from alds.adapters.spreadsheets.reader import read_table
from alds.adapters.spreadsheets.schemas import (
    ALLOWED_BOX_FIELDS,
    CAP4_FIELDS,
    CAP5_FIELDS,
    GEO_BANNED,
    GEO_EXTRA,
    GEO_FIELDS,
    ORDER_FIELDS,
    PACKING_FIELDS,
    PV_EXTRA,
    PV_FIELDS,
    QUOTES_EXTRA,
    QUOTES_FIELDS,
    REGION_FIELDS,
    VOLUME_MAP_FIELDS,
    ZONES_FIELDS,
    normalize_order_header,
    resolve_header,
)


@dataclass(frozen=True)
class RowError:
    row: int
    column: str
    message: str

    def __str__(self) -> str:
        return f"第{self.row}行{self.column}：{self.message}"


class DatasetValidationError(ValueError):
    def __init__(self, kind: str, errors: list[RowError]):
        self.kind = kind
        self.errors = errors
        super().__init__(f"{kind} 校验未通过：" + "；".join(str(e) for e in errors[:8]))


@dataclass
class ParsedDataset:
    kind: str
    rows: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)


def _cell(row: list[str], index: int) -> str:
    return row[index].strip() if index < len(row) else ""


def _decimal(value: str, *, row: int, column: str, errors: list[RowError]) -> Decimal | None:
    if not value:
        errors.append(RowError(row, column, "不能为空"))
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        errors.append(RowError(row, column, f"不是有效数字：{value}"))
        return None


def _positive(
    value: str, *, row: int, column: str, errors: list[RowError], integer: bool = False
) -> Decimal | None:
    parsed = _decimal(value, row=row, column=column, errors=errors)
    if parsed is None:
        return None
    if not parsed.is_finite():
        errors.append(RowError(row, column, "必须是有限数字"))
        return None
    if integer and parsed != parsed.to_integral_value():
        errors.append(RowError(row, column, "必须为整数"))
        return None
    if parsed <= 0:
        errors.append(RowError(row, column, "必须为正数"))
        return None
    return parsed


def _nonnegative(
    value: str, *, row: int, column: str, errors: list[RowError]
) -> Decimal | None:
    parsed = _decimal(value, row=row, column=column, errors=errors)
    if parsed is not None and parsed < 0:
        errors.append(RowError(row, column, "不能为负数"))
        return None
    return parsed


def _require(value: str, *, row: int, column: str, errors: list[RowError]) -> None:
    if not value:
        errors.append(RowError(row, column, "必填字段为空"))


def _canon(value: Decimal) -> str:
    return format(value, "f")


def parse_quotes(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, QUOTES_FIELDS, allow_extra=QUOTES_EXTRA)
    errors: list[RowError] = []
    warnings: list[str] = []
    rows: list[dict] = []
    seen: dict[tuple, int] = {}
    price_type_index = next(
        (
            index
            for index, cell in enumerate(header)
            if cell.strip().lower() in {"price_type", "价格类型"}
        ),
        None,
    )

    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        if price_type_index is not None:
            price_type = _cell(raw, price_type_index).strip()
            if price_type and price_type.lower() != "per_band":
                warnings.append(f"第{row_no}行分项费用独立登记，本期不纳入总运费，已跳过")
                continue
        for key in (
            "supplier_id",
            "supplier_name",
            "price_zone_group_id",
            "group_zones",
            "volume_band_id",
            "band_label",
            "origin_city",
            "dest_city",
        ):
            _require(values[key], row=row_no, column=key, errors=errors)

        tax = values["tax_included"].upper() or "UNKNOWN"
        if tax not in {"Y", "N", "UNKNOWN"}:
            errors.append(RowError(row_no, "tax_included", "只能是 Y/N/UNKNOWN"))

        min_l = _nonnegative(values["min_l"], row=row_no, column="min_l", errors=errors)
        max_l = _positive(values["max_l"], row=row_no, column="max_l", errors=errors)
        price = _positive(values["unit_price"], row=row_no, column="unit_price", errors=errors)
        if min_l is not None and max_l is not None and min_l > max_l:
            errors.append(RowError(row_no, "max_l", "档位上限必须大于等于下限"))

        key = (
            values["supplier_id"],
            values["price_zone_group_id"],
            values["volume_band_id"],
            values["origin_city"],
            values["dest_city"],
        )
        if key in seen:
            errors.append(
                RowError(row_no, "supplier_id", f"与第{seen[key]}行线路报价重复，红级阻断")
            )
        else:
            seen[key] = row_no

        rows.append(
            {
                "supplier_id": values["supplier_id"],
                "supplier_name": values["supplier_name"],
                "tax_included": tax,
                "price_zone_group_id": values["price_zone_group_id"],
                "group_zones": values["group_zones"],
                "volume_band_id": values["volume_band_id"],
                "band_label": values["band_label"],
                "min_l": _canon(min_l) if min_l is not None else "",
                "max_l": _canon(max_l) if max_l is not None else "",
                "origin_city": values["origin_city"],
                "dest_city": values["dest_city"],
                "unit_price": _canon(price) if price is not None else "",
            }
        )

    if errors:
        raise DatasetValidationError("quotes", errors)
    return ParsedDataset(kind="quotes", rows=rows, warnings=warnings)


def parse_geo(header: list[str], data: list[list[str]]) -> ParsedDataset:
    banned = [cell for cell in header if cell.strip() in GEO_BANNED]
    if banned:
        raise DatasetValidationError(
            "geo",
            [
                RowError(
                    0,
                    "表头",
                    "箱型规格已改为 8 列模板；旧附件中的『容积折减系数』『有效容积（L）』"
                    f"两列不再接收；本次检出禁用列：{'、'.join(banned)}",
                )
            ],
        )
    mapping = resolve_header(header, GEO_FIELDS, allow_extra=GEO_EXTRA)
    errors: list[RowError] = []
    warnings: list[str] = []
    rows: list[dict] = []
    seen: dict[tuple[str, str], int] = {}

    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("supplier_id", "box_id", "box_name"):
            _require(values[key], row=row_no, column=key, errors=errors)
        nominal = _positive(
            values["nominal_volume_l"], row=row_no, column="nominal_volume_l", errors=errors
        )
        dims = {}
        for key in ("inner_l_mm", "inner_w_mm", "inner_h_mm"):
            if values[key]:
                dims[key] = _positive(values[key], row=row_no, column=key, errors=errors)
            else:
                dims[key] = None
        unit = values["dim_unit"].lower() or "mm"
        if unit not in {"mm", "cm"}:
            errors.append(RowError(row_no, "dim_unit", "只能是 mm 或 cm"))
        if any(d is None for d in dims.values()) and any(d is not None for d in dims.values()):
            warnings.append(f"第{row_no}行箱内尺寸不完整，按缺尺寸处理")

        key = (values["supplier_id"], values["box_id"])
        if key in seen:
            errors.append(
                RowError(row_no, "box_id", f"与第{seen[key]}行同一供应商箱型重复，红级阻断")
            )
        else:
            seen[key] = row_no

        rows.append(
            {
                "supplier_id": values["supplier_id"],
                "box_id": values["box_id"],
                "box_name": values["box_name"],
                "nominal_volume_l": _canon(nominal) if nominal is not None else "",
                "inner_l_mm": _canon(dims["inner_l_mm"]) if dims["inner_l_mm"] is not None else "",
                "inner_w_mm": _canon(dims["inner_w_mm"]) if dims["inner_w_mm"] is not None else "",
                "inner_h_mm": _canon(dims["inner_h_mm"]) if dims["inner_h_mm"] is not None else "",
                "dim_unit": unit,
            }
        )

    if errors:
        raise DatasetValidationError("geo", errors)
    return ParsedDataset(kind="geo", rows=rows, warnings=warnings)


Q4 = Decimal("0.0001")
_DIM_DIV = {"mm": Decimal("1000000"), "cm": Decimal("1000")}


def parse_products(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, PV_FIELDS, allow_extra=PV_EXTRA)
    errors: list[RowError] = []
    warnings: list[str] = []
    rows: list[dict] = []
    seen: dict[str, int] = {}

    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("sap_code", "drug_name", "packaging_spec", "unit"):
            _require(values[key], row=row_no, column=key, errors=errors)
        unit = values["dim_unit"].lower()
        if unit not in {"mm", "cm"}:
            errors.append(RowError(row_no, "dim_unit", "只能是 mm 或 cm"))
        dims = [
            _positive(values[key], row=row_no, column=key, errors=errors)
            for key in ("length_mm", "width_mm", "height_mm")
        ]
        reported = (
            _positive(
                values["volume_l_per_unit"],
                row=row_no,
                column="volume_l_per_unit",
                errors=errors,
            )
            if values["volume_l_per_unit"]
            else None
        )

        computed = None
        if all(dim is not None for dim in dims) and unit in _DIM_DIV:
            computed = (
                dims[0] * dims[1] * dims[2] / _DIM_DIV[unit]
            ).quantize(Q4, rounding=ROUND_HALF_UP)
        if (
            computed is not None
            and reported is not None
            and reported.quantize(Q4, rounding=ROUND_HALF_UP) != computed
        ):
            warnings.append(
                f"第{row_no}行 SAP {values['sap_code']}：单件体积填报 "
                f"{reported.quantize(Q4, rounding=ROUND_HALF_UP)} L 与几何重算 "
                f"{computed} L 不一致，装箱按重算值"
            )

        sap = values["sap_code"]
        if sap in seen:
            errors.append(RowError(row_no, "sap_code", f"与第{seen[sap]}行同一 SAP 重复，红级阻断"))
        else:
            seen[sap] = row_no

        rows.append(
            {
                "sap_code": sap,
                "drug_name": values["drug_name"],
                "length_mm": values["length_mm"],
                "width_mm": values["width_mm"],
                "height_mm": values["height_mm"],
                "dim_unit": unit,
                "dim_volume_l_calc": format(computed, "f") if computed is not None else "",
                "volume_l_per_unit": format(computed, "f") if computed is not None else "",
                "volume_reported": format(reported, "f") if reported is not None else "",
                "packaging_spec": values["packaging_spec"],
                "unit": values["unit"],
            }
        )

    if errors:
        raise DatasetValidationError("pv", errors)
    return ParsedDataset(kind="pv", rows=rows, warnings=warnings)


def parse_capacity(header: list[str], data: list[list[str]]) -> ParsedDataset:
    names = {cell.strip() for cell in header}
    is_sap = "供应商" in names or "supplier_id" in names
    fields = CAP5_FIELDS if is_sap else CAP4_FIELDS
    mapping = resolve_header(header, fields)
    errors: list[RowError] = []
    rows: list[dict] = []
    seen: dict[tuple, int] = {}

    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        if is_sap:
            for key in ("supplier_id", "box_id", "sap_code"):
                _require(values[key], row=row_no, column=key, errors=errors)
            key = (values["supplier_id"], values["box_id"], values["sap_code"])
        else:
            for key in ("project_id", "box_id"):
                _require(values[key], row=row_no, column=key, errors=errors)
            key = (values["project_id"], values["box_id"])
        _positive(values["max_qty"], row=row_no, column="max_qty", errors=errors, integer=True)
        if key in seen:
            errors.append(RowError(row_no, "box_id", f"与第{seen[key]}行容量键重复"))
        else:
            seen[key] = row_no

        row = {
            "box_id": values["box_id"],
            "max_qty": values["max_qty"],
            "unit": values["unit"],
        }
        if is_sap:
            row["supplier_id"] = values["supplier_id"]
            row["sap_code"] = values["sap_code"]
        else:
            row["project_id"] = values["project_id"]
        rows.append(row)

    if errors:
        raise DatasetValidationError("cap", errors)
    return ParsedDataset(kind="cap", rows=rows, meta={"shape": "sap" if is_sap else "project"})


def parse_region(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, REGION_FIELDS)
    errors: list[RowError] = []
    rows: list[dict] = []
    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("raw_city", "standard_city"):
            _require(values[key], row=row_no, column=key, errors=errors)
        rows.append(
            {
                "raw_city": values["raw_city"],
                "standard_city": values["standard_city"],
            }
        )
    if errors:
        raise DatasetValidationError("region", errors)
    return ParsedDataset(kind="region", rows=rows)


def parse_zones(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, ZONES_FIELDS)
    errors: list[RowError] = []
    rows: list[dict] = []
    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("zone_id", "price_zone_group_id", "zone_name"):
            _require(values[key], row=row_no, column=key, errors=errors)
        dry = values["is_dry_ice"].upper() or "N"
        if dry not in {"Y", "N"}:
            errors.append(RowError(row_no, "is_dry_ice", "只能是 Y 或 N"))
        rows.append(
            {
                "zone_id": values["zone_id"],
                "price_zone_group_id": values["price_zone_group_id"],
                "zone_name": values["zone_name"],
                "raw_aliases": values["raw_aliases"],
                "is_dry_ice": dry == "Y",
            }
        )
    if errors:
        raise DatasetValidationError("zones", errors)
    return ParsedDataset(kind="zones", rows=rows)


def parse_allowed_boxes(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, ALLOWED_BOX_FIELDS)
    errors: list[RowError] = []
    rows: list[dict] = []
    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("zone_id", "box_id"):
            _require(values[key], row=row_no, column=key, errors=errors)
        rows.append({"zone_id": values["zone_id"], "box_id": values["box_id"]})
    if errors:
        raise DatasetValidationError("allowed_boxes", errors)
    return ParsedDataset(kind="allowed_boxes", rows=rows)


def parse_volume_map(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, VOLUME_MAP_FIELDS)
    errors: list[RowError] = []
    rows: list[dict] = []
    seen: dict[tuple, int] = {}
    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in VOLUME_MAP_FIELDS:
            _require(values[key.key], row=row_no, column=key.key, errors=errors)
        key = (
            values["supplier_id"],
            values["price_zone_group_id"],
            values["box_id"],
        )
        if key in seen:
            errors.append(RowError(row_no, "box_id", f"与第{seen[key]}行体积档映射重复"))
        else:
            seen[key] = row_no
        rows.append(
            {
                "supplier_id": values["supplier_id"],
                "price_zone_group_id": values["price_zone_group_id"],
                "box_id": values["box_id"],
                "volume_band_id": values["volume_band_id"],
            }
        )
    if errors:
        raise DatasetValidationError("volume_map", errors)
    return ParsedDataset(kind="volume_map", rows=rows)


def parse_packing(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mapping = resolve_header(header, PACKING_FIELDS)
    errors: list[RowError] = []
    rows: list[dict] = []
    seen: dict[tuple, int] = {}
    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        for key in ("supplier_id", "zone_id", "box_id", "scheme_id", "sap_code", "evidence"):
            _require(values[key], row=row_no, column=key, errors=errors)
        _positive(
            values["qty_per_box"],
            row=row_no,
            column="qty_per_box",
            errors=errors,
            integer=True,
        )
        key = (
            values["supplier_id"],
            values["zone_id"],
            values["box_id"],
            values["scheme_id"],
            values["sap_code"],
        )
        if key in seen:
            errors.append(RowError(row_no, "sap_code", f"与第{seen[key]}行适配组合重复"))
        else:
            seen[key] = row_no
        rows.append(
            {
                "supplier_id": values["supplier_id"],
                "zone_id": values["zone_id"],
                "box_id": values["box_id"],
                "scheme_id": values["scheme_id"],
                "sap_code": values["sap_code"],
                "qty_per_box": values["qty_per_box"],
                "evidence": values["evidence"],
                "confirmed_by": values["confirmed_by"],
                "confirmed_at": values["confirmed_at"],
            }
        )
    if errors:
        raise DatasetValidationError("packing", errors)
    return ParsedDataset(kind="packing", rows=rows)


def parse_orders(header: list[str], data: list[list[str]]) -> ParsedDataset:
    mode, mapping = normalize_order_header(header)
    errors: list[RowError] = []
    rows: list[dict] = []
    required_keys = {field.key for field in ORDER_FIELDS if field.required}

    for row_no, raw in enumerate(data, start=1):
        values = {key: _cell(raw, index) for key, index in mapping.items()}
        if mode == "34":
            merged = values.pop("backup_merged", "")
            split = split_backup(merged)
            values["backup_receiver"] = split.name
            values["backup_contact"] = split.contact
            values["backup_need_review"] = split.need_review

        for key in required_keys:
            _require(values.get(key, ""), row=row_no, column=key, errors=errors)
        qty_text = values.get("qty", "")
        qty = _positive(qty_text, row=row_no, column="qty", errors=errors, integer=True)

        order_id = "|".join(
            values.get(key, "").strip() for key in ("plan_id", "center_id", "center_sap")
        )
        row = {field.key: values.get(field.key, "") for field in ORDER_FIELDS}
        row["qty"] = int(qty) if qty is not None else qty_text
        row["order_id"] = order_id
        row["backup_need_review"] = values.get("backup_need_review", False)
        rows.append(row)

    if errors:
        raise DatasetValidationError("orders", errors)
    return ParsedDataset(kind="orders", rows=rows, meta={"mode": mode})


def parse_dataset(kind: str, filename: str, content: bytes) -> ParsedDataset:
    header, data = read_table(filename, content)
    parsers = {
        "quotes": parse_quotes,
        "geo": parse_geo,
        "pv": parse_products,
        "cap": parse_capacity,
        "orders": parse_orders,
        "packing": parse_packing,
        "region": parse_region,
        "zones": parse_zones,
        "allowed_boxes": parse_allowed_boxes,
        "volume_map": parse_volume_map,
    }
    parser = parsers.get(kind)
    if parser is None:
        raise ValueError(f"未知数据集类型：{kind}")
    parsed = parser(header, data)
    if not parsed.rows:
        raise DatasetValidationError(kind, [RowError(0, "文件", "没有数据行")])
    return parsed


__all__ = [
    "DatasetValidationError",
    "ParsedDataset",
    "RowError",
    "parse_dataset",
]
