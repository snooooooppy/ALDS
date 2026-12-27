import time
from decimal import Decimal
from importlib.metadata import version
from io import BytesIO
from math import prod
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.domain.master import FIELDS

from .test_simulations import _replace_master

pytestmark = pytest.mark.usefixtures("solver_defaults")


def _wait_done(client: TestClient, url: str) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = client.get(url).raise_for_status().json()
        if job["status"] == "DONE":
            return
        assert job["status"] != "ERROR", job
        time.sleep(0.03)
    pytest.fail("装箱预览未在 10 秒内完成")


def upload(client: TestClient, kind: str, rows: str) -> int:
    if kind == "geo":
        rows = "\n".join(r + ",1" for r in rows.splitlines())
    header = ",".join(FIELDS[kind].values())
    data = (header + "\n" + rows + "\n").encode()
    return client.post(
        f"/api/v1/datasets/{kind}/import", files={"files": ("data.csv", data, "text/csv")}
    ).status_code


@pytest.mark.parametrize("value", ["2-8℃、15-25℃", "2-8℃|干冰", "全部适用", "G1", ""])
def test_exact_zone(client: TestClient, value: str) -> None:
    assert upload(client, "geo", f"A,B,300,300,300,{value}") == 422
    assert upload(client, "quotes", f"A,苏州,北京,{value},B,3,24") == 422


def test_equivalent_temperature_is_normalized_on_all_tables(client: TestClient) -> None:
    _replace_master(client, geo=[], pv=[], quotes=[])
    assert upload(client, "geo", "A,B,300,300,300,2~8℃") == 200
    assert upload(client, "quotes", "A,苏州,北京,2~8℃,B,3,24") == 200
    assert upload(client, "pv", "SAP1,示例药品,2~8℃,50,40,20") == 200
    for kind in ("pv", "geo", "quotes"):
        preview = client.get(f"/api/v1/datasets/{kind}/preview").json()
        assert preview["rows"][0][list(FIELDS[kind]).index("temperature")] == "2-8℃"


def test_contracts(client: TestClient) -> None:
    assert client.get("/api/v1/datasets").json()["missing"] == []
    for kind, width in (("quotes", 7), ("geo", 7), ("pv", 6)):
        book = load_workbook(BytesIO(client.get(f"/api/v1/templates/{kind}").content))
        sheet = book.worksheets[0]
        assert sheet.max_column == width
        assert sheet.data_validations.count == 1
    _replace_master(client, geo=[], pv=[], quotes=[])
    conflict = "S0,B,300,300,300,2-8℃\nS0,B,301,300,300,2~8℃"
    assert upload(client, "geo", conflict) == 422
    assert client.get("/api/v1/datasets/suppliers").json() == []
    geo = "\n".join(f"S{i},B,300,300,300,2-8℃" for i in range(205))
    assert upload(client, "geo", geo) == 200
    assert len(client.get("/api/v1/datasets/suppliers").json()) == 205
    conflict = "S0,苏州,北京,2-8℃,B,1,24\nS0,苏州,北京市,2-8℃,B,2,24"
    assert upload(client, "quotes", conflict) == 422
    quotes = "\n".join(f"S{i},苏州,北京,2-8℃,B,1,24" for i in range(205))
    assert upload(client, "quotes", quotes) == 200
    assert len(client.get("/api/v1/datasets/suppliers").json()) == 205


def _sample_order(client: TestClient) -> dict[str, str]:
    row = client.post("/api/v1/orders/sample").raise_for_status().json()["orders"][0]
    client.delete("/api/v1/orders/sample").raise_for_status()
    _replace_master(client, geo=[], pv=[], quotes=[])
    return row


