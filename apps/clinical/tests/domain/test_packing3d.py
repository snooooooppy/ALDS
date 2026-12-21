from copy import deepcopy
from unittest.mock import Mock

import pytest

from alds.adapters.solvers.packvium_adapter import ENGINE, pack_variants
from alds.application.packing_service import solve
from alds.domain.packing3d.geometry import Row, validate
from alds.domain.packing3d.layouts import preview_layouts


@pytest.mark.parametrize(
    ("pos", "message"),
    [
        ((10, 0, 0), None),
        ((0, 0, 10), None),
        ((0, 0, 9), "货物重叠"),
        ((9, 0, 0), "货物重叠"),
        ((1, 0, 10), "底面支撑不足"),
        ((11, 0, 0), "超出箱体"),
    ],
)
def test_geometry(pos: tuple[int, int, int], message: str | None) -> None:
    items = [dict(sap_code="A", size=(10, 10, 10), qty=2, rotations=["XYZ"])]
    placed = [dict(pos=p, type=0, rotation="XYZ") for p in ((0, 0, 0), pos)]
    assert validate((20, 20, 20), items, placed) == message


def test_tall_columns_only_visit_their_current_support() -> None:
    class Placements(list[Row]):
        reads = 0

        def __getitem__(self, index: int) -> Row:  # type: ignore[override]
            self.reads += 1
            return super().__getitem__(index)

    rows = Placements(
        dict(pos=(x, 0, z), type=0, rotation="XYZ") for x in (0, 10) for z in range(100)
    )
    items = [dict(sap_code="A", size=(10, 10, 1), qty=len(rows), rotations=["XYZ"])]
    assert validate((20, 10, 101), items, rows) is None
    assert rows.reads < 8 * len(rows)
    assert rows[-1]["supports"] == [len(rows) - 3]
    assert rows[-1]["layer"] == 100
    rows[-1]["pos"] = (10, 0, 100)
    assert validate((20, 10, 101), items, rows) == "底面支撑不足"


@pytest.mark.parametrize(
    ("sap", "rotation", "pos", "error"),
    [
        ("A", "XYZ", (0, 0, 10), None),
        ("B", "XYZ", (0, 0, 10), None),
        ("A", "YXZ", (0, 0, 10), None),
        ("A", "YXZ", (20, 0, 0), None),
        ("A", "XYZ", (5, 0, 10), "禁止跨盒支撑"),
    ],
)
def test_verify_aligned_support_across_order_lines(
    sap: str, rotation: str, pos: tuple[int, ...], error: str | None
) -> None:
    item = dict(size=(10, 10, 10), rotations=["XYZ", "YXZ"])
    items = [dict(item, sap_code="A", qty=2), dict(item, sap_code=sap, qty=1)]
    placed = [dict(pos=(x, 0, 0), type=0, rotation="XYZ") for x in (0, 10)]
    placed.append(dict(pos=pos, type=1, rotation=rotation))
    assert validate((30, 20, 20), items, placed) == error


def test_same_sku_may_turn_independently_but_must_still_align_with_support() -> None:
    items = [dict(sap_code="A", qty=2, size=(20, 10, 10), rotations=["XYZ", "YXZ"])]
    rows = [
        dict(pos=(0, 0, 0), type=0, rotation="XYZ"),
        dict(pos=(20, 0, 0), type=0, rotation="YXZ"),
    ]
    assert validate((30, 20, 20), items, rows) is None
    rows[1]["pos"] = (0, 0, 10)
    assert validate((30, 20, 20), items, rows) == "底面支撑不足"
    rows[1]["rotation"] = "XZY"
    assert validate((30, 20, 20), items, rows) == "方向不允许"


