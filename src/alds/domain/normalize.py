"""温区与城市的归一化。纯函数，字典由调用方注入。"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from alds.domain.errors import DomainError
from alds.domain.models import Zone

_PARENS = re.compile(r"[（(][^）)]*[）)]")
_RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\s*[~\-]\s*(-?\d+(?:\.\d+)?)")
_DASHES = str.maketrans({"～": "-", "–": "-", "—": "-", "－": "-", "~": "~"})
_CLEAN = ("整车温控", "\n", "\r", "含温度记录", "°C", "°c", "℃", "度", " ")


def _format_bound(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def normalize_zone_key(raw: str) -> str | None:
    """把温区写法归一成 ``lo~hi``；无法识别返回 None。

    支持 ``2-8℃`` / ``2℃~8℃`` / ``负25-负15℃`` / 字面 ``-25~-15``。
    """
    if raw is None:
        return None
    text = _PARENS.sub("", str(raw))
    for token in _CLEAN:
        text = text.replace(token, "")
    text = text.replace("负", "-")
    text = text.translate(_DASHES)
    match = _RANGE.fullmatch(text)
    if match is None:
        return None
    a, b = Decimal(match.group(1)), Decimal(match.group(2))
    lo, hi = (a, b) if a <= b else (b, a)
    return f"{_format_bound(lo)}~{_format_bound(hi)}"


def split_zone_raw(raw: str) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in str(raw).replace("｜", "|").split("|") if part.strip()]


@dataclass
class ZoneRegistry:
    _by_key: dict[str, Zone] = field(default_factory=dict)

    @classmethod
    def build(cls, zones: Iterable[tuple[Zone, Iterable[str]]]) -> ZoneRegistry:
        registry = cls()
        for zone, aliases in zones:
            registry.add(zone, aliases)
        return registry

    def add(self, zone: Zone, aliases: Iterable[str] = ()) -> None:
        keys = {normalize_zone_key(zone.name), *(normalize_zone_key(a) for a in aliases)}
        for key in keys:
            if key:
                self._by_key[key] = zone

    def resolve(self, raw: str) -> Zone | None:
        key = normalize_zone_key(raw)
        if key is None:
            return None
        zone = self._by_key.get(key)
        if zone is None:
            return None
        if "干冰" in str(raw) and not zone.is_dry_ice:
            return Zone(
                zone_id=zone.zone_id,
                price_zone_group_id=zone.price_zone_group_id,
                name=zone.name,
                is_dry_ice=True,
            )
        return zone


def normalize_city(raw: str, region_dict: Mapping[str, str]) -> str:
    """城市归一：精确 → 去「市」→ 加「市」→ 省级报错 → 未登记报错。"""
    city = str(raw or "").strip()
    if not city:
        raise DomainError("CITY_EMPTY", "城市为空，红级阻断该票")
    if city in region_dict:
        return region_dict[city]

    if city.endswith("市") and len(city) > 2:
        stripped = city[:-1]
        if stripped in region_dict:
            return region_dict[stripped]
        return stripped

    with_city = f"{city}市"
    if with_city in region_dict:
        return region_dict[with_city]

    if "省" in city or "自治区" in city:
        raise DomainError("PROVINCE_LEVEL_NOT_CITY", "填到了省级而非地级市，红级阻断该票")
    raise DomainError("CITY_UNMAPPED", f"城市未登记在区域字典：{city}")


__all__ = [
    "ZoneRegistry",
    "normalize_city",
    "normalize_zone_key",
    "split_zone_raw",
]
