"""Billing and manual verification use native Packvium results unchanged."""

from decimal import Decimal
from unittest.mock import patch

import pytest
from packvium import EffortBudget, Packer, SolverProfile
from packvium.extensions import OBJECTIVE_SCORERS

from alds.adapters.solvers.packvium_adapter import pack_containers
from alds.domain.packing3d.geometry import Row


def _box(name: str, length: int, price: int, quantity: int = 5) -> Row:
    return dict(
        box_type=name,
        size=(length, 10000, 10000),
        rule={},
        limits={},
        quantity=quantity,
        cost_minor=price,
    )


def _items() -> list[Row]:
    return [dict(sap_code="A", size=(8000,) * 3, qty=2, rotations=("XYZ", "YXZ"))]


@pytest.mark.parametrize("alpha", [Decimal(1), Decimal("0.8")])
def test_only_native_lowest_cost_compares_all_cartons_once(alpha: Decimal) -> None:
    boxes = [_box("L", 20000, 200), _box("S", 10000, 60)]
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        status, packed, facts = pack_containers(boxes, _items(), 2, alpha=alpha, max_containers=5)
    assert status == "FEASIBLE"
    assert [bid for bid, _ in packed] == ["S", "S"]
    native.assert_called_once()
    packer, items, cartons = native.call_args.args
    assert [b.id for b in cartons] == ["L", "S"]
    assert len(items) == 1 and len(items[0].allowed_rotations) == 2
    assert packer.config.objective == "lowest_cost" and packer.config.max_containers == 5
    assert packer.config.profile is SolverProfile.BALANCED
    assert packer.config.container_plan_beam_width > 1
    assert isinstance(packer.config.effort_budget, EffortBudget)
    assert packer.solution_scorer is None
    assert not packer.extensions.placement_constraints
    assert not packer.extensions.item_order_strategies
    assert not packer.extensions.solvers
    assert "alds_balanced" not in OBJECTIVE_SCORERS
    assert facts["optimality"]["code"] == "not_proven"
    assert facts["optimality"]["lower_bound"] == [0, 60]
    assert facts["termination"] == "complete"


def test_manual_quantity_cannot_create_a_balancing_constraint() -> None:
    boxes = [_box("L", 20000, 200, quantity=2)]
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        status, packed, facts = pack_containers(
            boxes, _items(), 2, alpha=Decimal("0.8"), max_containers=2, fixed=True
        )
    native.assert_called_once()
    assert native.call_args.args[2][0].max_items is None
    assert status == "UNKNOWN" and not packed
    assert facts["message"] == "Packvium 未找到符合指定箱型和箱数的完整布局"
    assert "optimality" not in facts


def test_manual_check_accepts_a_matching_native_alternative_only() -> None:
    # P121 can use either one or two BX28 cartons. Find the two-carton
    # alternative even though Packvium favors the cheaper one-carton answer.
    boxes = [dict(_box("BX28", 30400, 27900, quantity=2), size=(30400,) * 3)]
    items = [
        dict(sap_code=sap, size=size, qty=qty, rotations=("XYZ", "YXZ"))
        for sap, size, qty in [("A", (15000, 10000, 8000), 10), ("B", (9000, 7000, 5000), 20)]
    ]
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        status, packed, facts = pack_containers(
            boxes, items, 3, alpha=Decimal("0.8"), max_containers=2, fixed=True
        )
    native.assert_called_once()
    assert status == "FEASIBLE" and [bid for bid, _ in packed] == ["BX28", "BX28"]
    assert all(rows for _, rows in packed)
    assert sum(len(rows) for _, rows in packed) == 30
    assert "optimality" not in facts


def test_grid_keeps_native_cost_comparison_for_bulk_identical_items() -> None:
    boxes = [_box("L", 16000, 200), _box("S", 8000, 60)]
    items = [dict(sap_code="A", size=(2000,) * 3, qty=100, rotations=("XYZ", "YXZ"))]
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        status, packed, facts = pack_containers(
            boxes, items, 2, alpha=Decimal("0.8"), max_containers=5
        )
    native.assert_called_once()
    config = native.call_args.args[0].config
    assert config.solvers == ("grid",) and config.container_plan_beam_width > 1
    assert config.objective == "lowest_cost"
    assert status == "FEASIBLE" and facts["termination"] == "complete"
    assert [bid for bid, _ in packed] == ["S", "S"]
    assert sum(len(rows) for _, rows in packed) == 100
