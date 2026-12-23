"""业务主数据的列、业务键、取值校验和温区归一。"""

import re
from collections.abc import Sequence
from contextlib import suppress
from decimal import Decimal, InvalidOperation
from math import prod

from alds.domain.temperature import zone_key_from_raw
from alds.shared.errors import AppError

TEMPERATURES = ("2-8℃", "15-25℃", "-25至-15℃", "20-25℃", "20-30℃", "0-30℃", "干冰")
CORE = ("quotes", "geo", "pv")
FIELDS = {
    "pv": {
        "sap_code": "物料编码",
        "name": "药品/物料名称",
        "temperature": "默认存储温区",
        "length_mm": "长（mm）",
        "width_mm": "宽（mm）",
        "height_mm": "高（mm）",
    },
    "geo": {
        "supplier_id": "供应商",
        "box_id": "箱型",
        "inner_l_mm": "长（mm）",
        "inner_w_mm": "宽（mm）",
        "inner_h_mm": "高（mm）",
        "temperature": "适用温区",
        "enabled": "是否启用",
    },
    "quotes": {
        "supplier_id": "供应商",
        "origin_city": "起始城市",
        "dest_city": "目的城市",
        "temperature": "运输温区",
        "box_id": "箱型",
        "unit_price": "价格（元/箱）",
        "duration_hours": "时效（h）",
    },
    "cap": {
        "supplier_id": "供应商",
        "box_id": "箱型",
        "sap_code": "药物SAP编码",
        "max_qty": "最大装箱数量",
    },
}
KEYS = {
    "pv": ("sap_code",),
    "geo": ("supplier_id", "box_id", "temperature"),
    "quotes": ("supplier_id", "origin_city", "dest_city", "temperature", "box_id"),
    "zones": ("zone_id",),
    "cap": ("supplier_id", "box_id", "sap_code"),
}
ALIASES = {
    "geo": {"内长（mm）": "inner_l_mm", "内宽（mm）": "inner_w_mm", "内高（mm）": "inner_h_mm"},
    "quotes": {
        "物流承运商": "supplier_id",
        "箱型规格": "box_id",
        "价格（元）": "unit_price",
        "时效": "duration_hours",
    },
}


def business_key(kind: str, row: dict[str, str]) -> tuple[str, ...]:
    return tuple(row[field] for field in KEYS[kind])


def city(value: str) -> str:
    return value[:-1] if len(value) > 2 and value.endswith("市") else value


def dims(row: dict[str, str]) -> tuple[Decimal, ...]:
    return tuple(
        Decimal(row[k])
        for k in (
            ("length_mm", "width_mm", "height_mm")
            if "sap_code" in row
            else ("inner_l_mm", "inner_w_mm", "inner_h_mm")
        )
    )


def liters(row: dict[str, str]) -> Decimal:
    return prod(dims(row), start=Decimal(1)) / 1000000


def normalized_row(kind: str, row: dict[str, str]) -> dict[str, str]:
    result = {k: row.get(k, "").strip() for k in FIELDS[kind]}
    if kind == "geo" and "enabled" not in row:
        result["enabled"] = "1"
    if result.get("supplier_id") == "中集":
        result["supplier_id"] = "中集冷云"
    if kind == "quotes":
        for k in ("origin_city", "dest_city"):
            result[k] = city(result[k])
    if "temperature" in result:
        # Custom dictionary labels and malformed input must survive preview.
        with suppress(AppError):
            result["temperature"] = normalize_temperature(result["temperature"])
    return result


def validate(
    kind: str,
    rows: list[dict[str, str]],
    temperatures: Sequence[str] = TEMPERATURES,
    *,
    pending_durations: set[tuple[str, ...]] | None = None,
) -> None:
    allowed = set(temperatures)
    seen: dict[tuple[str, ...], int] = {}
    for i, row in enumerate(rows, 2):
        row_key = business_key(kind, row)
        for k, label in FIELDS[kind].items():
            v = row[k]
            try:
                if not v:
                    if k.endswith("_mm"):
                        continue
                    if k == "duration_hours" and pending_durations and row_key in pending_durations:
                        continue
                    raise ValueError("不能为空")
                if len(v) > 256:
                    raise ValueError("字段过长")
                if k in ("supplier_id", "box_id", "sap_code") and (len(v) > 128 or v == "*"):
                    raise ValueError("标识符无效")
                if k == "box_id" and "," in v:
                    raise ValueError("箱型编码不能包含混箱分隔符英文逗号")
                if k == "enabled" and v not in ("0", "1"):
                    raise ValueError("是否启用须为 1 或 0")
                if k == "temperature" and v not in allowed:
                    raise ValueError("请选择温区字典中已启用的温区")
                if k in ("origin_city", "dest_city") and v.endswith(("省", "自治区")):
                    raise ValueError("请填写具体城市")
                if k.endswith(("_mm", "_hours")) or k in ("unit_price", "max_qty"):
                    n = Decimal(v)
                    if (
                        not n.is_finite()
                        or n > Decimal("1e12")
                        or n < 0
                        or n.as_tuple().exponent not in range(-32, 13)
                    ):
                        raise ValueError("数值无效")
                    if not n and not k.endswith("_mm"):
                        raise ValueError("必须大于零")
                    if k == "unit_price" and n != n.quantize(Decimal(".001")):
                        raise ValueError("单价最多三位小数")
                    if k == "max_qty" and not v.isdecimal():
                        raise ValueError("必须为正整数")
                    if k.endswith("_mm") and (n > 100000 or n * 100 != int(n * 100)):
                        raise ValueError("尺寸须不超过 100000 mm，最多两位小数")
            except (ValueError, InvalidOperation) as exc:
                raise AppError(
                    "INVALID_MASTER",
                    f"第 {i} 行 {label}：{exc}",
                    422,
                    [{"row": i, "field": label, "value": v}],
                ) from exc
        if row_key in seen:
            raise AppError(
                "DATASET_DUPLICATE_KEY",
                f"第 {i} 行与第 {seen[row_key]} 行业务键重复：" + " / ".join(row_key),
                422,
            )
        seen[row_key] = i


