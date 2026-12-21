"""Regression checks across the ALDS request, solver and verified placement boundary."""

import pytest

from alds.application.packing_service import solve
from alds.domain.packing3d.geometry import Row, Size


def _solve(
    size: Size, items: list[Row], *, count: int = 1, limits: dict[str, int] | None = None
) -> Row:
    bins = [dict(box_type="B", size=size, limits=limits or {}, rule={}) for _ in range(count)]
    return solve(dict(bins=bins, items=items, alpha="1", temperature="2-8℃"))


@pytest.mark.parametrize(
    ("rotation", "dims"),
    [
        ("XYZ", (1001, 2013, 3029)),
        ("XZY", (1001, 3029, 2013)),
        ("YXZ", (2013, 1001, 3029)),
        ("YZX", (2013, 3029, 1001)),
        ("ZXY", (3029, 1001, 2013)),
        ("ZYX", (3029, 2013, 1001)),
    ],
)
def test_exact_fit_in_hundredths_of_a_millimetre(rotation: str, dims: Size) -> None:
    item = dict(line="1", sap_code="A", size=(1001, 2013, 3029), rotations=[rotation], qty=2)
    length, width, height = dims
    result = _solve((2 * length, width, height), [item])
    assert result["status"] == "FEASIBLE"
    (box,) = result["bins"]
    assert box["engine"] == "Packvium 1.13.0"
    rows = box["placements"]
    # Exact fit leaves only two adjacent positions regardless of loading order.
    assert sorted(r["position_mm"] for r in rows) == [[0, 0, 0], [length / 100, 0, 0]]
    for row in rows:
        assert row["rotation"] == rotation
        assert row["oriented_size_mm"] == [v / 100 for v in dims]


def test_stack_checks_cumulative_grams_and_layer_number() -> None:
    item = dict(
        line="1",
        sap_code="A",
        size=(1000,) * 3,
        rotations=["XYZ"],
        qty=3,
        weight_g=13,
        max_above_g=26,
        max_layers=3,
    )
    box = (1000, 1000, 3000)
    result = _solve(box, [item])
    assert result["status"] == "FEASIBLE"
    bottom, middle, top = result["bins"][0]["placements"]
    assert bottom["supported_by"] == ["FLOOR"]
    assert middle["supported_by"] == [bottom["instance_id"]]
    assert top["supported_by"] == [middle["instance_id"]]
    for change in ({"max_above_g": 25}, {"max_above_g": 0}, {"max_layers": 2}):
        rejected = _solve(box, [dict(item, **change)])
        assert rejected["status"] in {"INFEASIBLE", "UNKNOWN", "VALIDATION_FAILED"}
        assert rejected["bins"] == []


def test_even_an_ample_load_limit_cannot_authorize_a_bridge() -> None:
    # Neither strength nor 100% combined support authorizes bridging two packs.
    base = dict(
        line="1",
        sap_code="A",
        size=(1000, 1000, 2000),
        rotations=["XYZ"],
        qty=2,
        weight_g=13,
        max_layers=1,
        max_above_g=100,
    )
    top = dict(
        line="2",
        sap_code="B",
        size=(2000, 1000, 500),
        rotations=["XYZ"],
        qty=1,
        weight_g=10,
        max_above_g=0,
    )
    result = _solve((2000, 1000, 2500), [base, top])
    assert result["status"] in {"INFEASIBLE", "UNKNOWN", "VALIDATION_FAILED"}
    assert result["bins"] == []


def test_shared_sap_limit_preserves_line_identity_across_boxes() -> None:
    items = [
        dict(line=line, sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=2)
        for line in ("10", "20")
    ]
    size = (4000, 1000, 1000)
    assert _solve(size, items, limits={"A": 2})["status"] == "INFEASIBLE"
    result = _solve(size, items, count=2, limits={"A": 2})
    assert result["status"] == "FEASIBLE"
    assert [len(b["placements"]) for b in result["bins"]] == [2, 2]
    assert {r["instance_id"] for b in result["bins"] for r in b["placements"]} == {
        "10-1",
        "10-2",
        "20-1",
        "20-2",
    }


def test_no_partial_layout_when_every_axis_is_short_by_one_tick() -> None:
    items = [
        dict(line="1", sap_code="A", size=(6001,) * 3, rotations=["XYZ"], qty=1),
        dict(line="2", sap_code="B", size=(4000,) * 3, rotations=["XYZ"], qty=1),
    ]
    result = _solve((10000,) * 3, items)
    assert result["status"] in {"INFEASIBLE", "UNKNOWN"}
    assert result["bins"] == []


