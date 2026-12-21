"""Price-driven selection and fixed carton verification share each unit's item limit."""

import json
from decimal import Decimal

import pytest

from alds.application import packing_service as packing
from alds.domain.packing import VolumeRuleConfig


def _request(count: int, fixed: int | None = None) -> dict:
    ctx = dict(
        cfg=VolumeRuleConfig(),
        geo_by_zone={"cold": {("A", "S"): {"inner": (500, 500, 500)}}},
        products={"P": dict(sap_code="P", length_mm=400, width_mm=400, height_mm=400)},
        alpha="0.8",
        limits={},
    )
    unit = dict(
        unit_id="cold",
        group_id="cold",
        zone_id="cold",
        origin_city="苏州",
        dest_city="北京",
        qty=count,
        lines=[dict(line_no=1, sap_code="P", qty=1), dict(line_no=2, sap_code="P", qty=count - 1)],
    )
    if fixed is not None:
        return packing.problem(ctx, unit, "A", [dict(box_id="S", n=fixed)])
    rates = {("A", "cold", "S", "苏州", "北京"): {"price": Decimal("10")}}
    return packing.selection_problem(ctx, unit, "A", ctx["geo_by_zone"]["cold"], rates)


@pytest.mark.parametrize("fixed", [None, 12])
def test_nonempty_boxes_can_exceed_five(fixed: int | None) -> None:
    answer = packing.solve(_request(12, fixed))
    assert answer["status"] == "FEASIBLE"
    assert len(answer["bins"]) == 12
    assert all(len(b["placements"]) == 1 for b in answer["bins"])


def test_limit_large_bills_before_expanding_stock_or_calling_packvium() -> None:
    assert not _request(3, fixed=4)
    request = _request(50_000, fixed=50_000)
    assert request and len(json.dumps(request)) < 2000
    assert packing.solve(_request(50_001))["status"] == "UNKNOWN"
