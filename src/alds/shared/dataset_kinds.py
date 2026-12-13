"""主数据的稳定类别。"""

from __future__ import annotations

from enum import StrEnum


class DatasetKind(StrEnum):
    QUOTES = "quotes"
    GEO = "geo"
    PV = "pv"
    CAP = "cap"