def test_multiple_bins_unique_instances_and_weight() -> None:
    box: Row = dict(
        box_type="B", size=(10000, 10000, 10000), limits={"SKU": 2}, rule={"max_payload_g": 200}
    )
    req: Row = dict(
        bins=[box, box],
        items=[
            dict(
                size=(5000, 10000, 10000),
                rotations=["XYZ"],
                qty=4,
                line="1",
                sap_code="SKU",
                weight_g=100,
            )
        ],
        alpha="1",
        temperature="2-8℃",
    )
    r = solve(req)
    assert r["status"] == "FEASIBLE"
    assert len({p["instance_id"] for b in r["bins"] for p in b["placements"]}) == 4
    assert r["bins"][0]["metrics"]["center_of_gravity_mm"] == [50, 50, 50]
    box["rule"]["max_payload_g"] = 150
    assert solve(req)["status"] != "FEASIBLE"
    req["items"][0]["weight_g"] = None
    assert solve(req)["status"] == "INVALID_INPUT"


@pytest.fixture
def preview_bin() -> Row:
    return dict(
        engine=ENGINE,
        box_type="B",
        temperature="T",
        inner_size_mm=[304, 304, 304],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code="A",
                position_mm=[0, i // 4 * 85, i % 4 * 65],
                step=i + 1,
                oriented_size_mm=[110, 85, 65],
                rotation="XYZ",
                supported_by=[str(i - 1) if i % 4 else "FLOOR"],
            )
            for i in range(8)
        ],
    )


def test_preview_aliases_preserve_original(preview_bin: Row) -> None:
    before = deepcopy(preview_bin)
    rules: Row = {"products": {"A": {"rotations": ["XYZ"]}}}
    result = preview_layouts(preview_bin, "S", rules, search=pack_variants)
    assert preview_bin == before
    assert result["layout_source"] == ENGINE
    assert result["metrics"]["height_mm"] == 260
    assert {"floor", "balanced", "layered", "compact", "variant_1"} <= result["layouts"].keys()
    assert result["layouts"]["variant_1"] == result["layouts"]["compact"]
    assert all(v["layout_source"] == "packvium" for v in result["layouts"].values())
    centered = result["layouts"]["balanced"]
    assert centered["placements"] == before["placements"]
    best = result["layouts"][result["recommended_mode"]]
    assert best["metrics"]["height_mm"] < centered["metrics"]["height_mm"]
    count = sum(p["position_mm"][2] == 0 for p in centered["placements"])
    assert centered["metrics"]["floor_count"] == count
    assert centered["metrics"]["floor_ratio"] == pytest.approx(count * 110 * 85 / 304**2)
    assert centered["metrics"]["height_mm"] == result["metrics"]["height_mm"]
    assert "center_of_gravity_mm" not in centered["metrics"]
    floor = result["layouts"]["floor"]
    assert centered is floor
    seen = {"FLOOR"}
    for step, row in enumerate(centered["placements"], 1):
        assert row["step"] == step and row["rotation"] == "XYZ"
        assert set(row["supported_by"]) <= seen
        seen.add(row["instance_id"])
    assert len(seen) == 9


def test_preview_preserves_packvium_relative_positions(preview_bin: Row) -> None:
    # A partial upper layer, offset from the lower layer's center.
    positions = [(x, y, 0) for y in (0, 8500, 17000) for x in (0, 11000)]
    positions.extend([(0, 0, 6500), (0, 8500, 6500)])
    placed = [dict(type=0, sequence=8 - i, rotation="XYZ", pos=p) for i, p in enumerate(positions)]
    search = Mock(return_value=[placed])
    result = preview_layouts(preview_bin, "S", {}, search=search)
    search.assert_called_once()
    assert result["layouts"]
    assert result["layouts"]["variant_1"]["placements"] == preview_bin["placements"]
    variant = result["layouts"]["variant_2"]
    assert [r["instance_id"] for r in variant["placements"]] == [str(i) for i in reversed(range(8))]
    assert [r["position_mm"] for r in variant["placements"]] == [
        [coordinate / 100 for coordinate in pos] for pos in positions
    ]
    placed[0]["sequence"] = placed[1]["sequence"]
    assert not preview_layouts(preview_bin, "S", {}, search=search)["layouts"]


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [dict(type=0, sequence=1, rotation="XYZ", pos=(0, 0, 0))],
        [dict(type=7, sequence=1, rotation="XYZ", pos=(0, 0, 0))],
        [dict(type=0, sequence=i + 1, rotation="XYZ", pos=(0, 0, 0)) for i in range(8)],
    ],
)
def test_invalid_preview_keeps_formal_layout(preview_bin: Row, rows: list[Row]) -> None:
    before = deepcopy(preview_bin)
    search = Mock(return_value=[rows])
    result = preview_layouts(preview_bin, "S", {}, search=search)
    assert result["recommended_mode"] == "original" and not result["layouts"]
    assert result["layout_source"] == ENGINE
    assert preview_bin == before


