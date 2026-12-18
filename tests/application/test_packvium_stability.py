"""Compare native solutions tied on all the commercial objective keys."""

from collections import Counter

import pytest
from packvium import (
    Container,
    Dimensions,
    Item,
    PackedContainer,
    PackingConfig,
    Placement,
    Point,
    Rotation,
    Weight,
)
from packvium.extensions import resolve_objective_scorer
from packvium.solvers import RawSolution, SearchStats

from alds.adapters.solvers.packvium_adapter import _packer
from alds.adapters.solvers.packvium_stability import upright_trials


def _solution(columns: str, weights: tuple[int, int], cost: int = 100) -> RawSolution:
    size = Dimensions.mm(10, 10, 10)
    carton = Container.create("B", Dimensions.mm(100, 100, 100), cost_minor=cost)
    counts: Counter[str] = Counter()
    for sap, count in columns.split():
        counts[sap] += int(count)
    instances = {
        sap: iter(
            Item.create(
                sap, size, quantity=n, weight=Weight.of(weights["AB".index(sap)], "g")
            ).instances()
        )
        for sap, n in counts.items()
    }
    rows = []
    for x, (sap, count) in enumerate(columns.split()):
        for z in range(int(count)):
            point = Point(x * size.length.ticks, 0, z * size.height.ticks)
            rows.append(Placement(next(instances[sap]), point, Rotation.LWH, size, point, size))
    return RawSolution("grid", (PackedContainer(carton, 1, tuple(rows)),), (), SearchStats())


@pytest.mark.parametrize(
    "objective", ["default", "lowest_cost", "alds_balanced", "open_dimension_height"]
)
def test_native_ties_favor_level_columns_then_a_lower_mass_center(objective: str) -> None:
    config = PackingConfig.fast(objective=objective)
    native = resolve_objective_scorer(objective, config)
    scorer = _packer(config).solution_scorer or native
    for first, second, weights in (
        ("A3 A3 A2", "A3 A3 A1 A1", (0, 0)),
        ("A1 A1 A1 A1 B2 B2", "A2 A2 B1 B1 B1 B1", (30, 10)),
    ):
        flatter, other = _solution(first, weights), _solution(second, weights)
        assert native.score(flatter) == native.score(other)
        assert scorer.score(flatter) < scorer.score(other)
        assert scorer.score(other) < scorer.score(_solution(first, weights, cost=101))


def test_missing_weight_uses_volume_for_every_item_in_the_carton() -> None:
    config = PackingConfig.fast()
    scorer = _packer(config).solution_scorer or resolve_objective_scorer("default", config)
    assert scorer.score(_solution("A2 B1 B1", (30, 0))) == scorer.score(
        _solution("A1 A1 B2", (30, 0))
    )


def test_optional_trials_cannot_expand_a_locked_line_of_the_same_sku() -> None:
    size = Dimensions.mm(30, 20, 10)
    allowed = (Rotation.LWH, Rotation.WLH)
    free = Item.create("1", size, allowed_rotations=allowed, stacking_group="A")
    locked = Item.create("2", size, allowed_rotations=(Rotation.WLH,), stacking_group="A")
    trials = upright_trials([free, locked])
    assert {t[0].allowed_rotations[0] for t in trials} == set(allowed)
    assert all(t[1] == locked for t in trials)
    assert free.allowed_rotations == allowed
