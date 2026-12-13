from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application import master_data
from alds.domain import engine, packing

URL = "/api/v1/master"


def test_linked_dimensions_and_named_zone(client: TestClient) -> None:
    initial = client.get(URL).json()
    data = initial["data"]
    data["zones"].append(
        dict(temperature="常温", name="常温运输", low="10", high="30", enabled="1", note="单独发运")
    )
    for index, (length, width) in enumerate([("200", "200"), ("400", "100")]):
        data["geo"].append(
            dict(
                box_ref=str(index),
                temperature="常温",
                inner_l_mm=length,
                inner_w_mm=width,
                inner_h_mm="200",
            )
        )
        data["quotes"].append(
            dict(
                box_ref=str(index),
                temperature="常温",
                origin_city="苏州",
                dest_city="广州",
                supplier_id="测试物流",
                unit_price=str(10 + index),
            )
        )
    result = client.put(URL, json=initial)
    assert result.status_code == 200, result.text[:500]
    assert client.put(URL, json=initial).status_code == 409
    updated = result.json()
    updated["data"]["geo"].pop()
    assert client.put(URL, json=updated).status_code == 422
    assert client.get(URL).json()["revision"] == updated["revision"]
    repo = client.app.state.workspaces.original.datasets.repository
    snapshots = repo.latest_many(["geo", "quotes", "pv"])
    ctx = master_data.prepare(
        {k: list(s.rows) for k, s in snapshots.items()},
        [],
        packing.VolumeRuleConfig(),
        "1",
        repo.temperatures(),
    )
    assert engine.norm_zone_token("常温", ctx["zone_registry"]) == ("常温", "常温", False)
    assert {
        (q["volume_band_id"], q["unit_price"])
        for q in ctx["rates"]
        if q["supplier_id"] == "测试物流"
    } == {("200×200×200mm", "10"), ("400×100×200mm", "11")}


def test_preview_preserves_invalid_cells_and_never_commits(client: TestClient) -> None:
    sheet = load_workbook(BytesIO(client.get(URL + "/geo/template").content))
    sheet.active.append([200, None, "错", "2-8℃"])
    output = BytesIO()
    sheet.save(output)
    before = client.get(URL).json()["revision"]
    preview = client.post(URL + "/geo/preview", files={"file": ("箱型.xlsx", output.getvalue())})
    assert preview.json() == [
        dict(inner_l_mm="200", inner_w_mm="", inner_h_mm="错", temperature="2-8℃")
    ]
    assert client.get(URL).json()["revision"] == before