def test_same_product_split_lines_expand_large_grid() -> None:
    item = dict(sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=2500)
    items = [dict(item, line=line) for line in ("10", "20")]
    result = _solve((30000,) * 3, items)
    assert result["status"] == "FEASIBLE"
    (box,) = result["bins"]
    assert box["metrics"]["packed_count"] == 5000
    assert {p["instance_id"] for p in box["placements"]} == {
        f"{line}-{i}" for line in ("10", "20") for i in range(1, 2501)
    }


def test_compressed_grid_respects_single_support_and_stack_limits() -> None:
    item = dict(
        line="1",
        sap_code="A",
        size=(1000,) * 3,
        rotations=["XYZ", "YXZ"],
        qty=5000,
        weight_g=10,
        max_above_g=10,
        max_layers=2,
    )
    size = (50000, 50000, 4000)
    result = _solve(size, [item])
    assert result["status"] == "FEASIBLE"
    (box,) = result["bins"]
    rows = box["placements"]
    assert len(rows) == 5000
    for lower, upper in zip(rows[:2500], rows[2500:], strict=True):
        assert lower["supported_by"] == ["FLOOR"]
        assert upper["supported_by"] == [lower["instance_id"]]
        assert upper["position_mm"] == [*lower["position_mm"][:2], 10]
    assert _solve(size, [dict(item, qty=5001)])["status"] != "FEASIBLE"


def test_no_layout_if_only_possible_stack_has_unequal_footprints() -> None:
    items = [
        dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=6, max_layers=2),
        dict(line="2", sap_code="B", size=(3000, 2000, 1000), rotations=["XYZ"], qty=2),
    ]
    result = _solve((3000, 2000, 3000), items)
    assert result["status"] in {"INFEASIBLE", "UNKNOWN"}
    assert not result["bins"]


def test_native_layout_passing_explicit_horizontal_center_limit_is_accepted() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=4, weight_g=20)
    box = dict(box_type="B", size=(2000, 2000, 1000), limits={}, rule={"max_offset_mm": 0})
    result = solve(dict(bins=[box], items=[item], alpha="1", temperature="2-8℃"))
    assert result["status"] == "FEASIBLE"
    assert result["bins"][0]["metrics"]["center_of_gravity_mm"] == [10, 10, 5]


def test_floor_only_cubes_cannot_support_a_slab() -> None:
    items = [
        dict(line="a", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=9, max_layers=1),
        dict(
            line="b", sap_code="B", size=(3000, 3000, 1000), rotations=["XYZ"], qty=1, max_layers=2
        ),
    ]
    result = _solve((3000, 3000, 2000), items)
    assert result["status"] in {"INFEASIBLE", "UNKNOWN"}
    assert not result["bins"]


def test_misaligned_weight_never_moves_the_native_layout_to_pass_validation() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=1, weight_g=10)
    box = dict(box_type="B", size=(3000,) * 3, limits={}, rule={"max_offset_mm": 0})
    result = solve(dict(bins=[box], items=[item], alpha="1", temperature="T"))
    assert result["status"] == "VALIDATION_FAILED"
    assert result["bins"] == []


def test_slab_cannot_bridge_multiple_supports() -> None:
    items = [
        dict(line="a", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=9, weight_g=10),
        dict(
            line="b",
            sap_code="B",
            size=(3000, 3000, 1000),
            rotations=["XYZ"],
            qty=1,
            weight_g=10,
            max_above_g=5,
        ),
    ]
    result = _solve((3000, 3000, 2000), items)
    assert result["status"] in {"INFEASIBLE", "UNKNOWN"}
    assert not result["bins"]


def test_explicit_side_rotation_can_fit_four_packs_only_in_mixed_orientations() -> None:
    # Sample P112 fits BX28 only when its four items can turn independently.
    from alds.domain.packing3d.layers import ROTATIONS

    item = dict(line="1", sap_code="A", size=(25000, 18000, 12000), rotations=ROTATIONS, qty=4)
    result = _solve((30400,) * 3, [item])
    assert result["status"] == "FEASIBLE"
    rows = result["bins"][0]["placements"]
    assert {row["rotation"] for row in rows} == {"YZX", "ZYX"}
    assert all(row["supported_by"] == ["FLOOR"] for row in rows)
    upright = dict(item, rotations=["XYZ", "YXZ"])
    assert not _solve((30400,) * 3, [upright])["bins"]


