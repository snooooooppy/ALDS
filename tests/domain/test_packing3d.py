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
    result = preview_layouts(data, "S", {})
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
    result = preview_layouts(data, "S", {})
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
