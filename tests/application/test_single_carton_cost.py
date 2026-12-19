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
    req = _request(items, boxes, "0.8")
    result = packing.solve(req)
    assert [b["box_type"] for b in result["bins"]] == ["BX56"]
    # The cargo exceeds BX28's effective volume and two BX28 cost more.
    assert packing.minimum_cost_confirmed(req, result)
    assert "optimality" not in result


def test_unique_cheapest_carton_is_verified_alone_without_mutating_the_catalog() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, qty=2, rotations=["XYZ"])
    boxes = [_box("L", 200, (40,) * 3), _box("S", 100, (20,) * 3)]
    req = _request([item], boxes)
    before = deepcopy(req)
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        result = packing.solve(req)
    native.assert_called_once()
    assert req == before
    assert [(b.id, b.quantity) for b in native.call_args.args[2]] == [("S", 1)]
    assert result["bins"][0]["metrics"]["packed_count"] == 2
    assert "optimality" not in result


@pytest.mark.parametrize("status", ["UNKNOWN", "INFEASIBLE", "VALIDATION_FAILED"])
def test_unsuccessful_probe_does_not_spend_full_search_budget(status: str) -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, qty=2, rotations=["XYZ"])
    boxes = [_box("L", 200, (40,) * 3), _box("S", 100, (20,) * 3)]
    req = _request([item], boxes)
    full = dict(status="FEASIBLE")
    with patch.object(packing, "_solve_stock", side_effect=[dict(status=status), full]) as solve:
        assert packing.solve(req, 2) is full
    assert solve.call_args_list[0].args[0]["max_containers"] == 1
    full_req, remaining = solve.call_args_list[1].args
    assert full_req == req and 1.8 <= remaining <= 2


def test_equal_minimum_prices_use_original_search() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, qty=1, rotations=["XYZ"])
    boxes = [_box("L", 100, (40,) * 3), _box("S", 100, (20,) * 3)]
    req = _request([item], boxes)
    with patch.object(packing, "_solve_stock", wraps=packing._solve_stock) as solve:
        packing.solve(req)
    solve.assert_called_once_with(req, 2)


def test_side_turn_can_win_cheaper_carton_but_never_override_an_upright_rule() -> None:
    from alds.domain.packing3d.layers import DEFAULT_ROTATIONS, UPRIGHT

    item = dict(line="1", sap_code="A", size=(5000, 3000, 1000), qty=1, rotations=DEFAULT_ROTATIONS)
    boxes = [_box("narrow", 100, (50, 10, 30)), _box("wide", 200, (50, 30, 30))]
    req = _request([item], boxes)
    (best,) = packing.solve(req)["bins"]
    assert best["box_type"] == "narrow"
    assert best["placements"][0]["rotation"] == "XZY"
    (locked,) = packing.solve(_request([dict(item, rotations=UPRIGHT)], boxes))["bins"]
    assert locked["box_type"] == "wide"
    assert not packing.minimum_cost_confirmed(req, dict(status="FEASIBLE", bins=[locked]))
    fixed = dict(items=[item], bins=[boxes[0]], temperature="T", alpha="1")
    assert packing.solve(fixed)["status"] == "FEASIBLE"
    vertical = _box("vertical", 100, (30, 10, 50))
    assert not packing.solve(dict(fixed, bins=[vertical]))["bins"]


def test_more_expensive_expanded_result_cannot_replace_verified_bill() -> None:
    from alds.domain.packing3d.layers import DEFAULT_ROTATIONS

    item = dict(line="1", sap_code="A", size=(1000, 1000, 1000), qty=2, rotations=DEFAULT_ROTATIONS)
    req = _request([item], [_box("S", 60, (10, 10, 10)), _box("L", 200, (20, 20, 20))])
    baseline = dict(status="FEASIBLE", bins=[dict(box_type="S")] * 2)
    expanded = dict(status="FEASIBLE", bins=[dict(box_type="L")])
    with patch.object(packing, "_search", side_effect=[baseline, expanded]) as search:
        assert packing.solve(req) == baseline
    assert search.call_count == 2


@pytest.mark.parametrize(("limit", "expected"), [(None, "28L"), (49, "56L")])
def test_cibi363a103_hangzhou_verifies_lowest_rate_first(limit: int | None, expected: str) -> None:
    from alds.domain.packing3d.layers import DEFAULT_ROTATIONS

    items = [
        dict(line=sap, sap_code=sap, qty=qty, size=dims, rotations=DEFAULT_ROTATIONS)
        for sap, qty, dims in [
            ("CN04-011", 50, (5300, 3800, 7600)),
            ("CN04-IBI363009", 20, (6500, 5200, 8500)),
            ("CN05-IBI363002", 2, (7400, 5800, 7600)),
            ("CN05-IBI363012", 10, (11800, 2300, 10900)),
        ]
    ]
    boxes = [
        _box("130L", 190900, (461, 629, 465)),
        _box("28L", 132800, (297, 297, 280)),
        _box("56L", 141100, (375, 375, 365)),
        _box("70L", 170150, (490, 360, 360)),
        _box("97L", 170150, (460, 478, 447)),
    ]
    if limit is not None:
        boxes.insert(0, _box("1000L", 500000, (1000, 1000, 1000)))
        boxes[2]["limits"] = {"CN04-011": limit}
    req = dict(_request(items, boxes, "0.8"), max_containers=82)
    result = packing.solve(req)
    assert packing.minimum_cost_confirmed(req, result)
    (box,) = result["bins"]
    assert box["box_type"] == expected
    assert box["metrics"]["packed_count"] == 82
    assert box["checks"]["top_loading"] == "PASS"


@pytest.mark.parametrize(("selection", "expected"), [(["XL"], ["M"]), (["S", "S"], ["S", "S"])])
def test_verified_intermediate_price_competes_with_full_catalog(
    selection: list[str], expected: list[str]
) -> None:
    items = [dict(line="1", sap_code="A", size=(1000,) * 3, qty=2, rotations=["XYZ"])]
    boxes = [_box("XL", 400, (50,) * 3), _box("M", 250, (40,) * 3), _box("S", 100, (30,) * 3)]
    req = _request(items, boxes)
    answers = [
        dict(status="UNKNOWN", bins=[]),
        dict(status="FEASIBLE", bins=[dict(box_type="M")], optimality={"code": "proven_optimal"}),
        dict(status="FEASIBLE", bins=[dict(box_type=key) for key in selection]),
    ]
    with patch.object(packing, "_solve_stock", side_effect=answers) as probe:
        result = packing.solve(req)
    assert [b["box_type"] for b in result["bins"]] == expected
    assert "optimality" not in result
    assert not packing.minimum_cost_confirmed(req, result)
    assert [[b["box_type"] for b in call.args[0]["bins"]] for call in probe.call_args_list] == [
        ["S"],
        ["M"],
        ["XL", "M", "S"],
    ]