def test_temperature_price_geometry_and_revision(client: TestClient) -> None:
    sample = _sample_order(client)
    sap = sample["drug_sap"]
    rows = [dict(sample, zone_raw=t, qty="1", hospital_city="北京市") for t in ("2-8℃", "15-25℃")]
    assert client.put("/api/v1/orders", json={"rows": rows}).status_code == 200
    assert upload(client, "pv", f"{sap},示例药品,2-8℃,250,100,100") == 200
    assert upload(client, "geo", "A,B,507,507,507,2-8℃\nA,B,200,300,300,15-25℃") == 200
    assert upload(client, "quotes", "A,苏州,北京,2-8℃,B,301,24\nA,苏州,北京,15-25℃,B,401,24") == 200
    assert client.post("/api/v1/datasets/validate").json() == []
    params = {"suppliers": ["A"], "mode": "enforce_3d"}
    r = client.post("/api/v1/simulations", json={"parameters": params})
    assert r.status_code == 200, r.text
    assert r.json()["orders"][0]["selected_supplier_id"] == "A"
    locked = {**params, "rules": {"products": {sap: {"rotations": ["XYZ"]}}}}
    r = client.post("/api/v1/simulations", json={"parameters": locked})
    assert r.json()["orders"][0]["selected_supplier_id"] is None
    r = client.post(
        "/api/v1/simulations",
        json={
            "parameters": {**params, "rules": {"products": {sap: {"rotations": ["XYZ", "YXZ"]}}}}
        },
    )
    assert r.status_code == 200, r.text
    sim = r.json()
    order = sim["orders"][0]
    assert order["current_amount"] == "702.00"
    assert order["proposals"][0]["packing_status"] == "FEASIBLE"
    path = (
        "/api/v1/simulations/"
        + sim["simulation_id"]
        + "/orders/"
        + quote(order["order_id"], safe="")
    )
    job = client.post(path + "/packing-jobs?revision=0")
    assert job.status_code == 202
    url = "/api/v1/packing-jobs/" + job.json()["job_id"]
    _wait_done(client, url)
    bins = client.get(url + "/plans").raise_for_status().json()[0]["bins"]
    assert len(bins) == 2
    original = client.get(url + "/plans/1/original").raise_for_status().json()
    assert len(original) == 2 and all("layouts" not in b for b in original)
    assert {b["temperature"] for b in bins} == {"2-8℃", "15-25℃"}
    for b in bins:
        detail = client.get(url + "/plans/1/bins/" + b["bin_id"]).json()
        assert detail["placements"] == original[int(b["bin_id"]) - 1]["placements"]
        assert len(detail["placements"]) == 1
        assert detail["schema_version"] == "1.1"
        assert detail["engine"] == f"Packvium {version('packvium')}"
        assert detail["layouts"]["compact"]["layout_source"] == "packvium"
        assert detail["layouts"]["variant_1"] == detail["layouts"]["compact"]
        assert {"layered", "compact", "balanced"} <= detail["layouts"].keys()
        assert detail["recommended_mode"] in detail["layouts"]
        for layout in detail["layouts"].values():
            assert layout["metrics"]["layers"][0]["count"] == 1
            assert layout["placements"][0]["rotation"] in ("XYZ", "YXZ")
        assert client.get(url + "/plans/1/bins/" + b["bin_id"]).json() == detail
        if b["temperature"] == "15-25℃":
            assert detail["placements"][0]["rotation"] == "YXZ"
            assert "variant_2" not in detail["layouts"]
    assert (
        client.patch(
            path, json={"supplier_id": "A", "segments": [], "expected_revision": 0}
        ).status_code
        == 200
    )
    assert client.get(url).status_code == 409
    assert client.delete(url).status_code == 204