def test_no_local_preview_when_packvium_unavailable(preview_bin: Row) -> None:
    original = preview_layouts(preview_bin, "S", {})
    assert original["recommended_mode"] == "original" and not original["layouts"]
    search = Mock(side_effect=TimeoutError)
    assert preview_layouts(preview_bin, "S", {}, seconds=0, search=search) == original
    search.assert_not_called()
    assert preview_layouts(preview_bin, "S", {}, search=search) == original
    search.assert_called_once()


def test_weighted_preview_uses_real_weights_and_rejects_excess_offset() -> None:
    data: Row = dict(
        box_type="B",
        temperature="T",
        inner_size_mm=[100, 100, 100],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code=sap,
                position_mm=[35 + 20 * i, 40, 0],
                oriented_size_mm=[20] * 3,
                rotation="XYZ",
                supported_by=["FLOOR"],
            )
            for i, sap in enumerate(["heavy", "light"])
        ],
    )
    rules: Row = dict(
        products={"heavy": {"weight_g": 3}, "light": {"weight_g": 1}},
        boxes=[dict(supplier="S", box="B", temperature="T", max_offset_mm=0, max_payload_g=4)],
    )
    centered = [
        dict(type=i, sequence=1, rotation="XYZ", pos=(4500 - i * 2000, 4000, 0)) for i in range(2)
    ]
    search = Mock(return_value=[centered])
    result = preview_layouts(data, "S", rules, search=search)
    assert search.call_args.kwargs == {"max_payload_g": 4}
    assert [s["sap_code"] for s in search.call_args.args[1]] == ["heavy", "light"]
    assert result["layouts"]
    for variant in result["layouts"].values():
        assert variant["metrics"]["center_of_gravity_mm"][:2] == [50, 50]
    # A native layout outside the limit must be rejected, even if shifting
    # the entire layout by hand could center it.
    rows = [dict(type=i, sequence=1, rotation="XYZ", pos=(i * 2000, 0, 0)) for i in range(2)]
    invalid = Mock(return_value=[rows])
    assert not preview_layouts(data, "S", rules, search=invalid)["layouts"]


def test_reject_off_center_native_layout_without_translation() -> None:
    req: Row = dict(
        bins=[dict(box_type="B", size=(10000, 10000, 10000), limits={}, rule={"max_offset_mm": 0})],
        items=[
            dict(
                size=(2000, 2000, 2000),
                rotations=["XYZ"],
                qty=2,
                line="1",
                sap_code="SKU",
                weight_g=100,
            )
        ],
        alpha="1",
        temperature="2-8℃",
    )
    answer = solve(req)
    assert answer["status"] == "VALIDATION_FAILED"
    assert answer["message"] == "重心偏移超限"
    assert not answer["bins"]
    req["bins"][0]["size"] = (4000, 2000, 2000)
    centered = solve(req)
    assert centered["status"] == "FEASIBLE"
    assert centered["bins"][0]["metrics"]["center_of_gravity_mm"] == [20, 10, 10]


