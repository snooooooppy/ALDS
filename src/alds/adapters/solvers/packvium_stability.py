"""Rank Packvium solutions without changing the selected commercial objective."""

from collections.abc import Sequence
from dataclasses import replace

from packvium import Item, ItemInstance, PackedContainer, PackingConfig, Rotation
from packvium.extensions import resolve_objective_scorer
from packvium.solvers import RawSolution

from alds.domain.packing3d.geometry import StackProfile, stack_profile


class TwoPassOrder:
    """Give each product a first pass before loading the remaining copies."""

    name = "two_pass"

    def order(self, items: Sequence[ItemInstance], seed: int) -> Sequence[ItemInstance]:
        return sorted(
            items,
            key=lambda i: ((i.sequence - 1) * 2 // i.item.quantity, -i.dimensions.volume),
        )


def upright_trials(products: list[Item]) -> list[list[Item]]:
    """Supplement free turns with two trials alternating long edges by SKU.

    Only vary products that permit both horizontal directions. Dimensions,
    identity, quantities, weights and all stacking limits stay with the item.
    """
    directions = (Rotation.LWH, Rotation.WLH)
    groups: dict[str, int] = {}
    axes: dict[str, int] = {}
    for p in sorted(products, key=lambda p: -p.dimensions.base_area):
        if p.dimensions.length == p.dimensions.width or not set(directions) <= set(
            p.allowed_rotations
        ):
            continue
        group = p.stacking_group
        if group is not None:
            axis = groups.setdefault(group, len(groups) % 2)
            axes[p.id] = axis if p.dimensions.length.ticks > p.dimensions.width.ticks else 1 - axis
    if not axes:
        return []
    trials = []
    for turn in (0, 1):
        trial = []
        for p in products:
            if p.id not in axes:
                trial.append(p)
                continue
            rotation = directions[(axes[p.id] + turn) % 2]
            # Packvium decorates its model via its own dataclass compatibility layer.
            candidate = replace(p, allowed_rotations=(rotation,), keep_upright=True)  # type: ignore[type-var]
            trial.append(candidate)
        trials.append(trial)
    return trials


def _profile(carton: PackedContainer) -> StackProfile:
    placements = carton.placements
    weighted = all(p.instance.weight.ticks for p in placements)
    return stack_profile(
        (
            p.position.x,
            p.position.y,
            p.position.z,
            p.dimensions.height.ticks,
            p.instance.weight.ticks if weighted else p.dimensions.volume,
        )
        for p in placements
    )


class StabilityScorer:
    """Append levelness and vertical center after the native cost and height keys."""

    def __init__(self, config: PackingConfig) -> None:
        self.objective = resolve_objective_scorer(config.objective, config)

    def score(self, solution: RawSolution) -> tuple[int, ...]:
        score = self.objective.score(solution)
        if solution.unpacked or any(not c.placements for c in solution.containers):
            return (*score, 0, 0)
        profiles = [_profile(c) for c in solution.containers]
        spread = sum(p.spread for p in profiles)
        center = sum(p.center_height for p in profiles)
        return (*score, spread, round(center))
