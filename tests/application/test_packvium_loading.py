"""ALDS must replay its own display order, from the top of the carton only."""

from unittest.mock import patch

from packvium import Container, Dimensions, Item, Placement, Point, Rotation
from packvium.packing_sequence import replay_loading_order

from alds.adapters.solvers.packvium_loading import verifies_top_loading


def _boxes(sap: str, *points: tuple[int, int, int]) -> list[Placement]:
    size = Dimensions.mm(1, 1, 1)
    item = Item.create(
        sap,
        size,
        quantity=len(points),
        ground_contact_rule="single",
        stacking_group=sap,
        accepts_stacking_groups=frozenset({sap}),
    )
    result = []
    for instance, xyz in zip(item.instances(), points, strict=True):
        point = Point(*(v * size.height.ticks for v in xyz))
        placement = Placement(instance, point, Rotation.LWH, size, point, size)  # type: ignore[call-arg]
        result.append(placement)
    return result


def test_native_replay_uses_actual_step_order_and_top_opening() -> None:
    carton = Container.create("box", Dimensions.mm(2, 2, 2))
    placements = _boxes("A", (1, 0, 1), (0, 1, 0), (1, 0, 0), (0, 0, 0))
    with patch(
        "alds.adapters.solvers.packvium_loading.replay_loading_order", wraps=replay_loading_order
    ) as replay:
        assert verifies_top_loading(placements, carton)
    replay.assert_called_once_with(
        [p.envelope_box for p in placements],
        carton.inner_dimensions,
        [3, 2, 1, 0],
        directions=("+z",),
    )


def test_loading_rejects_bad_geometry_and_stack_rules() -> None:
    carton = Container.create("box", Dimensions.mm(2, 2, 2))
    assert not verifies_top_loading(_boxes("A", (0, 0, 0), (0, 0, 0)), carton)
    assert not verifies_top_loading(_boxes("A", (2, 0, 0)), carton)
    assert not verifies_top_loading(_boxes("A", (0, 0, 1)), carton)
    mixed = _boxes("A", (0, 0, 0)) + _boxes("B", (0, 0, 1))
    assert not verifies_top_loading(mixed, carton)
    side_only = Container.create("side", Dimensions.mm(2, 2, 2), access_directions=("+x",))
    assert not verifies_top_loading(_boxes("A", (0, 0, 0)), side_only)


def test_large_vertical_grid_has_no_quadratic_replay_or_gaps() -> None:
    carton = Container.create("box", Dimensions.mm(1, 1, 5000))
    stack = _boxes("A", *((0, 0, i) for i in range(5000)))
    with patch("alds.adapters.solvers.packvium_loading.replay_loading_order") as replay:
        assert verifies_top_loading(stack[::-1], carton)
        assert not verifies_top_loading(stack[1:], carton)
    replay.assert_not_called()


def test_medium_stack_retains_native_geometry_and_rejects_missing_base() -> None:
    carton = Container.create("box", Dimensions.mm(1, 1, 200))
    stack = _boxes("A", *((0, 0, i) for i in range(200)))
    with patch(
        "alds.adapters.solvers.packvium_loading.replay_loading_order", wraps=replay_loading_order
    ) as replay:
        assert verifies_top_loading(stack, carton)
        replay.assert_called_once()
    assert not verifies_top_loading(stack[1:], carton)
