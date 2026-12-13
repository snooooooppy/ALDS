import pytest

from alds.application.packing_service import solve
from alds.domain.packing3d.geometry import Row, validate


@pytest.mark.parametrize(
    ("pos", "message"),
    [
        ((10, 0, 0), None),
        ((0, 0, 10), None),
        ((9, 0, 0), "货物重叠"),
        ((1, 0, 10), "底面支撑不足"),
        ((11, 0, 0), "超出箱体"),
    ],
)
def test_geometry(pos: tuple[int, int, int], message: str | None) -> None:
    items = [dict(size=(10, 10, 10), qty=2, rotations=["XYZ"])]
    placed = [dict(pos=p, type=0, rotation="XYZ") for p in ((0, 0, 0), pos)]
    assert validate((20, 20, 20), items, placed) == message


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


def test_preview_floor_and_balance_preserve_original() -> None:
    from copy import deepcopy

    from alds.domain.packing3d.layouts import preview_layouts

    data: Row = dict(
        box_type="B",
        temperature="T",
        inner_size_mm=[304, 304, 304],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code="A",
                position_mm=[0, i // 4 * 85, i % 4 * 65],
                oriented_size_mm=[110, 85, 65],
                rotation="XYZ",
                supported_by=[str(i - 1) if i % 4 else "FLOOR"],
            )
            for i in range(8)
        ],
    )
    before = deepcopy(data)
    result = preview_layouts(data, "S", {"products": {"A": {"rotations": ["XYZ"]}}})
    assert data == before
    assert result["metrics"]["height_mm"] == 260
    centered = result["layouts"]["balanced"]
    assert centered["metrics"]["floor_count"] == 6
    assert centered["metrics"]["floor_ratio"] == pytest.approx(6 * 110 * 85 / 304**2)
    assert centered["metrics"]["height_mm"] == 130
    assert centered["metrics"]["offset_mm"] == 0
    assert "center_of_gravity_mm" not in centered["metrics"]
    assert result["layouts"]["floor"]["metrics"]["offset_mm"] > 0
    seen = {"FLOOR"}
    for step, row in enumerate(centered["placements"], 1):
        assert row["step"] == step and row["rotation"] == "XYZ"
        assert set(row["supported_by"]) <= seen
        seen.add(row["instance_id"])
    assert len(seen) == 9
    data["inner_size_mm"] = [383] * 3
    result = preview_layouts(data, "S", {"products": {"A": {"rotations": ["XYZ"]}}})
    assert result["layouts"]["balanced"]["metrics"]["floor_count"] == 8


def test_weighted_preview_uses_real_weights_and_rejects_excess_offset() -> None:
    from alds.domain.packing3d.layouts import preview_layouts

    data: Row = dict(
        box_type="B",
        temperature="T",
        inner_size_mm=[100, 100, 100],
        metrics={},
        placements=[
            dict(
                instance_id=str(i),
                sap_code=sap,
                position_mm=[40, 40, 20 * i],
                oriented_size_mm=[20] * 3,
                rotation="XYZ",
                supported_by=["FLOOR" if not i else "0"],
            )
            for i, sap in enumerate(["heavy", "light"])
        ],
    )
    rules: Row = dict(
        products={"heavy": {"weight_g": 3}, "light": {"weight_g": 1}},
        boxes=[dict(supplier="S", box="B", temperature="T", max_offset_mm=0)],
    )
    result = preview_layouts(data, "S", rules)
    assert result["layouts"]
    for variant in result["layouts"].values():
        assert variant["metrics"]["center_of_gravity_mm"] == [50, 50, 10]
        assert variant["metrics"]["floor_count"] == 2


def test_center_repeated_items_before_rejecting_offset(monkeypatch: pytest.MonkeyPatch) -> None:
    from alds.application import packing_service

    monkeypatch.setattr(packing_service, "supported_layers", lambda *_: [])
    monkeypatch.setattr(
        packing_service,
        "pack",
        lambda *_: ("FEASIBLE", [dict(type=0, pos=(x, 0, 0), rotation="XYZ") for x in (0, 2000)]),
    )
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
    assert answer["status"] == "FEASIBLE"
    box = answer["bins"][0]
    assert box["metrics"]["center_of_gravity_mm"] == [50, 50, 10]
    assert box["placements"][0]["position_mm"] == [30, 40, 0]
    req["bins"][0]["size"] = (10001, 10000, 10000)
    assert solve(req)["status"] == "VALIDATION_FAILED"


def test_mixed_layers_100_items_retain_ids_and_full_support() -> None:
    """Regression for the 410 mm cold-chain carton, using only sizes and counts."""
    from alds.domain.packing3d.layers import ROTATIONS
    from alds.domain.packing3d.layouts import preview_layouts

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
    result = preview_layouts(data, "S", {})
    assert result["metrics"]["height_mm"] == 304
    assert result == preview_layouts(data, "S", {})
    chosen = result["layouts"][result["recommended_mode"]]["metrics"]
    assert chosen["layer_count"] <= 3 and chosen["uneven_heights"] == 0
    assert chosen["floor_ratio"] > 0.9
    assert chosen["height_mm"] <= 224 and chosen["offset_mm"] < 0.01
    assert chosen["compactness"] > 0.99
    assert all(layer["regions"] == 1 for layer in chosen["layers"])
    assert result["layouts"]["compact"]["metrics"]["height_mm"] <= 180
    for layout in result["layouts"].values():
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
        assert not validate(box, [dict(s, rotations=ROTATIONS) for s in specs], validated)
        for step, (r, p) in enumerate(zip(rows, validated, strict=True), 1):
            assert r["step"] == step
            assert r["supported_by"] == (
                [rows[k]["instance_id"] for k in p["supports"]] or ["FLOOR"]
            )


def test_large_grid_and_prohibited_stacking() -> None:
    from alds.domain.packing3d.layouts import preview_layouts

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
        data, "S", {"products": {"A": {"max_layers": 1, "weight_g": 1, "max_above_g": 0}}}
    )
    assert result["recommended_mode"] != "original"
    assert all(v["metrics"]["floor_count"] == 1100 for v in result["layouts"].values())
    assert preview_layouts(data, "S", {}, seconds=0)["recommended_mode"] == "original"


def test_maximum_weight_above_checks_entire_support_chain() -> None:
    from alds.domain.packing3d.geometry import load_ok

    rows = [dict(type=0, supports=[]), dict(type=1, supports=[0]), dict(type=2, supports=[1])]
    assert not load_ok(rows, [{"max_above_g": 19}, {}, {}], [10, 10, 10])
    assert load_ok(rows, [{"max_above_g": 20}, {}, {}], [10, 10, 10])


@pytest.mark.parametrize("locked", [False, True])
def test_supported_layers_preserve_split_lines_and_directions(locked: bool) -> None:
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
    if locked:
        assert all(p["rotation"] == "XYZ" for p in rows)
    else:
        assert max(p["position_mm"][2] + p["oriented_size_mm"][2] for p in rows) <= 186
