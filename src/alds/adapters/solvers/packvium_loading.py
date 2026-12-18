"""Verify the exact loading order shown by ALDS for open-top rigid cartons."""

from collections.abc import Sequence

from packvium import AxisAlignedBox, Container, Placement, Point
from packvium.models import ShapeType
from packvium.packing_sequence import (
    SequenceReplayError,
    replay_loading_order,
    verify_loading_prefix_business_rules,
)

# Packvium 1.13 scans every preceding placement per step. Prefix verification
# also rebuilds its load graph per step. Bound both costs on large grids.
_PREFIX_LIMIT = 128
_REPLAY_LIMIT = 512


def verifies_top_loading(placements: Sequence[Placement], container: Container) -> bool:
    """Additional replay check, always followed by geometry.validate and load_ok.

    With aligned single-support columns, all supporters are present before
    their children and loads only grow. A valid final load bounds every prefix.
    In ascending z order any earlier box crossing a vertical insertion path
    would overlap the new box at rest. The domain's mandatory collision check
    therefore proves top access too, without a quadratic replay for large grids.
    """
    if (
        not placements
        or container.obstacles
        or container.preloaded
        or container.deck
        or (container.access_directions and "+z" not in container.access_directions)
        or any(
            p.fixed
            or p.instance.item.shape_type != ShapeType.RIGID_CUBOID
            or p.envelope_origin != p.position
            or p.envelope_dimensions != p.dimensions
            for p in placements
        )
    ):
        return False

    def step(i: int) -> tuple[int, int, int]:
        point = placements[i].position
        return point.z, point.y, point.x

    order = sorted(range(len(placements)), key=step)
    if len(order) > _PREFIX_LIMIT:
        # The bare geometry replay does not reject a floating item. In place of
        # per-prefix load graphs, require each aligned column to start on the
        # floor and to extend by direct contact at every step.
        bounds = AxisAlignedBox(Point(0, 0, 0), container.inner_dimensions)  # type: ignore[call-arg]
        tops: dict[tuple[int, int], int] = {}
        for i in order:
            box = placements[i].envelope_box
            column = box.origin.x, box.origin.y
            if box.origin.z != tops.get(column, 0) or not bounds.contains(box):
                return False
            tops[column] = box.z2
        if len(order) > _REPLAY_LIMIT:
            return True
    try:
        replay_loading_order(
            [p.envelope_box for p in placements],
            container.inner_dimensions,
            order,
            directions=("+z",),
        )
        if len(order) <= _PREFIX_LIMIT:
            verify_loading_prefix_business_rules(placements, order, container)
    except SequenceReplayError:
        return False
    return True