def test_edit_and_roundtrip(client: TestClient) -> None:
    _replace_master(client, geo=[["A", "B", "200", "200", "200", "-25至-15℃"]], pv=[], quotes=[])
    row = ["A", "苏州", "北京", "-25至-15℃", "B", "100", "24"]
    assert upload(client, "quotes", ",".join(row)) == 200
    base = "/api/v1/datasets/quotes"
    after = [*row[:-2], "102", "24"]
    assert client.patch(base + "/rows/0", json={"before": row, "values": after}).status_code == 204
    assert client.patch(base + "/rows/0", json={"before": row, "values": after}).status_code == 409
    export = client.get(base + "/export").content
    assert client.post(base + "/import", files={"files": ("rates.xlsx", export)}).status_code == 200
    assert client.get(base + "/preview").json()["rows"] == [after]


def test_enforced_adjustment_and_stale_session(client: TestClient) -> None:
    row = client.post("/api/v1/orders/sample").json()["orders"][0]
    assert client.put("/api/v1/orders", json={"rows": [row]}).status_code == 200
    supplier = client.get("/api/v1/datasets/suppliers").json()[0]
    res = client.post(
        "/api/v1/simulations", json={"parameters": {"suppliers": [supplier], "mode": "enforce_3d"}}
    ).json()
    order = res["orders"][0]
    segment = order["proposals"][0]["segments"][0]
    base = "/api/v1/simulations/" + res["simulation_id"]
    path = base + "/orders/" + quote(order["order_id"], safe="")
    bad = {
        "expected_revision": 0,
        "segments": [{"unit_id": segment["unit_id"], "box_id": segment["box_id"], "box_count": 6}],
    }
    assert client.patch(path, json=bad).status_code == 422
    assert client.get(base).json()["orders"][0]["revision"] == 0
    job = client.post(path + "/packing-jobs?revision=0").json()
    url = "/api/v1/packing-jobs/" + job["job_id"]
    _wait_done(client, url)
    plans = client.get(url + "/plans").raise_for_status().json()
    assert isinstance(plans, list) and len(plans) >= 2
    client.put("/api/v1/orders", json={"rows": [row]})
    assert client.get(url).status_code == 409


