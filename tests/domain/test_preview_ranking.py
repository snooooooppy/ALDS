"""Keep the billed view first, followed by verified Packvium layouts in native order."""

from collections import Counter
from unittest.mock import Mock

import pytest

from alds.domain.packing3d.geometry import Row
from alds.domain.packing3d.layouts import preview_layouts
from alds.domain.packing3d.stability import stability_rank


def _columns(columns: str, rotation: str = "XYZ") -> list[Row]:
    """A2 B1 describes two touching columns of 10 mm cubes, two A and one B."""
    counts: Counter[str] = Counter()
    rows = []
    for x, column in enumerate(columns.split()):
        sap, height = column[0], column[1:]
        for z in range(int(height)):
            counts[sap] += 1
            rows.append(
                dict(
                    type="AB".index(sap),
                    sequence=counts[sap],
                    rotation=rotation,
                    pos=(x * 1000, 0, z * 1000),
                )
            )
    return rows


def _box(columns: str, rotation: str = "XYZ") -> Row:
    return dict(
        inner_size_mm=[120, 60, 60],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code="AB"[p["type"]],
                rotation=p["rotation"],
                oriented_size_mm=[10, 10, 10],
                position_mm=[v / 100 for v in p["pos"]],
            )
            for i, p in enumerate(_columns(columns, rotation))
        ],
    )


def test_recommend_flatter_layout_without_changing_billed_coordinates() -> None:
    box = _box("A4 A4 A1 A1")
    candidates = [_columns("A4 A2 A2 A2"), _columns("A2 A2 A2 A2 A2")]
    result = preview_layouts(box, "S", {}, search=Mock(return_value=candidates))
    layouts = result["layouts"]
    assert result["recommended_mode"] == "variant_3"
    assert layouts["variant_1"]["placements"] == box["placements"]
    assert layouts["variant_2"]["metrics"]["isolated_upper_count"] == 2
    assert layouts["variant_3"]["metrics"]["adjacent_step_mm"] == 0
    assert layouts["variant_1"]["metrics"]["column_height_spread_mm"] == 30
    assert layouts["variant_1"]["metrics"]["center_height_mm"] == 17
    assert layouts["variant_2"]["metrics"]["column_height_spread_mm"] == 20
    assert layouts["variant_2"]["metrics"]["center_height_mm"] == 14
    assert layouts["variant_3"]["metrics"]["height_mm"] == 20


@pytest.mark.parametrize("product_weight", [None, 30])
def test_layout_metrics_never_reorder_native_alternatives(product_weight: int | None) -> None:
    rules = {"products": {"A": {"weight_g": product_weight}, "B": {"weight_g": 10}}}
    box = _box("A4 B4")
    search = Mock(return_value=[_columns("A2 A2 B1 B1 B1 B1"), _columns("A1 A1 A1 A1 B2 B2")])
    layouts = preview_layouts(box, "S", rules, search=search)["layouts"]
    assert [p["sap_code"] for p in layouts["variant_2"]["placements"][:3]] == ["A", "A", "B"]
    assert [p["sap_code"] for p in layouts["variant_3"]["placements"][:3]] == ["A", "A", "A"]
    if product_weight:
        assert (
            layouts["variant_2"]["metrics"]["center_height_mm"]
            > layouts["variant_3"]["metrics"]["center_height_mm"]
        )
    else:
        assert "center_of_gravity_mm" not in layouts["variant_2"]["metrics"]


def test_preview_defaults_to_four_rotations_and_rechecks_billed_layout() -> None:
    search = Mock(return_value=[_columns("A1 A1")])
    result = preview_layouts(_box("A2", "YZX"), "S", {}, search=search)
    assert tuple(search.call_args.args[1][0]["rotations"]) == ("XYZ", "YXZ", "XZY", "ZXY")
    assert "variant_1" in result["layouts"]
    assert "variant_2" not in result["layouts"]


def test_solver_group_order_does_not_depend_on_the_billed_loading_sequence() -> None:
    search = Mock(return_value=[])
    for source in ("A2 B1", "B1 A2"):
        preview_layouts(_box(source), "S", {}, search=search)
        assert [p["sap_code"] for p in search.call_args.args[1]] == ["A", "B"]


@pytest.mark.parametrize("shape", ["A1 A2 A3 A2 A1", "A1 A2 A3", "A1 A4 A1"])
def test_flat_alternative_beats_pyramid_stairs_and_tower(shape: str) -> None:
    box = _box(shape)
    flat = _columns(" ".join("A1" for _ in box["placements"]))
    result = preview_layouts(box, "S", {}, search=Mock(return_value=[flat]))
    assert result["recommended_mode"] == "variant_2"
    metrics = result["layouts"]["variant_2"]["metrics"]
    assert metrics["floor_count"] == len(flat)
    assert metrics["isolated_upper_count"] == 0
    assert 0 < metrics["side_contact_ratio"] <= 1


def test_contact_and_floor_coverage_are_display_only() -> None:
    flat = preview_layouts(_box("A1 A1"), "S", {})["metrics"]
    more_contact = dict(flat, side_contact_ratio=1.0, floor_ratio=1.0)
    assert stability_rank(flat) == stability_rank(more_contact)
    assert stability_rank(flat) < stability_rank(dict(more_contact, height_mm=135))


def test_contact_counts_partial_overlap_and_does_not_bridge_a_gap() -> None:
    separated = _box("A1 A1")
    separated["placements"][1]["position_mm"][0] = 30
    result = preview_layouts(separated, "S", {}, search=Mock(return_value=[_columns("A1 A1")]))
    assert result["recommended_mode"] == "variant_2"
    first, second = [result["layouts"][f"variant_{i}"]["metrics"] for i in (1, 2)]
    assert first["side_contact_ratio"] == 3 / 8
    assert second["side_contact_ratio"] == 5 / 8
    assert second["lateral_clearance_mm"] == 100


def test_adaptive_depth_respects_geometry_and_utilization() -> None:
    from alds.domain.packing3d.stability import search_depth

    flat = preview_layouts(_box("A1 A1"), "S", {})["metrics"]
    assert search_depth(flat, 0.2, 8, True) == 0
    even = dict(flat, height_mm=100, max_stack_layers=2, adjacent_step_mm=0)
    assert search_depth(even, 0.3, 80, True) == 1
    assert search_depth(even, 0.55, 80, True) == 0
    assert search_depth(even, 0.8, 60, True) == 1
    assert search_depth(even, 0.85, 60, True) == 0
    assert search_depth(dict(even, isolated_upper_count=1), 0.85, 80, True) == 2
    assert search_depth(dict(even, adjacent_step_mm=60), 0.3, 60, True) == 2
    assert search_depth(even, 0.3, 100, True) == 0


def test_rank_matches_recommended_layout_and_deep_search_is_optional() -> None:
    box = _box("A1 A4 A1")
    first = preview_layouts(box, "S", {})
    assert first["search_depth"] == 2
    flat = _columns("A1 A1 A1 A1 A1 A1")
    best = preview_layouts(box, "S", {}, search=Mock(return_value=[flat]))
    assert best["search_depth"] == 0
    assert best["preview_rank"] < first["preview_rank"]
    assert best["layouts"]["variant_1"]["placements"] == box["placements"]
