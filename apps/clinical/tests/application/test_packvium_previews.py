"""Packvium candidates for a single, already billed carton."""

from types import SimpleNamespace
from unittest.mock import patch

from packvium import Packer, PackingStatus

from alds.adapters.solvers.packvium_adapter import pack_variants
from alds.domain.packing3d.geometry import Row, validate
from alds.domain.packing3d.layers import ROTATIONS


def test_failed_native_loading_replay_blocks_billing_and_preview() -> None:
    from alds.application.packing_service import solve

    size = (10000,) * 3
    items = [dict(sap_code="A", line="1", size=(1000,) * 3, qty=2, rotations=["XYZ"])]
    box = dict(box_type="box", size=size, limits={}, rule={})
    with patch("alds.adapters.solvers.packvium_loading.verifies_top_loading", return_value=False):
        answer = solve(dict(items=items, bins=[box], alpha="1", temperature="T"))
        assert answer["status"] == "VALIDATION_FAILED" and answer["bins"] == []
        assert not pack_variants(size, items, 1)


def test_fixed_orientation_still_offers_distinct_native_layouts() -> None:
    size = (30400,) * 3
    item = dict(sap_code="P135", size=(11000, 8500, 6500), qty=8, rotations=["XYZ"])
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        variants = pack_variants(size, [item], 1)
    native.assert_called_once()
    packer, _, cartons = native.call_args.args
    assert len(cartons) == 1 and cartons[0].quantity == 1
    assert packer.config.max_containers == 1
    assert packer.config.minimum_support_ratio == 1
    assert packer.config.time_limit_ms == 1000
    assert packer.config.top_k > 1
    layouts = set()
    for rows in variants:
        assert validate(size, [item], rows) is None
        assert sorted(r["sequence"] for r in rows) == list(range(1, 9))
        layouts.add(tuple(r["pos"] for r in rows))
    assert len(layouts) >= 2


def test_upright_preview_uses_only_native_free_turn_candidates() -> None:
    size = (30400,) * 3
    item: Row = dict(sap_code="P101", size=(15000, 10000, 8000), qty=10, rotations=["XYZ", "YXZ"])
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        variants = pack_variants(size, [item], 2)
    native.assert_called_once()
    packer, products, _ = native.call_args.args
    assert packer.solution_scorer is None and packer.config.objective == "lowest_cost"
    assert len(products[0].allowed_rotations) == 2
    assert variants
    assert all(r["rotation"] in item["rotations"] for rows in variants for r in rows)
    assert all(validate(size, [item], rows) is None for rows in variants)


def test_upright_preview_can_mix_turns_to_avoid_a_tall_column() -> None:
    size = (3000, 3000, 2000)
    item = dict(sap_code="A", size=(2000, 1000, 1000), qty=4, rotations=["XYZ", "YXZ"])
    variants = pack_variants(size, [item], 1)
    assert variants
    assert all(validate(size, [item], rows) is None for rows in variants)
    best = variants[0]
    assert {row["rotation"] for row in best} == {"XYZ", "YXZ"}
    assert all(row["pos"][2] == 0 for row in best)


def test_free_rotation_preserves_native_relative_height_order() -> None:
    size = (30400,) * 3
    item = dict(sap_code="P134", size=(12000, 9000, 7000), qty=3, rotations=ROTATIONS)
    heights = []
    for rows in pack_variants(size, [item], 1):
        assert validate(size, [item], rows) is None
        heights.append(max(r["pos"][2] + r["size"][2] for r in rows))
    assert heights == sorted(heights)
    assert heights and min(heights) == 7000


def test_mixed_candidates_keep_every_item_and_respect_payload() -> None:
    size = (38000,) * 3
    items: list[Row] = [
        dict(sap_code="A", size=(5300, 3800, 7600), qty=8, rotations=ROTATIONS, weight_g=10),
        dict(sap_code="B", size=(11000, 5200, 8500), qty=2, rotations=ROTATIONS, weight_g=20),
    ]
    variants = pack_variants(size, items, 1, max_payload_g=120)
    assert len(variants) >= 2
    for rows in variants:
        assert validate(size, items, rows) is None
        assert {(r["type"], r["sequence"]) for r in rows} == {
            (i, n) for i, item in enumerate(items) for n in range(1, item["qty"] + 1)
        }
    assert not pack_variants(size, items, 1, max_payload_g=119)
    assert not pack_variants(size, items, 0)


def test_invalid_or_incomplete_native_alternatives_are_discarded() -> None:
    size = (10000,) * 3
    items = [dict(sap_code="A", size=(1000,) * 3, qty=2, rotations=["XYZ"])]
    result = SimpleNamespace(
        status=PackingStatus.TIME_LIMIT,
        containers=(),
        alternatives=(
            SimpleNamespace(status=PackingStatus.INVALID_RESULT, containers=(None,)),
            SimpleNamespace(status=PackingStatus.FEASIBLE, containers=(None,), unpacked=items),
            SimpleNamespace(status=PackingStatus.TIME_LIMIT, containers=(None,)),
        ),
    )
    with patch.object(Packer, "pack", return_value=result):
        assert not pack_variants(size, items, 1)


def test_large_carton_does_not_fabricate_extra_layouts() -> None:
    size = (60000,) * 3
    item = dict(sap_code="A", size=(5300, 3800, 7600), qty=240, rotations=ROTATIONS)
    with patch.object(Packer, "pack", autospec=True, side_effect=Packer.pack) as native:
        variants = pack_variants(size, [item], 2)
    native.assert_called_once()
    assert variants
    for rows in variants:
        assert validate(size, [item], rows) is None
        assert len(rows) == item["qty"]


def test_large_grid_expands_once() -> None:
    size = (11000, 10000, 10000)
    item = dict(sap_code="A", size=(1000,) * 3, qty=1100, rotations=["XYZ"])
    (rows,) = pack_variants(size, [item], 1)
    assert len({r["pos"] for r in rows}) == 1100