@pytest.mark.parametrize("height", [1000, 2000])
def test_mixed_upright_turns_avoid_another_box_or_an_extra_layer(height: int) -> None:
    # A uniform grid can fit three per layer. Turning individual packs fits four.
    items = [
        dict(line=line, sap_code="A", size=(2000, 1000, 1000), rotations=["XYZ", "YXZ"], qty=2)
        for line in ("10", "20")
    ]
    box = dict(box_type="B", size=(3000, 3000, height), limits={}, rule={})
    req = dict(bins=[box], items=items, alpha="1", temperature="T", max_containers=2)
    result = solve(req)
    assert result["status"] == "FEASIBLE"
    (packed,) = result["bins"]
    rows = packed["placements"]
    assert {r["rotation"] for r in rows} == {"XYZ", "YXZ"}
    assert {r["instance_id"] for r in rows} == {"10-1", "10-2", "20-1", "20-2"}
    assert all(r["supported_by"] == ["FLOOR"] for r in rows)


def test_incomplete_compact_grid_retries_with_independent_turns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from alds.adapters.solvers import packvium_adapter

    monkeypatch.setattr(packvium_adapter, "_COMPACT_THRESHOLD", 3)
    item = dict(line="1", sap_code="A", size=(2000, 1000, 1000), rotations=["XYZ", "YXZ"], qty=4)
    result = _solve((3000, 3000, 1000), [item])
    assert result["status"] == "FEASIBLE"
    assert {r["rotation"] for r in result["bins"][0]["placements"]} == {"XYZ", "YXZ"}


def test_repeated_cartons_keep_support_references_local() -> None:
    items = [
        dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=20),
        dict(line="2", sap_code="B", size=(1000, 1000, 500), rotations=["XYZ"], qty=10),
    ]
    result = _solve((3000, 1000, 2000), items, count=5)
    assert result["status"] == "FEASIBLE"
    seen: set[str] = set()
    for box in result["bins"]:
        local = {"FLOOR"}
        for row in box["placements"]:
            assert row["instance_id"] not in seen
            assert set(row["supported_by"]) <= local
            local.add(row["instance_id"])
            seen.add(row["instance_id"])
    assert len(seen) == 30


def test_free_turns_cannot_discard_a_manually_billed_carton() -> None:
    # If the native candidates all use just one of the two billed boxes,
    # there is no matching proof. Never silently bill two for one.
    item = dict(line="1", sap_code="A", size=(2000, 1000, 1000), rotations=["XYZ", "YXZ"], qty=4)
    boxes: list[Row] = [
        dict(box_type=name, size=(3000, 3000, 1000), rule={}, limits={}) for name in ("A", "B")
    ]
    req = dict(bins=boxes, items=[item], alpha="1", temperature="T")
    assert len(solve(dict(req, max_containers=2))["bins"]) == 1
    fixed = solve(req)
    assert fixed["status"] == "UNKNOWN"
    assert not fixed["bins"]
    # A real two-carton request must still pack both specified types.
    required = solve(dict(req, items=[dict(item, qty=6)]))
    assert required["status"] == "FEASIBLE"
    assert {box["box_type"] for box in required["bins"]} == {"A", "B"}


