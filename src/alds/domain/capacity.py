"""箱型容量、体积推导与装箱（迁移期门面）。"""

from __future__ import annotations

from alds.domain.engine import choose_boxes, select_boxes
from alds.domain.packing import (
    build_box_geo_index,
    build_product_volume_index,
    build_ship_units_v2,
    capacities_for,
    capacity_volume_crosscheck,
    choose_boxes_with_volume,
    resolve_scope,
    units_zone_first,
    volume_prefilter,
)

__all__ = [
    "build_box_geo_index",
    "build_product_volume_index",
    "build_ship_units_v2",
    "capacity_volume_crosscheck",
    "capacities_for",
    "choose_boxes",
    "choose_boxes_with_volume",
    "resolve_scope",
    "select_boxes",
    "units_zone_first",
    "volume_prefilter",
]
