"""Single-carton preference for automatic cost recommendations."""

from copy import deepcopy
from unittest.mock import patch

import pytest

from alds.application import packing_service as packing
from alds.domain.packing3d.geometry import Row


def _box(name: str, price: int, dimensions: tuple[int, int, int], **rule: int) -> Row:
    return dict(
        box_type=name,
        cost_minor=price,
        size=tuple(d * 100 for d in dimensions),
        rule=rule,
        limits={},
    )


def _request(items: list[Row], boxes: list[Row], alpha: str = "1") -> Row:
    return dict(
        items=items, bins=boxes, temperature="T", strategy="cost", alpha=alpha, max_containers=5
    )


@pytest.mark.parametrize("compare", [False, True])
def test_35_piece_mixed_order_stops_at_lowest_verified_single_price(compare: bool) -> None:
    # The joint search used to stop at 70 L although a 28 L layout exists.
    items = [
        dict(line=sap, sap_code=sap, qty=n, size=size, rotations=["XYZ", "YXZ"])
        for sap, n, size in [
            ("A", 4, (17300, 13500, 1000)),
            ("B", 4, (17300, 13500, 1000)),
            ("C", 27, (3500, 3500, 6600)),
        ]
    ]
    boxes = [
        _box("130L", 315400, (461, 629, 465)),
        _box("28L", 211650, (297, 297, 280)),
        _box("56L", 240700, (375, 375, 365)),
        _box("70L", 286350, (490, 360, 360)),
        _box("97L", 286350, (460, 478, 447)),
    ]
    req = _request(items, boxes)
    if compare:
        req["compare_multi_box_cost"] = True
    before = deepcopy(req)
    with patch.object(packing, "pack_containers", wraps=packing.pack_containers) as native:
        result = packing.solve(req)
    assert req == before
    assert result["status"] == "FEASIBLE"
    (box,) = result["bins"]
    assert box["box_type"] == "28L"
    assert box["metrics"]["packed_count"] == 35
    assert box["checks"]["top_loading"] == "PASS"
    native.assert_called_once()
    assert native.call_args.kwargs["max_containers"] == 1
    assert [b["box_type"] for b in native.call_args.args[0]] == ["28L"]


def test_screening_uses_net_volume_allowed_directions_and_combined_sap_limits() -> None:
    items = [
        dict(
            line=line, sap_code="A", size=(2000, 1000, 1000), qty=1, rotations=["XYZ"], weight_g=50
        )
        for line in ("1", "2")
    ]
    req = _request(
        items,
        [
            _box("costlier", 51, (20, 20, 14)),
            _box("volume", 1, (20, 20, 12)),
            _box("orientation", 2, (10, 50, 10)),
            dict(_box("cap", 3, (20, 20, 20)), limits={"A": 1}),
            _box("payload", 4, (20, 20, 20), max_payload_g=99),
            _box("exact", 50, (20, 25, 10), max_payload_g=100),
        ],
        alpha="0.8",
    )
    with patch.object(packing, "pack_containers", wraps=packing.pack_containers) as native:
        result = packing.solve(req)
    assert [b["box_type"] for b in result["bins"]] == ["exact"]
    native.assert_called_once()
    assert [b["box_type"] for b in native.call_args.args[0]] == ["exact"]


@pytest.mark.parametrize("compare", [True, False])
def test_multi_carton_fallback_keeps_stock_excluded_from_single_screen(compare: bool) -> None:
    items = [dict(line="1", sap_code="A", size=(1000, 1000, 1000), qty=3, rotations=["XYZ"])]
    req = _request(items, [_box("small", 5, (20, 10, 10))])
    result = packing.solve(dict(req, compare_multi_box_cost=compare))
    assert [len(b["placements"]) for b in result["bins"]] == [2, 1]


def test_single_timeout_does_not_block_the_next_carton_or_start_a_split() -> None:
    item = dict(line="1", sap_code="A", size=(1000, 1000, 1000), qty=2, rotations=["XYZ"])
    boxes = [_box("a", 1, (20, 10, 10)), _box("b", 5, (30, 10, 10))]
    native = packing.pack_containers

    def search(stock, items, seconds, **options):
        assert options["max_containers"] == 1 and 0 < seconds < 2
        if stock[0]["box_type"] == "a":
            return "UNKNOWN", []
        return native(stock, items, seconds, **options)

    with patch.object(packing, "pack_containers", side_effect=search):
        answer = packing.solve(_request([item], boxes))
    assert [b["box_type"] for b in answer["bins"]] == ["b"]


def test_optional_comparison_timeout_keeps_the_verified_single() -> None:
    item = dict(line="1", sap_code="A", size=(1000, 1000, 1000), qty=2, rotations=["XYZ"])
    boxes = [_box("small", 1, (10, 10, 10)), _box("large", 5, (20, 10, 10))]
    native = packing.pack_containers

    def search(stock, items, seconds, **options):
        if options["max_containers"] > 1:
            return "UNKNOWN", []
        return native(stock, items, seconds, **options)

    with patch.object(packing, "pack_containers", side_effect=search) as calls:
        answer = packing.solve(dict(_request([item], boxes), compare_multi_box_cost=True))
    assert [call.kwargs["max_containers"] for call in calls.call_args_list] == [1, 5]
    assert [b["box_type"] for b in answer["bins"]] == ["large"]
