import pytest

from alds.domain.errors import DomainError
from alds.domain.models import Zone
from alds.domain.normalize import (
    ZoneRegistry,
    normalize_city,
    normalize_zone_key,
    split_zone_raw,
)


@pytest.mark.parametrize(
    ("raw", "key"),
    [
        ("2-8℃", "2~8"),
        ("2℃~8℃", "2~8"),
        ("2～8", "2~8"),
        ("0-30℃(含温度记录)", "0~30"),
        ("负25-负15℃", "-25~-15"),
        ("-25~-15", "-25~-15"),
        ("负20-负100℃（干冰）", "-100~-20"),
        ("常温", None),
        ("", None),
    ],
)
def test_normalize_zone_key(raw: str, key: str | None) -> None:
    assert normalize_zone_key(raw) == key


def test_zone_registry_and_split() -> None:
    zone = Zone("Z_2_8", "G1", "2-8℃")
    registry = ZoneRegistry.build([(zone, ["2℃~8℃", "2～8"])])
    assert registry.resolve("2-8 ℃").zone_id == "Z_2_8"
    assert registry.resolve("15-25℃") is None
    assert split_zone_raw("2-8℃|15-25℃") == ["2-8℃", "15-25℃"]


def test_dry_ice_marked_from_raw() -> None:
    zone = Zone("Z_NEG", "G1", "负20-负100℃")
    registry = ZoneRegistry.build([(zone, [])])
    resolved = registry.resolve("负20-负100℃（干冰）")
    assert resolved is not None and resolved.is_dry_ice


def test_city_normalization() -> None:
    region = {"苏州": "苏州", "北京市": "北京", "楚雄彝族自治州": "楚雄彝族自治州"}
    assert normalize_city("苏州", region) == "苏州"
    assert normalize_city("苏州市", region) == "苏州"
    assert normalize_city("北京", region) == "北京"
    assert normalize_city("楚雄市", region) == "楚雄"

    with pytest.raises(DomainError) as exc:
        normalize_city("", region)
    assert exc.value.code == "CITY_EMPTY"

    with pytest.raises(DomainError) as exc:
        normalize_city("江苏省", region)
    assert exc.value.code == "PROVINCE_LEVEL_NOT_CITY"

    with pytest.raises(DomainError) as exc:
        normalize_city("火星", region)
    assert exc.value.code == "CITY_UNMAPPED"
