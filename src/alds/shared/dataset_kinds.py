"""配套数据与基础字典的稳定类别。"""

from __future__ import annotations

from enum import StrEnum


class DatasetKind(StrEnum):
    QUOTES = "quotes"
    GEO = "geo"
    PV = "pv"
    CAP = "cap"
    ZONES = "zones"
    REGION = "region"
    ALLOWED_BOXES = "allowed_boxes"
    VOLUME_MAP = "volume_map"
    PACKING = "packing"
