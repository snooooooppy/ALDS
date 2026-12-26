from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.application import master_data
from alds.application.samples import sample_orders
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
                box_id=str(index),
                temperature="常温",
                supplier_id="测试物流",
                inner_l_mm=length,
                inner_w_mm=width,
                inner_h_mm="200",
            )
        )
        data["quotes"].append(
            dict(
                box_id=str(index),
                duration_hours="24",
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
    } == {("0", "10"), ("1", "11")}


def test_preview_preserves_invalid_cells_and_never_commits(client: TestClient) -> None:
    sheet = load_workbook(BytesIO(client.get(URL + "/geo/template").content))
    rows = sheet.worksheets[0]
    assert [cell.value for cell in rows[1]] == [
        "供应商",
        "箱型",
        "长（mm）",
        "宽（mm）",
        "高（mm）",
        "适用温区",
        "是否启用",
    ]
    rows.append(["甲", "X", 200, None, "错", "2-8℃", "0"])
    output = BytesIO()
    sheet.save(output)
    before = client.get(URL).json()["revision"]
    preview = client.post(URL + "/geo/preview", files={"file": ("箱型.xlsx", output.getvalue())})
    assert preview.json() == [
        dict(
            supplier_id="甲",
            box_id="X",
            inner_l_mm="200",
            inner_w_mm="",
            inner_h_mm="错",
            enabled="0",
            temperature="2-8℃",
        )
    ]
    assert client.get(URL).json()["revision"] == before


def test_dry_ice_is_an_independent_label_and_noop_preserves_revision(client: TestClient) -> None:
    initial = client.get(URL).json()
    dry = initial["data"]["zones"][-1]
    assert dry["temperature"] == "干冰" and (dry["low"], dry["high"]) == ("-90", "-20")
    assert dry["zone_id"] == "Z07"
    assert client.put(URL, json=initial).json()["revision"] == initial["revision"]
    assert client.get(URL + "/logs").json() == {"items": [], "total": 0}
    initial["data"]["zones"].append(
        dict(temperature="-100~-20℃", name="独立温区", low="-100", high="-20", enabled="1")
    )
    result = client.put(URL, json=initial)
    assert result.is_success, result.text
    added = result.json()["data"]["zones"][-1]
    assert added["zone_id"] == "Z08" and added["temperature"] == "-100至-20℃"
    assert client.get(URL + "/logs").json()["items"][0]["after"] == added


def test_dry_ice_aliases_do_not_share_numeric_boxes_or_quotes(client: TestClient) -> None:
    state = client.get(URL).json()
    data = state["data"]
    numeric = "-100至-20℃"
    data["zones"].append(
        dict(temperature=numeric, name="独立温区", low="-100", high="-20", enabled="1")
    )
    data["geo"], data["quotes"] = [], []
    for temperature, box, price in [("干冰", "dry", "100"), (numeric, "numeric", "10")]:
        common = dict(supplier_id="S", box_id=box, temperature=temperature)
        data["geo"].append(dict(common, inner_l_mm="200", inner_w_mm="200", inner_h_mm="200"))
        data["quotes"].append(
            dict(
                common, origin_city="苏州", dest_city="测试", unit_price=price, duration_hours="24"
            )
        )
    saved = client.put(URL, json=state).raise_for_status().json()
    row = dict(sample_orders()[0], drug_sap="CN03-302003", qty=1, hospital_city="测试")
    ambiguous = dict(row, zone_raw="负20 - 负100℃（干冰待确认）")
    review = dict(rows=[ambiguous], origin="苏州", suppliers=["S"])
    issues = client.post("/api/v1/datasets/review", json=review).raise_for_status().json()
    assert [issue["master"] for issue in issues] == ["zones"]

    rows = [dict(row, zone_raw=zone) for zone in ("负20 - 负100℃（干冰）", numeric)]
    client.put("/api/v1/orders", json={"rows": rows}).raise_for_status()
    result = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S"]}})
    order = result.raise_for_status().json()["orders"][0]
    assert {s["box_id"] for s in order["proposals"][0]["segments"]} == {"dry", "numeric"}
    assert order["current_amount"] == "110.00"

    for name, table in saved["data"].items():
        saved["data"][name] = [r for r in table if r["temperature"] != "干冰"]
    blocked = client.put(URL, json=saved)
    assert blocked.status_code == 422
    assert "温区正在被当次订单使用" in blocked.text


def test_dry_ice_import_accepts_equivalent_marked_ranges(client: TestClient) -> None:
    csv = (
        "supplier_id,box_id,inner_l_mm,inner_w_mm,inner_h_mm,temperature\n"
        "S,A,200,200,200,-100~-20 ℃ (干冰)\n"
        "S,B,200,200,200,负20 - 负100℃（干冰）\n"
        "S,C,200,200,200,-100~-20℃\n"
        "S,D,200,200,200,2-8℃|干冰\n"
    )
    preview = client.post(URL + "/geo/preview", files={"file": ("geo.csv", csv.encode())})
    assert [row["temperature"] for row in preview.json()] == [
        "干冰",
        "干冰",
        "-100至-20℃",
        "2-8℃|干冰",
    ]


def test_new_quotes_require_duration_and_valid_price(client: TestClient) -> None:
    initial = client.get(URL).json()
    pending = dict(initial["data"]["quotes"][0], duration_hours="")
    initial["data"]["quotes"].append(dict(pending, dest_city="待测城市"))
    assert client.put(URL, json=initial).status_code == 422
    initial["data"]["quotes"][-1]["duration_hours"] = "48"
    initial["data"]["quotes"][-1]["unit_price"] = "10.1234"
    assert client.put(URL, json=initial).status_code == 422
    initial["data"]["quotes"][-1]["unit_price"] = "10.123"
    assert client.put(URL, json=initial).is_success
    change = client.get(URL + "/logs").json()
    assert change["total"] == 1
    assert change["items"][0]["after"]["unit_price"] == "10.123"


def test_initial_readiness_tracks_box_dimensions_and_matching_quotes(client: TestClient) -> None:
    def blocked() -> dict[str, int]:
        statuses = client.get("/api/v1/datasets").json()["datasets"]
        return {r["kind"]: r["blocked_count"] for r in statuses}

    assert blocked() == {"pv": 2, "geo": 0, "quotes": 3050}
    initial = client.get(URL).json()
    first = initial["data"]["geo"][0]
    assert set(first) == {
        "supplier_id",
        "box_id",
        "inner_l_mm",
        "inner_w_mm",
        "inner_h_mm",
        "temperature",
        "enabled",
    }
    matches = sum(
        all(q[k] == first[k] for k in ("supplier_id", "box_id", "temperature"))
        for q in initial["data"]["quotes"]
    )
    first["enabled"] = "0"
    assert client.put(URL, json=initial).is_success
    assert blocked() == {"pv": 2, "geo": 0, "quotes": 3050 + matches}

    def box_status() -> dict:
        statuses = client.get("/api/v1/datasets").json()["datasets"]
        return next(item for item in statuses if item["kind"] == "geo")

    status = box_status()
    assert status["disabled_count"] == 1
    assert status["available_count"] == status["row_count"] - 1
    changed = client.get(URL).json()
    changed["data"]["geo"][0]["inner_w_mm"] = "0"
    assert client.put(URL, json=changed).is_success
    assert box_status()["blocked_count"] == 0
    changed = client.get(URL).json()
    changed["data"]["geo"][0]["enabled"] = "1"
    assert client.put(URL, json=changed).is_success
    restored = box_status()
    assert restored["disabled_count"] == 0
    assert restored["blocked_count"] == 1
    assert restored["available_count"] == status["available_count"]