def test_supported_mix_selects_56l_before_70l(client: TestClient) -> None:
    sample = _sample_order(client)
    rows = [
        dict(sample, drug_sap=sap, qty=qty, zone_raw="2-8℃", hospital_city="合肥市")
        for sap, qty in [("CN04-IBI310020", "80"), ("CN04-IBI310019", "20")]
    ]
    assert client.put("/api/v1/orders", json={"rows": rows}).status_code == 200
    products = "CN04-IBI310020,药品A,2-8℃,53,38,76\nCN04-IBI310019,药品B,2-8℃,110,52,85"
    assert upload(client, "pv", products) == 200
    boxes = [(28, 295, "132.8"), (56, 380, "141.1"), (70, 410, "170.15")]
    geo = "\n".join(f"A,B{v},{d},{d},{d},2-8℃" for v, d, _ in boxes)
    quotes = "\n".join(f"A,苏州,合肥,2-8℃,B{v},{price},24" for v, _, price in boxes)
    assert upload(client, "geo", geo) == 200
    assert upload(client, "quotes", quotes) == 200
    params = {"suppliers": ["A"], "mode": "enforce_3d", "alpha": "0.80"}
    r = client.post("/api/v1/simulations", json={"parameters": params})
    assert r.status_code == 200, r.text
    (order,) = r.json()["orders"]
    assert order["current_amount"] == "141.10"
    assert order["proposals"][0]["packing_status"] == "FEASIBLE"

    base = "/api/v1/simulations/" + r.json()["simulation_id"]
    path = base + "/orders/" + quote(order["order_id"], safe="")
    job = client.post(path + "/packing-jobs?revision=0").raise_for_status().json()
    url = "/api/v1/packing-jobs/" + job["job_id"]
    _wait_done(client, url)
    detail_url = url + "/plans/1/bins/1"
    detail = client.get(detail_url).raise_for_status().json()
    assert detail["box_type"] == "B56"
    assert "uniform_rotation" not in detail["checks"]
    assert "same_sku_stack" not in detail["checks"]
    for key in ("single_support", "aligned_stack", "rotation", "top_loading"):
        assert detail["checks"][key] == "PASS"
    layouts = detail["layouts"]
    for view in (detail, *layouts.values()):
        tops = {}
        loaded: dict[str, Any] = {}
        for p in view["placements"]:
            assert p["rotation"] in {"XYZ", "YXZ", "XZY", "ZXY"}
            x, y, z = p["position_mm"]
            tops[x, y] = z + p["oriented_size_mm"][2]
            (parent,) = p["supported_by"]
            if parent == "FLOOR":
                assert p["position_mm"][2] == 0
            else:
                under = loaded[parent]
                assert p["sap_code"] == under["sap_code"]
                assert p["position_mm"][:2] == under["position_mm"][:2]
                assert p["oriented_size_mm"][:2] == under["oriented_size_mm"][:2]
                assert p["position_mm"][2] == under["position_mm"][2] + under["oriented_size_mm"][2]
            loaded[p["instance_id"]] = p
        assert len(loaded) == 100
        assert view["metrics"]["column_height_spread_mm"] == max(tops.values()) - min(tops.values())
    count = sum(name.startswith("variant_") for name in layouts)
    assert 2 <= count <= 10
    contents = {p["instance_id"]: p["sap_code"] for p in detail["placements"]}
    assert len(contents) == 100
    signatures = set()
    for i in range(1, count + 1):
        layout = layouts[f"variant_{i}"]
        assert layout["layout_source"] == "packvium"
        placements = layout["placements"]
        assert {p["instance_id"]: p["sap_code"] for p in placements} == contents
        left = min(p["position_mm"][0] for p in placements)
        front = min(p["position_mm"][1] for p in placements)
        signatures.add(
            tuple(
                sorted(
                    (
                        p["sap_code"],
                        tuple(p["oriented_size_mm"]),
                        round(p["position_mm"][0] - left, 2),
                        round(p["position_mm"][1] - front, 2),
                        p["position_mm"][2],
                    )
                    for p in placements
                )
            )
        )
    # Stack quality is measured from the approved coordinates, without
    # moving or replacing the billed layout when alternatives are available.
    assert detail["recommended_mode"] == "variant_1"
    assert layouts["variant_1"]["placements"] == detail["placements"]
    for view in (detail, *layouts.values()):
        rows = view["placements"]
        metrics = view["metrics"]
        levels = sorted({p["position_mm"][2] for p in rows})
        assert metrics["layer_count"] == len(levels)
        assert [layer["z_mm"] for layer in metrics["layers"]] == levels
        assert metrics["height_mm"] == max(
            p["position_mm"][2] + p["oriented_size_mm"][2] for p in rows
        )
        volumes = [prod(p["oriented_size_mm"]) for p in rows]
        moment = sum(
            volume * (p["position_mm"][2] + p["oriented_size_mm"][2] / 2)
            for volume, p in zip(volumes, rows, strict=True)
        )
        assert metrics["center_height_mm"] == pytest.approx(moment / sum(volumes))
        assert "center_of_gravity_mm" not in metrics
        assert metrics["floor_count"] == sum(p["position_mm"][2] == 0 for p in rows)
    assert len(signatures) == count
    assert client.get(detail_url).json() == detail
    assert client.get(base).json()["orders"][0] == order
    assert client.delete(url).status_code == 204