def test_mixed_layers_100_items_retain_ids_and_full_support() -> None:
    """Regression for the 410 mm cold-chain carton, using only sizes and counts."""
    sizes = [(5300, 3800, 7600), (11000, 5200, 8500)]
    box = (41000,) * 3
    specs = [
        dict(size=size, qty=qty, sap_code=str(i), line=i, rotations=["XYZ"])
        for i, (size, qty) in enumerate(zip(sizes, [80, 20], strict=True))
    ]
    data = solve(
        dict(
            bins=[dict(box_type="B", size=box, limits={}, rule={})],
            items=specs,
            alpha="1",
            temperature="T",
        )
    )["bins"][0]
    rules: Row = {"products": {s["sap_code"]: {"rotations": ["XYZ"]} for s in specs}}
    result = preview_layouts(data, "S", rules, search=pack_variants)
    assert result["layout_source"] == data["engine"] == ENGINE
    chosen = result["layouts"][result["recommended_mode"]]["metrics"]
    assert chosen["layer_count"] == len(chosen["layers"])
    assert sum(layer["count"] for layer in chosen["layers"]) == 100
    assert all(1 <= layer["regions"] <= layer["count"] for layer in chosen["layers"])
    assert 0 < chosen["floor_ratio"] <= 1 and 0 < chosen["compactness"] <= 1
    for layout in result["layouts"].values():
        assert layout["layout_source"] == "packvium"
        rows = layout["placements"]
        assert {r["instance_id"] for r in rows} == {r["instance_id"] for r in data["placements"]}
        validated = [
            dict(
                type=int(r["sap_code"]),
                rotation=r["rotation"],
                pos=tuple(round(v * 100) for v in r["position_mm"]),
            )
            for r in rows
        ]
        assert not validate(box, specs, validated)
        for step, (r, p) in enumerate(zip(rows, validated, strict=True), 1):
            assert r["step"] == step
            assert r["supported_by"] == (
                [rows[k]["instance_id"] for k in p["supports"]] or ["FLOOR"]
            )


def test_large_grid_and_prohibited_stacking() -> None:
    data: Row = dict(
        box_type="B",
        temperature="T",
        inner_size_mm=[400, 400, 30],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code="A",
                position_mm=[i % 40 * 10, i // 40 * 10, 0],
                oriented_size_mm=[10, 10, 10],
                rotation="XYZ",
                supported_by=["FLOOR"],
            )
            for i in range(1100)
        ],
    )
    result = preview_layouts(
        data,
        "S",
        {"products": {"A": {"max_layers": 1, "weight_g": 1, "max_above_g": 0}}},
        search=pack_variants,
    )
    assert result["recommended_mode"] != "original"
    assert all(v["layout_source"] == "packvium" for v in result["layouts"].values())
    assert all(v["metrics"]["floor_count"] == 1100 for v in result["layouts"].values())


def test_maximum_weight_above_checks_entire_support_chain() -> None:
    from alds.domain.packing3d.geometry import load_ok

    rows = [dict(type=0, supports=[]), dict(type=1, supports=[0]), dict(type=2, supports=[1])]
    assert not load_ok(rows, [{"max_above_g": 19}, {}, {}], [10, 10, 10])
    assert load_ok(rows, [{"max_above_g": 20}, {}, {}], [10, 10, 10])


@pytest.mark.parametrize("locked", [False, True])
def test_mixed_carton_preserves_split_lines_and_directions(locked: bool) -> None:
    from alds.domain.packing3d.layers import ROTATIONS

    items = [
        dict(size=size, qty=qty, line=i, sap_code=sap, rotations=["XYZ"] if locked else ROTATIONS)
        for i, (size, qty, sap) in enumerate(
            [
                ((5300, 3800, 7600), 40, "A"),
                ((11000, 5200, 8500), 20, "B"),
                ((5300, 3800, 7600), 40, "A"),
            ]
        )
    ]
    req = dict(
        bins=[dict(box_type="56L", size=(38000,) * 3, limits={}, rule={})],
        items=items,
        alpha="0.8",
        temperature="2-8℃",
    )
    box = solve(req)["bins"][0]
    rows = box["placements"]
    assert {p["instance_id"] for p in rows} == {
        f"{i}-{n}" for i, qty in enumerate([40, 20, 40]) for n in range(1, qty + 1)
    }
    assert all(p["supported_by"] for p in rows)
    for sap in ("A", "B"):
        directions = {p["rotation"] for p in rows if p["sap_code"] == sap}
        assert directions and directions <= ({"XYZ"} if locked else set(ROTATIONS))
    seen: dict[str, Row] = {}
    for row in rows:
        (support,) = row["supported_by"]
        if support != "FLOOR":
            assert seen[support]["sap_code"] == row["sap_code"]
            assert seen[support]["position_mm"][:2] == row["position_mm"][:2]
            assert seen[support]["oriented_size_mm"][:2] == row["oriented_size_mm"][:2]
        seen[row["instance_id"]] = row


