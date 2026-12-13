"""Canonical user-facing contracts. Legacy codes are confined to migration."""

import re
from collections import defaultdict
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from math import prod

from alds.domain.temperature import zone_key_from_raw
from alds.shared.errors import AppError

TEMPERATURES = ("2-8℃", "15-25℃", "20-25℃", "20-30℃", "-25至-15℃", "0-30℃", "干冰")
FIELDS = {
    "quotes": {
        "supplier_id": "供应商",
        "temperature": "适用温区",
        "volume_range": "计价容积（L）",
        "origin_city": "始发城市",
        "dest_city": "目的城市",
        "unit_price": "单价（元/箱）",
    },
    "geo": {
        "supplier_id": "供应商",
        "box_id": "箱型",
        "billing_volume_l": "计价容积（L）",
        "inner_l_mm": "内长（mm）",
        "inner_w_mm": "内宽（mm）",
        "inner_h_mm": "内高（mm）",
        "temperature": "适用温区",
    },
    "pv": {
        "sap_code": "药物SAP编码",
        "length_mm": "长度（mm）",
        "width_mm": "宽度（mm）",
        "height_mm": "高度（mm）",
    },
    "cap": {
        "supplier_id": "供应商",
        "box_id": "箱型",
        "sap_code": "药物SAP编码",
        "max_qty": "最大装箱数量",
    },
}
PV_ALIASES = {
    "药物描述": "name",
    "药物名称": "name",
    "药品/物料名称": "name",
    "默认存储温区": "temperature",
    "存储温区": "temperature",
    "物料编码": "sap_code",
    "长（mm）": "length_mm",
    "宽（mm）": "width_mm",
    "高（mm）": "height_mm",
}
CORE = ("quotes", "geo", "pv")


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


def bounds(value: str) -> tuple[Decimal, Decimal]:
    if not re.fullmatch(r"\d+(?:\.\d+)?-\d+(?:\.\d+)?", value):
        raise ValueError("使用 0-15 形式的闭区间")
    low, high = map(Decimal, value.split("-"))
    if low > high:
        raise ValueError("下限不能超过上限")
    return low, high


def validate(
    kind: str, rows: list[dict[str, str]], temperatures: Sequence[str] = TEMPERATURES
) -> None:
    if kind not in FIELDS:
        return
    allowed = set(temperatures)
    intervals: dict[tuple[str, ...], list[tuple[Decimal, Decimal, int]]] = defaultdict(list)
    for i, r in enumerate(rows, 2):
        for k, label in FIELDS[kind].items():
            v = r[k] = r[k].strip()
            try:
                if not v:
                    raise ValueError("不能为空")
                if k in ("supplier_id", "box_id", "sap_code") and len(v) > 128:
                    raise ValueError("标识符不得超过 128 个字符")
                if k == "box_id" and "," in v:
                    raise ValueError("箱型编码不能包含混箱分隔符英文逗号")
                if k == "temperature" and v not in allowed:
                    raise ValueError("每行只允许一个标准温区，请从模板下拉列表中选择")
                if k in ("origin_city", "dest_city"):
                    if v.endswith(("省", "自治区")):
                        raise ValueError("请填写具体城市")
                    r[k] = city(v)
                if k == "volume_range":
                    bounds(v)
                if k.endswith("_mm") or k in ("unit_price", "billing_volume_l", "max_qty"):
                    n = Decimal(v)
                    if (
                        not n.is_finite()
                        or n > Decimal("1e12")
                        or n < 0
                        or (not n and k != "unit_price")
                    ):
                        raise ValueError("数值无效")
                    if k == "max_qty" and not v.isdecimal():
                        raise ValueError("必须为正整数")
                    if k.endswith("_mm") and (n > 100000 or n * 100 != int(n * 100)):
                        raise ValueError("尺寸须不超过 100000 mm，最多两位小数")
                    if k == "unit_price" and n != n.quantize(Decimal(".01")):
                        raise ValueError("金额最多两位小数")
            except (ValueError, InvalidOperation) as exc:
                raise AppError(
                    "INVALID_MASTER",
                    f"第 {i} 行 {label}：{exc}",
                    422,
                    [{"row": i, "field": label, "value": v}],
                ) from exc
        if kind == "quotes":
            key = tuple(r[k] for k in ("supplier_id", "temperature", "origin_city", "dest_city"))
            intervals[(*key, r.get("box_ref", ""))].append((*bounds(r["volume_range"]), i))
    for group in intervals.values():
        group.sort()
        for a, b in zip(group, group[1:], strict=False):
            if a[1] >= b[0]:
                raise AppError("OVERLAPPING_RATES", f"第 {a[2]} 与 {b[2]} 行计价区间重叠", 422)


_DASHES = str.maketrans("−－﹣–—‐‑", "-------")
_NUMBER = r"([负-]?\s*[0-9]+(?:\.[0-9]+)?)"
_UNIT = r"(?:℃|°\s*[Cc]|度)?"
_INTERVAL = re.compile(rf"{_NUMBER}\s*{_UNIT}\s*(?:至|到|[-~～])\s*{_NUMBER}\s*{_UNIT}")


def _interval(value: str) -> tuple[str, str] | None:
    match = _INTERVAL.fullmatch(value.strip().translate(_DASHES))
    if not match:
        return None
    low, high = match.groups()
    return (re.sub(r"\s+", "", low).replace("负", "-"), re.sub(r"\s+", "", high).replace("负", "-"))


def zone_input(value: str) -> str:
    """Convert signed intervals into the engine's unambiguous negative-number syntax."""
    if value.strip() == "干冰":
        return "负20-负100℃（干冰）"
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
    if value in ("干冰", "负20-负100℃（干冰）"):
        return "干冰"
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
        key = zone_key_from_raw(zone_input(value))
        if not key or key in keys:
            raise AppError("TEMPERATURE_DUPLICATE", f"温区重复或与其他温区等价：{value}", 422)
        keys.add(key)
        result.append(value)
    return result


def normalize_quote_rows(rows: list[dict[str, str]], filename: str) -> int:
    """Hand-entered CSV/XLSX quotes use the same spelling as the temperature dictionary."""
    parsed: dict[str, str] = {}
    rounded = 0
    for index, row in enumerate(rows, 2):
        raw = row["temperature"]
        if raw not in parsed:
            try:
                parsed[raw] = normalize_temperature(raw)
            except AppError as exc:
                raise AppError(
                    exc.code,
                    f"{filename} 第 {index} 行适用温区「{raw}」：{exc.message}",
                    422,
                    [{"row": index, "field": "适用温区", "value": raw}],
                ) from exc
        row["temperature"] = parsed[raw]
        volume = re.sub(r"\s*-\s*", "-", row["volume_range"].translate(_DASHES))
        row["volume_range"] = (
            f"{volume}-{volume}" if re.fullmatch(r"\d+(?:\.\d+)?", volume) else volume
        )
        try:
            price = Decimal(row["unit_price"])
            if price.is_finite() and 0 <= price <= Decimal("1e12"):
                amount = price.quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
                if amount != price:
                    row["unit_price"] = str(amount)
                    rounded += 1
        except InvalidOperation:
            # The usual validation reports malformed amounts with their row and column.
            pass
    return rounded