def normalized_limits(rows: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    limits = [normalized_row("cap", row) for row in rows]
    validate("cap", limits)
    return limits


_DASHES = str.maketrans("−－﹣–—‐‑", "-------")
_NUMBER = r"([负-]?\s*[0-9]+(?:\.[0-9]+)?)"
_UNIT = r"(?:℃|°\s*[Cc]|度)?"
_INTERVAL = re.compile(rf"{_NUMBER}\s*{_UNIT}\s*(?:至|到|[-~～])\s*{_NUMBER}\s*{_UNIT}")
_DRY_ICE_SUFFIX = re.compile(r"[（(]\s*干\s*冰\s*[）)]\s*$")


def _interval(value: str) -> tuple[str, str] | None:
    match = _INTERVAL.fullmatch(value.strip().translate(_DASHES))
    if not match:
        return None
    low, high = match.groups()
    return (re.sub(r"\s+", "", low).replace("负", "-"), re.sub(r"\s+", "", high).replace("负", "-"))


def _is_dry_ice(value: str) -> bool:
    if value.strip() == "干冰":
        return True
    marker = _DRY_ICE_SUFFIX.search(value)
    return marker is not None and _interval(value[: marker.start()]) is not None


def zone_input(value: str) -> str:
    """Convert signed intervals into the engine's unambiguous negative-number syntax."""
    if _is_dry_ice(value):
        return "干冰"
    bounds_pair = _interval(value)
    if bounds_pair:
        return "~".join(v.replace("-", "负") for v in bounds_pair)
    return value


def _number_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def normalize_temperature(raw: str) -> str:
    value = raw.strip()
    if _is_dry_ice(value):
        return "干冰"
    if value == "-15~-25℃":
        return "-25至-15℃"
    pair = _interval(value) if len(value) <= 40 else None
    if not pair:
        raise AppError("TEMPERATURE_INVALID", "请填写单个温度范围，如 2-8℃、-25至-15℃，或干冰", 422)
    low, high = map(Decimal, pair)
    if low >= high:
        raise AppError("TEMPERATURE_INVALID", "温区下限必须小于上限", 422)
    return _number_text(low) + ("至" if low < 0 else "-") + _number_text(high) + "℃"


def normalize_temperatures(values: list[str]) -> list[str]:
    if not values:
        raise AppError("TEMPERATURE_EMPTY", "至少保留一个适用温区", 422)
    result = []
    keys = set()
    for raw in values:
        value = normalize_temperature(raw)
        key = zone_key_from_raw(zone_input(value)) or value
        if not key or key in keys:
            raise AppError("TEMPERATURE_DUPLICATE", f"温区重复或与其他温区等价：{value}", 422)
        keys.add(key)
        result.append(value)
    return result


def default_zone(label: str, number: int) -> dict[str, str]:
    pair = _interval(label)
    return dict(
        zone_id=f"Z{number:02d}",
        temperature=label,
        name={"2-8℃": "冷藏", "15-25℃": "控温", "-25至-15℃": "深冷"}.get(label, label),
        low=pair[0] if pair else "",
        high=pair[1] if pair else "",
        note="不同温区分箱运输",
        enabled="1",
    )


def validated_dimensions(values: dict[str, str]) -> dict[str, str]:
    dimensions = {}
    for key in ("length_mm", "width_mm", "height_mm"):
        value = values.get(key, "").strip()
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", value) or not 0 < Decimal(value) <= 100000:
            raise AppError(
                "INVALID_DIMENSIONS",
                f"{FIELDS['pv'][key]}须大于 0 且不超过 100000，最多两位小数",
                422,
            )
        dimensions[key] = _number_text(Decimal(value))
    return dimensions