@pytest.mark.parametrize("mode", ["scalar", "preview_3d", "shadow_3d", "enforce_3d"])
def test_all_modes_require_a_verified_automatic_layout(client: TestClient, mode: str) -> None:
    sample = _sample_order(client)
    row = dict(sample, qty="1", zone_raw="2-8℃", hospital_city="北京市")
    assert client.put("/api/v1/orders", json={"rows": [row]}).is_success
    sap = row["drug_sap"]
    assert upload(client, "pv", f"{sap},示例药品,2-8℃,250,50,50") == 200
    assert upload(client, "geo", "S,B1,200,200,200,2-8℃\nS,B2,300,300,300,2-8℃") == 200
    assert upload(client, "quotes", "S,苏州,北京,2-8℃,B1,20,24\nS,苏州,北京,2-8℃,B2,90,24") == 200
    params: dict[str, Any] = dict(
        suppliers=["S"],
        mode=mode,
        strategy="cost",
        rules={
            "products": {sap: {"rotations": ["XYZ"]}},
            "boxes": [dict(supplier="S", box="B2", temperature="2-8℃", reserved_height_mm=50)],
        },
    )
    sim = client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status().json()
    (order,) = sim["orders"]
    assert order["current_amount"] == "90.00"
    (segment,) = order["proposals"][0]["segments"]
    assert segment["box_id"] == "B2"
    assert Decimal(segment["volume_utilization"]) == Decimal("0.625") / 18
    params["rules"]["boxes"][0]["reserved_height_mm"] = 260
    sim = client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status().json()
    assert sim["orders"][0]["selected_supplier_id"] is None


def test_cibi363a103_cheaper_bill_survives_adaptive_preview(client: TestClient) -> None:
    sample = _sample_order(client)
    products = [
        ("CN04-011", 50, "53,38,76"),
        ("CN04-IBI363009", 20, "65,52,85"),
        ("CN05-IBI363002", 2, "74,58,76"),
        ("CN05-IBI363012", 10, "118,23,109"),
    ]
    rows = [
        dict(
            sample,
            plan_id="CIBI363A103",
            center_id="001",
            drug_sap=sap,
            qty=str(n),
            zone_raw="2-8℃",
            hospital_city="杭州市",
        )
        for sap, n, _ in products
    ]
    client.put("/api/v1/orders", json={"rows": rows}).raise_for_status()
    assert (
        upload(client, "pv", "\n".join(f"{sap},药品,2-8℃,{size}" for sap, _, size in products))
        == 200
    )
    boxes = [
        ("28L", "297,297,280", "132.80"),
        ("56L", "375,375,365", "141.10"),
        ("70L", "490,360,360", "170.15"),
        ("97L", "460,478,447", "170.15"),
        ("130L", "461,629,465", "190.90"),
    ]
    assert upload(client, "geo", "\n".join(f"A,{key},{size},2-8℃" for key, size, _ in boxes)) == 200
    assert (
        upload(
            client,
            "quotes",
            "\n".join(f"A,苏州,杭州,2-8℃,{key},{price},48" for key, _, price in boxes),
        )
        == 200
    )
    params = {"suppliers": ["A"], "mode": "enforce_3d", "alpha": "0.80"}
    sim = client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status().json()
    (order,) = sim["orders"]
    assert order["current_amount"] == "132.80"
    assert order["minimum_cost_confirmed"] and order["cost_review_reason"] is None
    assert order["proposals"][0]["segments"][0]["minimum_cost_confirmed"] is True
    base = "/api/v1/simulations/" + sim["simulation_id"]
    job = (
        client.post(
            base + "/orders/" + quote(order["order_id"], safe="") + "/packing-jobs?revision=0"
        )
        .raise_for_status()
        .json()
    )
    url = "/api/v1/packing-jobs/" + job["job_id"]
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not client.get(url + "/plans").json():
        time.sleep(0.05)
    path = url + "/plans/1/bins/1"
    original = client.get(url + "/plans/1/original").raise_for_status().json()[0]
    assert original["box_type"] == "28L" and len(original["placements"]) == 82
    assert client.get(path + "?stage=3").status_code == 422
    for stage in (0, 1):
        detail = client.get(path, params={"stage": stage}).raise_for_status().json()
        assert detail["placements"] == original["placements"]
        assert detail["preview_rank"][0] <= detail["metrics"]["isolated_upper_count"]
        assert detail["search_depth"] in (0, 1, 2)
    assert client.get(base).json()["orders"][0]["current_amount"] == "132.80"
