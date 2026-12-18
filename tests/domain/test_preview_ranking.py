"""Only complete, verified Packvium layouts compete for the initial view."""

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


@pytest.mark.parametrize(
    ("first", "preferred"),
    [
        # A lower stack wins even if its items are more scattered.
        ("A2 B2", "A1 B1 A1 B1"),
        # Fewer disconnected groups of the same product.
        ("A1 B1 A1 B1", "A1 A1 B1 B1"),
        # Both upper layers split in two, one is 1+3 and the other 2+2.
        ("A2 A1 A2 A2 A2", "A2 A2 A1 A2 A2"),
        # Same tallest column and connected layers, less variation in the tops.
        ("A3 A3 A1 A1", "A3 A3 A2"),
        # A more level stack wins even if it splits one SKU into two groups.
        ("A3 A3 B1 B1", "A3 B2 A3"),
        # Where all other conditions match, keep the heavier A cubes lower.
        ("A2 A2 B1 B1 B1 B1", "A1 A1 A1 A1 B2 B2"),
        # Moving heavy units down matters more than an unbroken region.
        ("A2 A2 B1 B1 B1 B1", "A1 B2 A1 B2 A1 A1"),
    ],
)
def test_ranking_resolves_ties_consistently(first: str, preferred: str) -> None:
    rules = {"products": {"A": {"weight_g": 30}, "B": {"weight_g": 10}}}
    box = _box(preferred)
    # The billed layout competes with the same priority as search results.
    for candidates in ([_columns(first)], [_columns(first), _columns(preferred)]):
        detail = preview_layouts(box, "S", rules, search=Mock(return_value=candidates))
        layouts = detail["layouts"]
        rows = layouts["variant_1"]["placements"]
        left = min(p["position_mm"][0] for p in rows)
        assert sorted(
            (p["sap_code"], round(p["position_mm"][0] - left, 2)) for p in rows
        ) == sorted((p["sap_code"], p["position_mm"][0]) for p in box["placements"])
        assert layouts["compact"] is layouts["variant_1"]
        assert "variant_2" in layouts


def test_preview_defaults_to_upright_and_rechecks_billed_layout() -> None:
    search = Mock(return_value=[_columns("A1 A1")])
    result = preview_layouts(_box("A2", "XZY"), "S", {}, search=search)
    assert tuple(search.call_args.args[1][0]["rotations"]) == ("XYZ", "YXZ")
    assert "variant_1" in result["layouts"]
    assert "variant_2" not in result["layouts"]


def test_equal_height_hides_more_uneven_layout_with_higher_center() -> None:
    box = _box("A4 A4 A1 A1")
    result = preview_layouts(box, "S", {}, search=Mock(return_value=[_columns("A4 A2 A2 A2")]))
    layouts = result["layouts"]
    assert "variant_2" not in layouts
    assert result["metrics"]["column_height_spread_mm"] == 30
    assert result["metrics"]["center_height_mm"] == 17
    m = layouts["variant_1"]["metrics"]
    assert m["height_mm"] == 40 and m["column_height_spread_mm"] == 20
    assert m["center_height_mm"] == 14 and "center_of_gravity_mm" not in m


def test_mixed_directions_can_win_on_height_and_lose_only_a_tie() -> None:
    box = _box("A2 A1")
    for p in box["placements"]:
        p["oriented_size_mm"] = [20, 10, 10]
        p["position_mm"][0] *= 2
    mixed = [
        dict(type=0, sequence=1, pos=(0, 0, 0), rotation="YXZ"),
        dict(type=0, sequence=2, pos=(1000, 0, 0), rotation="YXZ"),
        dict(type=0, sequence=3, pos=(0, 2000, 0), rotation="XYZ"),
    ]
    flat = [dict(type=0, sequence=i + 1, pos=(0, i * 1000, 0), rotation="XYZ") for i in range(3)]
    result = preview_layouts(box, "S", {}, search=Mock(return_value=[mixed]))
    assert result["layouts"]["variant_1"]["metrics"]["height_mm"] == 10
    both = preview_layouts(box, "S", {}, search=Mock(return_value=[mixed, flat]))["layouts"]
    assert {r["rotation"] for r in both["variant_1"]["placements"]} == {"XYZ"}
    assert {r["rotation"] for r in both["variant_2"]["placements"]} == {"XYZ", "YXZ"}


@pytest.mark.parametrize("billed", ["A4 A1 A1", "A2 A2 A2"])
def test_suppress_towers_when_a_lower_flatter_layout_also_lowers_the_center(billed: str) -> None:
    search = Mock(return_value=[_columns("A4 A1 A1"), _columns("A2 A2 A2"), _columns("A3 A3")])
    result = preview_layouts(_box(billed), "S", {}, search=search)
    # A3+A3 remains an option because it has a level top, even though taller.
    heights = [
        v["metrics"]["height_mm"] for k, v in result["layouts"].items() if k.startswith("variant_")
    ]
    assert heights == [20, 30]


def test_solver_group_order_does_not_depend_on_the_billed_loading_sequence() -> None:
    search = Mock(return_value=[])
    for source in ("A2 B1", "B1 A2"):
        preview_layouts(_box(source), "S", {}, search=search)
        assert [p["sap_code"] for p in search.call_args.args[1]] == ["A", "B"]
