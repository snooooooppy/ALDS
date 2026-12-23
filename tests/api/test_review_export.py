"""Review exports keep the original ticket and row even outside the shipment subset."""

from io import BytesIO
from urllib.parse import unquote

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from .test_simulations import (
    _order_csv,
    _order_id,
    _order_row,
    _path_order_id,
    _seed_all,
    _seed_datasets,
)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_review_export_declares_binary_workbook(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    responses = paths["/api/v1/datasets/review/export"]["post"]["responses"]
    assert responses["200"]["content"] == {XLSX: {"schema": {"type": "string", "format": "binary"}}}


def test_review_download_uses_unsaved_rows_without_changing_orders(client: TestClient) -> None:
    _seed_all(client)
    saved = client.get("/api/v1/orders").json()
    rows = [dict(r) for r in saved["rows"]]
    payload = {"rows": rows, "origin": "苏州", "suppliers": ["S1"]}
    url = "/api/v1/datasets/review/export"
    empty = client.post(url, json=payload)
    assert load_workbook(BytesIO(empty.content))["待维护清单"].max_row == 1

    rows[0].update(drug_sap="000002")
    rows[1].update(drug_sap="=1+1", hospital_city="未知城市", zone_raw="未知温区")
    issues = client.post("/api/v1/datasets/review", json=payload).json()
    response = client.post(url, json=payload)
    assert response.is_success, response.text
    assert response.headers["content-type"] == XLSX
    assert "待维护清单.xlsx" in unquote(response.headers["content-disposition"])
    sheet = load_workbook(BytesIO(response.content))["待维护清单"]
    assert sheet.max_row == len(issues) + 1 == 5
    assert sheet["C2"].value == "000002"
    assert sheet["C3"].value == "'=1+1" and sheet["C3"].data_type == "s"
    assert [r[:4] for r in list(sheet.values)[1:]] == [
        (1, _order_id("P001", "01"), "000002", "物料尺寸"),
        (2, _order_id("P002", "02"), "'=1+1", "物料尺寸"),
        (2, _order_id("P002", "02"), "'=1+1", "供应商报价"),
        (2, _order_id("P002", "02"), "'=1+1", "运输温区"),
    ]
    assert client.get("/api/v1/orders").json() == saved


def test_all_missing_dimensions_have_a_checklist_without_a_simulation(client: TestClient) -> None:
    _seed_datasets(client)
    rows = [{**_order_row("ALL", "01", "1"), "药物SAP编码": "UNKNOWN"}]
    response = client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    )
    assert response.is_success
    scope = {"suppliers": ["S1"]}
    blocked = client.post("/api/v1/simulations", json={"parameters": scope})
    assert blocked.status_code == 422 and blocked.json()["code"] == "ORDER_LINES_EXCLUDED"
    report = client.post(
        "/api/v1/datasets/review/export",
        json={"rows": response.json()["orders"], "origin": "苏州", **scope},
    )
    sheet = load_workbook(BytesIO(report.content))["待维护清单"]
    assert sheet.max_row == 2
    assert sheet["B2"].value == _order_id("ALL", "01")
    assert "缺少产品尺寸" in sheet["E2"].value
    assert sheet["G2"].value == "未发运"


def test_confirming_subset_keeps_gaps_only_in_internal_report(client: TestClient) -> None:
    _seed_datasets(client)
    partial = _order_row("PARTIAL", "02", "1")
    rows = [
        _order_row("SKIP", "01", "1"),
        partial,
        {**partial, "药物SAP编码": "000250"},
        _order_row("SHIP", "03", "1"),
        {**_order_row("CITY", "04", "1"), "医院所在城市": "临汾市"},
    ]
    assert client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).is_success
    result = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}}).json()
    sid = result["simulation_id"]
    url = "/api/v1/simulations/" + sid
    selection = {"revisions": {_order_id("SHIP", "03"): 0}}
    confirmed = client.post(url + "/shipment?confirm=true", json=selection)
    assert confirmed.is_success, confirmed.text
    assert confirmed.json()["cost"]["total"] == 1
    report = "/api/v1/reports/" + sid
    workbook = load_workbook(BytesIO(client.get(report + "/simulation").content))
    problems = list(workbook["异常内容"].values)
    assert len(problems) == 3
    assert problems[0][-4:] == ("订单行号", "药物SAP编码", "待维护项目", "发运状态")
    assert problems[1][0] == _order_id("PARTIAL", "02")
    assert problems[1][-4:] == (3, "000250", "物料尺寸", "未发运")
    assert "缺少产品尺寸" in problems[1][7] and "整票" in problems[1][9]
    assert problems[2][-4:] == (5, "SAP1", "供应商报价", "未发运")
    assert "临汾市" in problems[2][7]
    booking = load_workbook(BytesIO(client.get(report + "/appointment").content))
    assert [r[1] for r in list(booking["原订单推荐信息"].values)[1:]] == ["SHIP"]


