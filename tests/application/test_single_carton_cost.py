"""A single native freight objective covers one carton and mixed stock."""

from copy import deepcopy
from unittest.mock import patch

import pytest
from packvium import Packer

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
    return dict(items=items, bins=boxes, temperature="T", alpha=alpha, max_containers=5)


@pytest.mark.parametrize("alpha", ["0.8", "1"])
def test_two_cheaper_cartons_win_even_when_a_single_carton_fits(alpha: str) -> None:
    items = [dict(line="1", sap_code="A", size=(8000,) * 3, rotations=["XYZ", "YXZ"], qty=2)]
    boxes = [_box("S", 60000, (100, 100, 100)), _box("L", 200000, (200, 100, 100))]
    request = _request(items, boxes, alpha)
    original = deepcopy(request)
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        result = packing.solve(request)
    assert request == original
    assert [b["box_type"] for b in result["bins"]] == ["S", "S"]
    assert result["termination"] == "complete"
    assert result["optimality"]["code"] in {"proven_optimal", "not_proven"}
    assert result["optimality"]["lower_bound"][1] <= 120000
    native.assert_called_once()
    packer, products, stock = native.call_args.args
    assert packer.solution_scorer is None
    assert packer.config.objective == "lowest_cost"
    assert packer.config.effort_budget is not None
    assert [c.id for c in stock] == ["S", "L"]


@pytest.mark.parametrize("extra_edge", [None, 106, 107])
def test_unused_expensive_box_does_not_change_the_cheapest_split(extra_edge: int | None) -> None:
    # Each L can hold one A next to one B, for 4 × 155 yuan. The optional XL costs
    # more than the full bill, even when its usable volume exceeds the item volume.
    items = [
        dict(line=sap, sap_code=sap, qty=4, size=size, rotations=["XYZ", "YXZ"])
        for sap, size in [("A", (7000, 4000, 7000)), ("B", (4000, 2000, 6000))]
    ]
    boxes = [_box("L", 155000, (80, 60, 80)), _box("S", 100000, (50, 60, 80))]
    if extra_edge is not None:
        boxes.append(_box("XL", 1000000, (extra_edge,) * 3))
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        result = packing.solve(_request(items, boxes, "0.8"))
    native.assert_called_once()
    assert [c.id for c in native.call_args.args[2]] == [b["box_type"] for b in boxes]
    assert [b["box_type"] for b in result["bins"]] == ["L"] * 4
    assert sum(b["metrics"]["packed_count"] for b in result["bins"]) == 8


def test_an_exact_fit_keeps_native_proof_and_shows_no_larger_price_gap() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, qty=1, rotations=["XYZ"])
    result = packing.solve(_request([item], [_box("B", 12345, (10, 10, 10))]))
    assert result["optimality"]["code"] == "proven_optimal"
    assert result["optimality"]["lower_bound"][1] == 12345
    assert "gap_key" not in result["optimality"]


def test_manual_billing_never_fills_unused_cartons_by_fabricating_item_limits() -> None:
    items = [dict(line="1", sap_code="A", size=(8000,) * 3, rotations=["XYZ", "YXZ"], qty=4)]
    box = _box("L", 200000, (200, 100, 100))
    result = packing.solve(dict(bins=[box] * 3, items=items, alpha="0.8", temperature="T"))
    assert result["status"] == "UNKNOWN"
    assert "指定" in result["message"]
    assert not result["bins"]


def test_35_piece_mixed_order_can_use_cheapest_28_litre_carton() -> None:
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
    result = packing.solve(_request(items, boxes))
    (box,) = result["bins"]
    assert box["box_type"] == "28L"
    assert box["metrics"]["packed_count"] == 35
    assert box["checks"]["top_loading"] == "PASS"


def test_hard_constraints_still_hold_with_all_candidate_cartons_present() -> None:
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
            _box("volume", 30, (20, 20, 12)),
            _box("orientation", 30, (10, 50, 10)),
            dict(_box("cap", 30, (20, 20, 20)), limits={"A": 1}),
            _box("payload", 30, (20, 20, 20), max_payload_g=99),
            _box("exact", 50, (20, 25, 10), reserved_height_mm=0),
        ],
        "0.8",
    )
    result = packing.solve(req)
    assert [b["box_type"] for b in result["bins"]] == ["exact"]


def test_p122_more_expensive_stock_does_not_displace_bx56() -> None:
    items = [
        dict(line=sap, sap_code=sap, qty=qty, size=dims, rotations=["XYZ", "YXZ"])
        for sap, qty, dims in [
            ("CN05-024", 6, (20000, 15000, 10000)),
            ("CN05-IBI363005", 9, (12000, 9000, 7000)),
            ("CN05-IBI363010", 12, (10000, 8000, 6000)),
        ]
    ]
    boxes = [
        _box("BX130", 390600, (507,) * 3),
        _box("BX28", 186000, (304,) * 3),
        _box("BX56", 241800, (383,) * 3),
        *[_box(f"E{edge}", edge * 1000, (edge,) * 3) for edge in range(520, 600, 10)],
    ]
    result = packing.solve(_request(items, boxes, "0.8"))
    assert [b["box_type"] for b in result["bins"]] == ["BX56"]
    assert result["optimality"]["code"] == "not_proven"
    assert result["optimality"]["gap_key"] == 1
    assert result["optimality"]["absolute_gap"] == 55800