def test_native_cost_search_receives_the_entire_priced_catalog_once() -> None:
    """Splitting the two A items leaves 60 mm of height, too little for B or C."""
    from unittest.mock import patch

    from packvium import Packer, Rotation

    items = [
        dict(line=sap, sap_code=sap, size=dims, qty=qty, rotations=["XYZ"])
        for sap, dims, qty in [
            ("A", (10000, 10000, 4000), 2),
            ("B", (10000, 6000, 6500), 1),
            ("C", (10000, 4000, 6500), 1),
        ]
    ]
    bins = [
        dict(box_type=bid, size=(side,) * 3, limits={"A": 2}, rule={}, cost_minor=cost)
        for bid, side, cost in [("small", 10000, 101), ("large", 13000, 555)]
    ]
    req = dict(bins=bins, items=items, alpha="0.80", temperature="T", max_containers=5)
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        result = solve(req)
    native.assert_called_once()
    packer, products, catalog = native.call_args.args
    assert packer.config.max_containers == 5
    assert packer.config.objective == "lowest_cost"
    assert packer.config.minimum_support_ratio == 1
    assert [item.quantity for item in products] == [2, 1, 1]
    assert all(item.allowed_rotations == (Rotation.LWH,) for item in products)
    assert all(item.keep_upright and item.ground_contact_rule == "single" for item in products)
    assert len({item.stacking_group for item in products}) == 3
    assert all(item.accepts_stacking_groups == {item.stacking_group} for item in products)
    assert [(b.id, b.quantity, b.cost_minor) for b in catalog] == [
        ("small", 5, 101),
        ("large", 5, 555),
    ]
    assert all(b.tag_limits["A"] == 2 and b.void_fill_reserve_ratio == 0.2 for b in catalog)
    assert result["status"] == "FEASIBLE"
    assert [b["box_type"] for b in result["bins"]] == ["small", "small"]
    assert sorted(sorted(p["instance_id"] for p in b["placements"]) for b in result["bins"]) == [
        ["A-1", "A-2"],
        ["B-1", "C-1"],
    ]
    assert sorted(b["metrics"]["geometric_utilization"] for b in result["bins"]) == [0.65, 0.8]
    fixed = solve(dict(bins=[bins[0]] * 2, items=items, alpha="0.80", temperature="T"))
    assert fixed["bins"] == result["bins"]


def test_partial_native_result_never_becomes_a_local_solution() -> None:
    from types import SimpleNamespace
    from unittest.mock import patch

    from packvium import Packer, PackingStatus

    item = dict(line="1", sap_code="A", size=(1000,) * 3, qty=1, rotations=["XYZ"])
    partial = SimpleNamespace(
        status=PackingStatus.TIME_LIMIT,
        unpacked=[
            SimpleNamespace(
                instance=SimpleNamespace(item=SimpleNamespace(id="0")),
                reason="time_limit",
                proof=SimpleNamespace(level="unknown_due_to_limit"),
            )
        ],
        containers=[],
        alternatives=(),
        termination=SimpleNamespace(code="time_limit"),
        optimality=None,
    )
    with patch.object(Packer, "pack", return_value=partial) as native:
        result = _solve((10000,) * 3, [item])
    native.assert_called_once()
    assert result["refusals"] == [
        dict(item="0", reason="time_limit", level="unknown_due_to_limit", count=1)
    ]
    assert result["status"] == "UNKNOWN"
    assert not result["bins"]


def test_native_search_keeps_large_cartons_when_cheaper_ones_cannot_finish() -> None:
    from alds.domain.packing3d.layers import ROTATIONS

    items = [dict(line="1", sap_code="P", size=(15000, 10000, 8000), qty=300, rotations=ROTATIONS)]
    boxes = [
        dict(box_type=bid, size=(side,) * 3, limits={}, rule={}, cost_minor=price)
        for bid, side, price in [("130", 50700, 58590), ("28", 30400, 27900), ("56", 38300, 36270)]
    ]
    answer = solve(
        dict(
            bins=boxes,
            items=items,
            alpha="0.80",
            temperature="T",
            max_containers=5,
        )
    )
    assert answer["status"] == "FEASIBLE"
    assert [b["box_type"] for b in answer["bins"]] == ["130"] * 4
    assert sum(len(b["placements"]) for b in answer["bins"]) == 300