def test_invalid_excel_character_in_pending_row_does_not_block_shipment(client: TestClient) -> None:
    _seed_datasets(client)
    rows = [
        {**_order_row("BAD", "01", "1"), "药物SAP编码": "SAP\x0b123"},
        _order_row("SHIP", "02", "1"),
    ]
    imported = client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    )
    assert imported.is_success
    checklist = client.post(
        "/api/v1/datasets/review/export",
        json={"rows": imported.json()["orders"], "origin": "苏州", "suppliers": ["S1"]},
    )
    assert checklist.is_success
    sheet = load_workbook(BytesIO(checklist.content))["待维护清单"]
    assert sheet["C2"].value == "SAP\ufffd123"
    assert "SAP\ufffd123" in sheet["E2"].value
    assert client.get("/api/v1/orders").json()["rows"][0]["drug_sap"] == "SAP\x0b123"

    sim = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}}).json()
    sid = sim["simulation_id"]
    oid = _order_id("SHIP", "02")
    confirmed = client.post(
        f"/api/v1/simulations/{sid}/shipment?confirm=true", json={"revisions": {oid: 0}}
    )
    assert confirmed.is_success and confirmed.json()["order_ids"] == [oid]
    book = load_workbook(BytesIO(client.get(f"/api/v1/reports/{sid}/simulation").content))
    assert book["异常内容"]["M2"].value == "SAP\ufffd123"
    assert "SAP\ufffd123" in book["异常内容"]["H2"].value


def test_manual_rate_does_not_release_a_ticket_without_a_route(client: TestClient) -> None:
    _seed_datasets(client)
    rows = [
        {**_order_row("P001", "01", "1"), "医院所在城市": "苏州"},
        _order_row("P002", "02", "3"),
    ]
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).raise_for_status()
    sim = (
        client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
        .raise_for_status()
        .json()
    )
    assert list(sim["pending_orders"]) == [_order_id("P001", "01")]
    sid = sim["simulation_id"]
    url = "/api/v1/simulations/" + sid
    oid = _order_id("P002", "02")
    saved = client.patch(
        url + "/orders/" + _path_order_id(oid),
        json={
            "expected_revision": 0,
            "supplier_id": "S1",
            "segments": [{"unit_id": oid, "box_id": "B2", "box_count": 1, "unit_price": "123.45"}],
        },
    )
    assert saved.is_success, saved.text
    assert client.post(url + "/shipment?confirm=true", json={"revisions": {oid: 1}}).is_success
    book = load_workbook(BytesIO(client.get(f"/api/v1/reports/{sid}/simulation").content))
    problems = list(book["异常内容"].values)[1:]
    assert len(problems) == 1
    assert problems[0][0] == _order_id("P001", "01")
    assert problems[0][-4:] == (1, "SAP1", "供应商报价", "未发运")
    assert "苏州 至 苏州" in problems[0][7]
    pool = book["竞价池比价"]
    assert pool.max_row == 2 and pool["A2"].value == oid
    assert pool["C2"].value == "人工指定·已计入"
    assert pool["D2"].value == pool["M2"].value == 123.45
    assert pool["J2"].value == 200 and pool["K2"].value is None
    assert pool["O2"].value == "暂无可比报价"
    assert book["成本汇总"]["B4"].value == 195
    assert book["成本汇总"]["B5"].value == 71.55
    assert book["成本汇总"]["C7"].value == 0
