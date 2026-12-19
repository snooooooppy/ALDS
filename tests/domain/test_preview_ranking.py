"""Keep the billed view first, followed by verified Packvium layouts in native order."""

from collections import Counter
from unittest.mock import Mock

import pytest

from alds.domain.packing3d.geometry import Row
from alds.domain.packing3d.layouts import preview_layouts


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


def test_billed_view_keeps_first_place_even_when_an_alternative_is_flatter() -> None:
    box = _box("A4 A4 A1 A1")
    candidates = [_columns("A4 A2 A2 A2"), _columns("A2 A2 A2 A2 A2")]
    result = preview_layouts(box, "S", {}, search=Mock(return_value=candidates))
    layouts = result["layouts"]
    assert result["recommended_mode"] == "variant_1"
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


def test_preview_defaults_to_upright_and_rechecks_billed_layout() -> None:
    search = Mock(return_value=[_columns("A1 A1")])
    result = preview_layouts(_box("A2", "XZY"), "S", {}, search=search)
    assert tuple(search.call_args.args[1][0]["rotations"]) == ("XYZ", "YXZ")
    assert "variant_1" in result["layouts"]
    assert "variant_2" not in result["layouts"]


def test_solver_group_order_does_not_depend_on_the_billed_loading_sequence() -> None:
    search = Mock(return_value=[])
    for source in ("A2 B1", "B1 A2"):
        preview_layouts(_box(source), "S", {}, search=search)
        assert [p["sap_code"] for p in search.call_args.args[1]] == ["A", "B"]
