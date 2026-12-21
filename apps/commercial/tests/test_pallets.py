import json
from dataclasses import replace
from pathlib import Path

import pytest

from commercial.pallet_example import PALLETS, checked_scene, solve_example


def test_viewer_snapshot_and_live_solver():
    path = Path(__file__).resolve().parents[1] / "web/src/examples/pallets.json"
    for scene in (json.loads(path.read_text()), solve_example()):
        rows = []
        for p in scene["placements"]:
            index = next(i for i, x in enumerate(PALLETS) if x.uid == p["instance_id"])
            rows.append(
                dict(
                    type=index,
                    pos=tuple(int(x * 100) for x in p["position_mm"]),
                    rotation=p["rotation"],
                )
            )
        assert json.loads(json.dumps(checked_scene(PALLETS, rows))) == json.loads(json.dumps(scene))
    with pytest.raises(RuntimeError, match="UNKNOWN"):
        solve_example(0)


@pytest.mark.parametrize(
    "offset,rotation,message",
    [
        ((0, 0, 100), "XYZ", "落地"),
        ((1100, 0, 0), "XYZ", "重叠"),
        ((3100, 0, 0), "XYZ", "超出"),
        ((1200, 0, 0), "XZY", "方向"),
    ],
)
def test_floor_rules(offset, rotation, message):
    rows = [
        dict(type=0, pos=(0, 0, 0), rotation="XYZ"),
        dict(type=1, pos=tuple(x * 100 for x in offset), rotation=rotation),
    ]
    with pytest.raises(ValueError, match=message):
        checked_scene(PALLETS[:2], rows)


def test_limits_and_conservation():
    row = dict(type=0, pos=(0, 0, 0), rotation="YXZ")
    scene = checked_scene(PALLETS[:1], [row])
    assert scene["placements"][0]["oriented_size_mm"] == [1000, 1200, 1450]
    with pytest.raises(ValueError, match="载重"):
        checked_scene([replace(PALLETS[0], weight_g=2000001)], [row])
    with pytest.raises(ValueError, match="件数"):
        checked_scene(PALLETS[:2], [row])
    with pytest.raises(ValueError, match="重复"):
        checked_scene(PALLETS[:1] * 2, [row])