@pytest.mark.parametrize(("qty", "count"), [(5, 3), (7, 4), (13, 5)])
def test_manually_billed_cartons_are_all_nonempty(qty: int, count: int) -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=qty)
    result = _solve(
        (1000, 1000, 3000), [item], count=count, limits={"A": (qty + count - 1) // count}
    )
    assert result["status"] == "FEASIBLE"
    assert len(result["bins"]) == count
    assert all(b["box_type"] == "B" and b["placements"] for b in result["bins"])
    assert {p["instance_id"] for b in result["bins"] for p in b["placements"]} == {
        f"1-{i}" for i in range(1, qty + 1)
    }


def test_packvium_can_open_a_second_carton_for_a_uniform_stack_limit() -> None:
    item = dict(line="1", sap_code="A", size=(1000,) * 3, rotations=["XYZ"], qty=3, max_layers=2)
    box = dict(box_type="B", size=(1000, 1000, 3000), limits={}, rule={})
    result = solve(dict(bins=[box], items=[item], max_containers=5, alpha="1", temperature="T"))
    assert result["status"] == "FEASIBLE"
    assert sorted(len(b["placements"]) for b in result["bins"]) == [1, 2]


def test_mixed_order_uses_two_cheaper_cartons() -> None:
    items = [
        dict(line=sap, sap_code=sap, size=(10000,) * 3, qty=4, rotations=["XYZ"])
        for sap in ("A", "B")
    ]
    boxes = [
        dict(box_type=bid, size=(length, 20000, 12500), cost_minor=price, limits={}, rule={})
        for bid, length, price in [("small", 20000, 50000), ("large", 40000, 250000)]
    ]
    result = solve(
        dict(
            bins=boxes,
            items=items,
            alpha="0.8",
            temperature="T",
            max_containers=5,
        )
    )
    assert [b["box_type"] for b in result["bins"]] == ["small", "small"]


def test_failed_balance_check_preserves_hard_limit_without_excluding_a_box_type() -> None:
    items = [
        dict(line=sap, sap_code=sap, size=(5000,) * 3, qty=1, rotations=["XYZ"], weight_g=weight)
        for sap, weight in [("A", 100), ("B", 900)]
    ]
    # The only two positions leave the centre of mass 20 mm off centre.
    small = dict(
        box_type="small",
        size=(10000, 5000, 7000),
        cost_minor=10,
        rule={"max_offset_mm": 5},
        limits={},
    )
    large = dict(box_type="large", size=(15000, 10000, 7000), cost_minor=20, rule={}, limits={})
    req = dict(items=items, alpha="0.8", temperature="T")
    fixed = solve(dict(req, bins=[small]))
    assert fixed["status"] == "VALIDATION_FAILED"
    assert not fixed["bins"]
    result = solve(dict(req, bins=[small, large], max_containers=2))
    assert result["status"] == "VALIDATION_FAILED"
    assert result["message"] == "重心偏移超限"
    assert "optimality" not in result
    assert result["bins"] == []
    # A rejected native candidate does not prove every other carton infeasible.
    # An explicit manual check must still be available with all hard rules intact.
    checked = solve(dict(req, bins=[large]))
    assert checked["status"] == "FEASIBLE"
    assert [b["box_type"] for b in checked["bins"]] == ["large"]


def test_unweighed_goods_cannot_share_a_carton_with_a_top_load_limit() -> None:
    size = (5000,) * 3
    items = [
        dict(
            line="1", sap_code="A", size=size, qty=1, rotations=["XYZ"], weight_g=100, max_above_g=0
        ),
        dict(line="2", sap_code="B", size=size, qty=1, rotations=["XYZ"]),
    ]
    box = dict(box_type="B", size=(10000, 5000, 5000), rule={}, limits={})
    req = dict(bins=[box], items=items, alpha="1", temperature="T")
    assert not solve(req)["bins"]
    result = solve(dict(req, max_containers=2))
    assert sorted([p["sap_code"] for p in b["placements"]] for b in result["bins"]) == [
        ["A"],
        ["B"],
    ]
    assert _solve(size, items, count=2)["status"] == "FEASIBLE"
    assert _solve(size, [dict(items[0], weight_g=None)])["status"] == "INVALID_INPUT"


@pytest.mark.parametrize("rule", [{"max_payload_g": 100}, {"max_offset_mm": 0}])
def test_only_the_weight_constrained_carton_requires_weighed_items(rule: Row) -> None:
    items = [
        dict(line="1", sap_code="A", size=(5000,) * 3, qty=1, rotations=["XYZ"], weight_g=100),
        dict(line="2", sap_code="B", size=(4000,) * 3, qty=1, rotations=["XYZ"]),
    ]
    boxes = [
        dict(box_type="strict", size=(5000,) * 3, limits={}, rule=rule),
        dict(box_type="plain", size=(4000,) * 3, limits={}, rule={}),
    ]
    req = dict(bins=boxes, items=items, alpha="1", temperature="T")
    for result in (solve(req), solve(dict(req, max_containers=2))):
        by_box = {b["box_type"]: b for b in result["bins"]}
        assert set(by_box) == {"strict", "plain"}
        assert by_box["strict"]["metrics"]["packed_weight_g"] == 100
        assert "packed_weight_g" not in by_box["plain"]["metrics"]


def test_cross_sap_stack_matches_rotated_footprint_and_respects_payload_rules() -> None:
    base = dict(
        line="1",
        sap_code="A",
        size=(2000, 1000, 1000),
        rotations=["XYZ"],
        qty=1,
        max_layers=1,
        weight_g=100,
        max_above_g=20,
    )
    top = dict(
        line="2", sap_code="B", size=(1000, 2000, 500), rotations=["XYZ", "YXZ"], qty=1, weight_g=20
    )
    size = (2000, 1000, 1500)
    result = _solve(size, [base, top])
    assert result["status"] == "FEASIBLE"
    bottom, upper = result["bins"][0]["placements"]
    assert (bottom["sap_code"], upper["sap_code"]) == ("A", "B")
    assert upper["supported_by"] == [bottom["instance_id"]]
    assert upper["rotation"] == "YXZ"
    for restriction in (dict(weight_g=21), dict(max_layers=1), dict(rotations=["XYZ"])):
        assert not _solve(size, [base, dict(top, **restriction)])["bins"]


def test_cibi362h301_037_mixed_saps_share_aligned_columns_in_one_28l_carton() -> None:
    from alds.adapters.solvers.packvium_adapter import pack_variants
    from alds.domain.packing3d.layers import DEFAULT_ROTATIONS
    from alds.domain.packing3d.layouts import preview_layouts

    items: list[Row] = [
        dict(
            line=str(line),
            sap_code="CN03-IBI362" + suffix,
            qty=n,
            size=(16500, 7000, 3000),
            rotations=DEFAULT_ROTATIONS,
        )
        for line, (suffix, n) in enumerate([("028", 8), ("030", 2), ("031", 4)], 21)
    ]
    boxes = [
        dict(box_type=bid, size=size, cost_minor=price, rule={}, limits={})
        for bid, size, price in [
            ("28L", (29700, 29700, 28000), 132800),
            ("56L", (37500, 37500, 36500), 141100),
        ]
    ]
    req = dict(items=items, bins=boxes, max_containers=14, temperature="2-8℃", alpha="0.8")
    (box,) = solve(req)["bins"]
    assert box["box_type"] == "28L"
    assert box["metrics"]["max_stack_layers"] == 3
    result = preview_layouts(box, "中集冷云", {}, search=pack_variants)
    best = result["layouts"][result["recommended_mode"]]
    assert best["metrics"]["isolated_upper_count"] == 0
    assert best["metrics"]["height_mm"] == 90
    turns = {row["rotation"] for row in best["placements"]}
    assert turns <= set(DEFAULT_ROTATIONS) and turns & {"XZY", "ZXY"}
    expected = {f"{i['line']}-{n}": i["sap_code"] for i in items for n in range(1, i["qty"] + 1)}
    for layout in (box, best):
        rows = layout["placements"]
        assert {p["instance_id"]: p["sap_code"] for p in rows} == expected
        assert any(
            expected[parent] != p["sap_code"]
            for p in rows
            for parent in p["supported_by"]
            if parent != "FLOOR"
        )


def test_cibi363a103_001_preview_shares_floor_across_all_four_products() -> None:
    from alds.adapters.solvers.packvium_adapter import pack_variants
    from alds.domain.packing3d.layers import DEFAULT_ROTATIONS
    from alds.domain.packing3d.layouts import preview_layouts

    items: list[Row] = [
        dict(line=str(line), sap_code=sap, size=size, qty=qty, rotations=DEFAULT_ROTATIONS)
        for line, (sap, size, qty) in enumerate(
            [
                ("CN04-011", (5300, 3800, 7600), 50),
                ("CN04-IBI363009", (6500, 5200, 8500), 20),
                ("CN05-IBI363002", (7400, 5800, 7600), 2),
                ("CN05-IBI363012", (11800, 2300, 10900), 10),
            ],
            1,
        )
    ]
    (box,) = _solve((49000, 36000, 36000), items)["bins"]
    expected = {p["instance_id"]: p["sap_code"] for p in box["placements"]}
    result = preview_layouts(box, "中集冷云", {}, search=pack_variants)
    best = result["layouts"][result["recommended_mode"]]
    assert len(best["placements"]) == len(expected) == 82
    assert {p["instance_id"]: p["sap_code"] for p in best["placements"]} == expected
    assert best["metrics"]["isolated_upper_count"] == 0
    assert best["metrics"]["height_mm"] <= 152
    assert {p["rotation"] for p in best["placements"]} <= set(DEFAULT_ROTATIONS)