def _two_cubes() -> Row:
    return dict(
        box_type="box",
        temperature="T",
        engine=ENGINE,
        inner_size_mm=[120, 60, 60],
        metrics={},
        placements=[
            dict(
                instance_id=f"A-{i + 1}",
                sap_code="A",
                rotation="XYZ",
                oriented_size_mm=[10] * 3,
                position_mm=[0, 0, i * 10],
                step=i + 1,
                supported_by=["FLOOR" if not i else "A-1"],
            )
            for i in range(2)
        ],
    )


def test_preview_collapses_equivalent_positions_and_skips_invalid_candidates() -> None:
    data = _two_cubes()
    before = deepcopy(data)
    row = dict(type=0, rotation="XYZ")
    valid = [dict(row, sequence=1, pos=(0, 0, 0)), dict(row, sequence=2, pos=(1000, 0, 0))]
    # Swapping identical items, rotating a cube or shifting the entire layout
    # must not offer the viewer another copy of the same arrangement.
    duplicate = [
        dict(row, sequence=2, rotation="ZYX", pos=(2000, 500, 0)),
        dict(row, sequence=1, pos=(3000, 500, 0)),
    ]
    unsupported = [valid[0], dict(row, sequence=2, pos=(1000, 0, 1000))]
    collision = [valid[0], dict(row, sequence=2, pos=(900, 0, 0))]
    search = Mock(
        return_value=[
            valid[:1],
            unsupported,
            [dict(valid[0], sequence=99), valid[1]],
            valid,
            duplicate,
            collision,
            [valid[0], dict(valid[1], sequence=1)],
        ]
    )
    result = preview_layouts(data, "S", {}, search=search)
    variants = [v for k, v in result["layouts"].items() if k.startswith("variant_")]
    assert [v["metrics"]["height_mm"] for v in variants] == [20, 10]
    assert variants[0]["placements"] == data["placements"]
    assert data == before
    assert search.call_count == 1


def test_preview_caps_verified_choices_and_retains_distinct_billed_layout() -> None:
    data = _two_cubes()
    candidates = [
        [
            dict(type=0, sequence=1, rotation="XYZ", pos=(0, 0, 0)),
            dict(type=0, sequence=2, rotation="XYZ", pos=(1000 + gap, 0, 0)),
        ]
        for gap in range(0, 6000, 500)
    ]
    result = preview_layouts(data, "S", {}, search=Mock(return_value=candidates))
    modes = [key for key in result["layouts"] if key.startswith("variant_")]
    assert modes == [f"variant_{i}" for i in range(1, 11)]
    assert result["layouts"]["variant_1"]["placements"] == data["placements"]


def test_preview_hides_invalid_rotations_and_overloaded_stacks_individually() -> None:
    data = _two_cubes()
    rules = {"products": {"A": {"weight_g": 20, "max_above_g": 0, "rotations": ["XYZ"]}}}
    row = dict(type=0, rotation="XYZ", sequence=2)
    first = dict(row, sequence=1, pos=(0, 0, 0))
    search = Mock(
        return_value=[
            [first, dict(row, pos=(0, 0, 1000))],
            [first, dict(row, rotation="YXZ", pos=(0, 2000, 0))],
            [first, dict(row, pos=(1000, 0, 0))],
        ]
    )
    result = preview_layouts(data, "S", rules, search=search)
    modes = [key for key in result["layouts"] if key.startswith("variant_")]
    assert modes == ["variant_1"]
    assert result["layouts"]["variant_1"]["metrics"]["floor_count"] == 2
