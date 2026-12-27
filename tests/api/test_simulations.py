from __future__ import annotations

import csv
import io
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.adapters.spreadsheets.workbooks import build_appointment_workbook, safe_cell
from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings
from alds.domain import schema
from alds.domain.master import FIELDS

CAP_COLUMNS = list(FIELDS["cap"])


def _csv(headers: list[str], rows: list[list[str]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def _row(columns: list[str], **values: str) -> list[str]:
    assert set(values) == set(columns)
    return [values[column] for column in columns]


def _upload(client: TestClient, kind: str, payload: bytes, filename: str | None = None) -> None:
    response = client.post(
        f"/api/v1/datasets/{kind}/import",
        files=[("files", (filename or f"{kind}.csv", payload, "text/csv"))],
    )
    assert response.status_code == 200, response.text


def _replace_master(client: TestClient, **tables: list[list[str]]) -> None:
    """整体设置测试指定的表，避免增量导入把样例与正式初始数据混用。"""
    url = "/api/v1/master"
    state = client.get(url).raise_for_status().json()
    data = state["data"]
    for kind, rows in tables.items():
        data[kind] = [
            dict(
                zip(
                    FIELDS[kind],
                    [*row, "1"] if kind == "geo" and len(row) == 6 else row,
                    strict=True,
                )
            )
            for row in rows
        ]
    response = client.put(url, json={"revision": state["revision"], "data": data})
    assert response.is_success, response.text
    client.headers["X-ALDS-Master"] = response.json()["revision"]


def _seed_datasets(client: TestClient) -> None:
    _replace_master(
        client,
        pv=[["SAP1", "示例药品", "2-8℃", "100", "100", "100"]],
        geo=[
            [supplier, box, inner, inner, inner, "2-8℃"]
            for supplier in ("S1", "S2")
            for box, inner in (("B1", "200"), ("B2", "300"))
        ],
        quotes=[
            [supplier, "苏州", "北京", "2-8℃", box, price, "24"]
            for supplier, small, large in (("S1", "100.00", "200.00"), ("S2", "90.00", "190.00"))
            for box, price in (("B1", small), ("B2", large))
        ],
    )

    cap_rows = [
        _row(CAP_COLUMNS, supplier_id=supplier, box_id=box, sap_code="SAP1", max_qty=qty)
        for supplier in ("S1", "S2")
        for box, qty in (("B1", "10"), ("B2", "20"))
    ]
    _upload(client, "cap", _csv(CAP_COLUMNS, cap_rows))


def _limit_sap1(client: TestClient, box: str, count: int, *suppliers: str) -> None:
    rows = [[supplier, box, "SAP1", str(count)] for supplier in suppliers]
    _upload(client, "cap", _csv(CAP_COLUMNS, rows))


def _order_row(plan: str, center: str, qty: str) -> dict[str, str]:
    row = dict.fromkeys(schema.ORDER_COLUMNS, "")
    row.update(
        {
            "提交人": "测试",
            "方案编号": plan,
            "中心编号（如：01， 02）": center,
            "收货中心SAP编号": f"00{center}",
            "药物名称": "示例药品",
            "药物SAP编码": "SAP1",
            "运输温区": "2~8℃",
            "最小包装单位": "盒",
            "数量（不拆盒发货，单只产品请注意数量）": qty,
            "到货时间": "2026-12-15 10:00",
            "医院所在城市": "北京",
            "医院名称": "示例医院",
        }
    )
    return row


def _order_csv(rows: list[dict[str, str]]) -> bytes:
    header = list(schema.ORDER_COLUMNS)
    return _csv(header, [[row.get(column, "") for column in header] for row in rows])


def _order_id(plan: str, center: str) -> str:
    return f"{plan}|{center}|00{center}"


def _path_order_id(oid: str) -> str:
    return quote(oid, safe="")


def _create(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/simulations",
        json={
            "parameters": {
                "suppliers": ["S1", "S2"],
                "default_origin_city": "苏州",
                "alpha": "0.80",
            }
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _seed_all(client: TestClient) -> None:
    _seed_datasets(client)
    response = client.post(
        "/api/v1/orders/import",
        files={
            "file": (
                "orders.csv",
                _order_csv([_order_row("P001", "01", "10"), _order_row("P002", "02", "3")]),
                "text/csv",
            )
        },
    )
    assert response.status_code == 200, response.text


def test_initial_master_data_can_price_a_real_route_without_edits(
    client: TestClient,
) -> None:
    row = {**_order_row("P01", "01", "1"), "药物SAP编码": "CN03-302003", "医院所在城市": "上海市"}
    client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv([row]), "text/csv")}
    ).raise_for_status()
    payload = {"parameters": {"suppliers": ["中集冷云"], "default_origin_city": "苏州"}}
    result = client.post("/api/v1/simulations", json=payload).raise_for_status().json()
    (order,) = result["orders"]
    assert order["current_amount"] == "66.40"
    assert order["proposals"][0]["segments"][0]["box_id"] == "12L"


def test_load_sample_orders_and_template(client: TestClient) -> None:
    loaded = client.post("/api/v1/orders/sample")
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["imported"] == 64
    assert len(client.get("/api/v1/orders").json()["rows"]) == 64

    template = client.get("/api/v1/orders/template")
    assert template.status_code == 200
    assert template.content[:2] == b"PK"


def test_create_simulation_and_adjust_one_order(client: TestClient) -> None:
    _seed_all(client)
    _limit_sap1(client, "B1", 4, "S1", "S2")
    simulation = _create(client)

    assert simulation["simulation_id"]
    assert len(simulation["orders"]) == 2
    assert all(order["status"]["kind"] == "ok" for order in simulation["orders"])
    target = simulation["orders"][0]
    other_before = simulation["orders"][1]["current_amount"]
    segment = target["proposals"][0]["segments"][0]
    assert segment["box_id"] == "B2"
    assert "optimality" not in segment
    assert segment["termination"]

    preview = client.post(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(target['order_id'])}/preview",
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 3,
                }
            ],
            "expected_revision": 0,
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["revision"] == 1
    proposals = preview.json()["order"]["proposals"]
    assert target["selected_supplier_id"] in {entry["supplier_id"] for entry in proposals}
    for proposal in proposals:
        if proposal["supplier_id"] != target["selected_supplier_id"]:
            assert proposal in target["proposals"]
            continue
        adjusted = proposal["segments"][0]
        assert "optimality" not in adjusted
        assert adjusted["termination"] is None
        assert adjusted["minimum_cost_confirmed"] is None

    saved = client.patch(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(target['order_id'])}",
        json={
            "draft_id": preview.json()["order"]["draft_id"],
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 3,
                }
            ],
            "expected_revision": 0,
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1

    refreshed = client.get(f"/api/v1/simulations/{simulation['simulation_id']}").json()
    target_after = next(
        order for order in refreshed["orders"] if order["order_id"] == target["order_id"]
    )
    other_after = next(
        order for order in refreshed["orders"] if order["order_id"] != target["order_id"]
    )
    assert target_after["current_amount"] != target["current_amount"]
    assert other_after["current_amount"] == other_before
    assert refreshed["cost_summary"]["current"] == saved.json()["cost_summary"]["current"]

    stale = client.patch(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(target['order_id'])}",
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 1,
                }
            ],
            "expected_revision": 0,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "REVISION_CONFLICT"


def test_manual_price_and_remodification(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    target = simulation["orders"][0]
    segment = target["proposals"][0]["segments"][0]
    path = (
        f"/api/v1/simulations/{simulation['simulation_id']}"
        f"/orders/{_path_order_id(target['order_id'])}"
    )

    first = client.patch(
        path,
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B2",
                    "box_count": 1,
                    "unit_price": "150.00",
                }
            ],
            "expected_revision": 0,
        },
    )
    assert first.status_code == 200, first.text
    assert first.json()["order"]["status"]["text"] == "人工指定·已计入"
    assert first.json()["order"]["current_amount"] == "150.00"
    manual = next(p for p in first.json()["order"]["proposals"] if p["supplier_id"] == "S2")
    assert "optimality" not in manual["segments"][0]
    assert manual["segments"][0]["termination"] is None

    second = client.patch(
        path,
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 2,
                }
            ],
            "expected_revision": 1,
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["order"]["status"]["text"] == "完整"
    assert second.json()["order"]["current_amount"] == "180.00"
    assert second.json()["revision"] == 2

    validation = client.get(f"/api/v1/simulations/{simulation['simulation_id']}/validation").json()
    assert validation["valid"] is True


def test_no_batch_adjustment_route(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/simulations/{simulation_id}/batch" not in paths


def test_switch_supplier_affects_only_target_order(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    first, second = simulation["orders"]
    path = (
        f"/api/v1/simulations/{simulation['simulation_id']}"
        f"/orders/{_path_order_id(first['order_id'])}"
    )

    switched = client.patch(
        path,
        json={"supplier_id": "S1", "segments": [], "expected_revision": 0},
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["order"]["selected_supplier_id"] == "S1"
    assert switched.json()["order"]["selection_source"] == "manual"

    refreshed = client.get(f"/api/v1/simulations/{simulation['simulation_id']}").json()
    second_after = next(
        order for order in refreshed["orders"] if order["order_id"] == second["order_id"]
    )
    assert second_after["selected_supplier_id"] == second["selected_supplier_id"]


def test_commit_and_export_workbooks(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    sid = simulation["simulation_id"]

    before = client.get(f"/api/v1/simulations/{sid}/exports/simulation")
    assert before.status_code == 409
    assert before.json()["code"] == "SIMULATION_NOT_COMMITTED"

    committed = client.post(f"/api/v1/simulations/{sid}/commit")
    assert committed.status_code == 200, committed.text
    assert committed.json()["valid"] is True
    assert committed.json()["committed_at"]

    result_export = client.get(f"/api/v1/simulations/{sid}/exports/simulation")
    assert result_export.status_code == 200, result_export.text
    assert result_export.content[:2] == b"PK"
    result_book = load_workbook(io.BytesIO(result_export.content))
    assert result_book.sheetnames == [
        "异常内容",
        "执行方案",
        "竞价池比价",
        "全库基准分析",
        "成本汇总",
    ]
    summary_rows = list(result_book["成本汇总"].iter_rows(values_only=True))
    assert summary_rows[2][1] == float(simulation["cost_summary"]["current"])

    appointment_export = client.get(f"/api/v1/simulations/{sid}/exports/appointment")
    assert appointment_export.status_code == 200, appointment_export.text
    appointment_book = load_workbook(io.BytesIO(appointment_export.content))
    assert appointment_book.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"]
    detail_rows = list(appointment_book["原订单推荐信息"].iter_rows(values_only=True))
    assert len(detail_rows) > 1


def test_commit_locks_entire_result(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    sid = simulation["simulation_id"]
    target = simulation["orders"][0]
    segment = target["proposals"][0]["segments"][0]
    assert client.post(f"/api/v1/simulations/{sid}/commit").status_code == 200

    saved = client.patch(
        f"/api/v1/simulations/{sid}/orders/{_path_order_id(target['order_id'])}",
        json={
            "segments": [{"unit_id": segment["unit_id"], "box_id": "B2", "box_count": 1}],
            "expected_revision": 0,
        },
    )
    assert saved.status_code == 409 and saved.json()["code"] == "LOCKED"
    refreshed = client.get(f"/api/v1/simulations/{sid}").json()
    assert refreshed["committed"]
    assert client.get(f"/api/v1/simulations/{sid}/exports/simulation").is_success


def test_formula_injection_guard() -> None:
    assert safe_cell('=HYPERLINK("http://x")') == '\'=HYPERLINK("http://x")'
    assert safe_cell("@cmd") == "'@cmd"
    assert safe_cell("-12.30") == "-12.30"

    order = {
        "selected_supplier_id": "S1",
        "applicant": "张三",
        "plan_no": "P001",
        "center_id": "01",
        "status": {"text": "完整"},
        "rows": [
            {"unit_id": zone, "sap_code": sap, "drug_name": "=1+1", "zone_label": zone, "qty": qty}
            for zone, sap, qty in [
                ("2-8℃", "001", "10"),
                ("15-25℃", "003", "3"),
                ("2-8℃", "002", "20"),
            ]
        ],
        "proposals": [
            {
                "supplier_id": "S1",
                "supplier_name": "中集冷云",
                "total_amount": "864.90",
                "segments": [
                    {
                        "unit_id": zone,
                        "box_id": box,
                        "box_count": 1,
                        "unit_price": price,
                        "amount": price,
                        "box_parts": [],
                    }
                    for zone, box, price in [("2-8℃", "BX130", "585.90"), ("15-25℃", "BX28", "279")]
                ],
            }
        ],
    }
    order["origin"] = "苏州"
    order["originals"] = [
        dict(
            plan_id="P001",
            center_id="01",
            hospital_city="北京",
            hospital_name="医院",
            hospital_address="地址",
            receiver="测试",
            receiver_phone="0123",
            backup_receiver="",
            backup_contact="",
            arrival_time="",
            special_requirement="",
            drug_name=row["drug_name"],
            drug_sap=row["sap_code"],
            qty=row["qty"],
        )
        for row in order["rows"]
    ]
    for seg in order["proposals"][0]["segments"]:
        seg["zone_id"] = seg["zone_label"] = seg["unit_id"]
    data = build_appointment_workbook([order])
    book = load_workbook(io.BytesIO(data))
    sheet, booking, counts = book.worksheets
    assert sheet["F2"].value == "'=1+1"
    assert sheet["C2"].value == "01"
    assert sheet["G4"].value == "002"
    assert sheet["J4"].value == 20
    assert sheet["AM2"].value == 864.9
    assert sheet.max_column == 40
    assert booking["B1"].value == "供应商" and booking["B2"].value == "中集冷云"
    assert booking["C2"].value is None and booking["U2"].value == "需要"
    assert booking["M2"].value == "0123"
    assert counts.max_row == 3

    segment = order["proposals"][0]["segments"][1]
    segment["box_parts"] = [
        {"box_id": "BX12", "count": 2, "unit_price": "100.00"},
        {"box_id": "BX28", "count": 1, "unit_price": "79.00"},
    ]
    mixed = load_workbook(io.BytesIO(build_appointment_workbook([order])))
    assert [r[18:20] for r in list(mixed.worksheets[1].values)[1:]] == [
        ("BX130", 1),
        ("BX12", 2),
        ("BX28", 1),
    ]
    assert sum(r[2] for r in list(mixed.worksheets[2].values)[1:]) == 4
    assert mixed.worksheets[0].max_row == 4


def test_dataset_change_expires_simulation(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    _upload(client, "cap", b"supplier_id,box_id,sap_code,max_qty\nS1,B1,SAP1,5\n")

    refreshed = client.get(f"/api/v1/simulations/{simulation['simulation_id']}").json()
    assert refreshed["expired"] is True

    validation = client.get(f"/api/v1/simulations/{simulation['simulation_id']}/validation").json()
    assert validation["expired"] is True
    assert any(blocker["code"] == "SIMULATION_EXPIRED" for blocker in validation["blockers"])

    order = simulation["orders"][0]
    segment = order["proposals"][0]["segments"][0]
    response = client.patch(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(order['order_id'])}",
        json={
            "segments": [{"unit_id": segment["unit_id"], "box_id": "B1", "box_count": 1}],
            "expected_revision": 0,
        },
    )
    assert response.status_code == 409
    assert response.json()["code"] == "SIMULATION_EXPIRED"


def test_restart_clears_orders_and_simulations(tmp_path: Path) -> None:
    base = tmp_path / "state"
    with _client(base) as first:
        _seed_all(first)
        simulation = _create(first)
        assert first.get("/api/v1/orders").json()["rows"]

    with _client(base) as second:
        assert second.get("/api/v1/orders").json()["rows"] == []
        assert second.get(f"/api/v1/simulations/{simulation['simulation_id']}").status_code == 404


def _client(base: Path) -> TestClient:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(base),
    )
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    client.headers["X-ALDS-Token"] = client.get("/api/v1/session").json()["token"]
    return client


def test_single_sku_limit_survives_manual_adjustment(client: TestClient) -> None:
    _seed_all(client)
    _upload(client, "cap", b"supplier_id,box_id,sap_code,max_qty\nS1,B2,SAP1,5\n")
    for mode in ("scalar", "preview_3d", "shadow_3d", "enforce_3d"):
        response = client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "mode": mode}}
        )
        assert response.status_code == 200, response.text
        sim = response.json()
        order = sim["orders"][0]
        segment = order["proposals"][0]["segments"][0]
        path = (
            f"/api/v1/simulations/{sim['simulation_id']}/orders/{_path_order_id(order['order_id'])}"
        )
        adjustment = {"unit_id": segment["unit_id"], "box_id": "B2", "box_count": 1}
        body = {"expected_revision": 0, "segments": [adjustment]}
        assert client.post(path + "/preview", json=body).json()["code"] == "CAPACITY_EXCEEDED"
        adjustment["unit_price"] = "1.00"
        rejected = client.patch(path, json=body)
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "CAPACITY_EXCEEDED"
        adjustment["box_count"] = 2
        saved = client.patch(path, json=body)
        assert saved.status_code == 200, saved.text
        assert saved.json()["revision"] == 1


def test_manual_bill_cannot_charge_for_an_unused_carton_in_any_mode(client: TestClient) -> None:
    _seed_all(client)
    for mode in ("scalar", "preview_3d", "shadow_3d", "enforce_3d"):
        sim = (
            client.post(
                "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "mode": mode}}
            )
            .raise_for_status()
            .json()
        )
        order = sim["orders"][1]
        base = "/api/v1/simulations/" + sim["simulation_id"]
        path = base + "/orders/" + _path_order_id(order["order_id"])
        # Three 1 L cartons fit in one B1. The engine uses only one of the two requested.
        segment = {"unit_id": order["order_id"], "box_id": "B1", "box_count": 2}
        body = {"expected_revision": 0, "segments": [segment]}
        assert client.post(path + "/preview", json=body).status_code == 422
        segment["unit_price"] = "1.00"
        assert client.patch(path, json=body).status_code == 422
        assert client.get(base).json()["orders"][1] == order


def test_oversized_manual_item_is_rejected_in_every_mode(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(client, pv=[["SAP1", "示例药品", "2-8℃", "250", "50", "50"]])
    for mode in ("scalar", "preview_3d", "shadow_3d", "enforce_3d"):
        sim = (
            client.post(
                "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "mode": mode}}
            )
            .raise_for_status()
            .json()
        )
        order = sim["orders"][1]
        assert order["proposals"][0]["segments"][0]["box_id"] == "B2"
        base = "/api/v1/simulations/" + sim["simulation_id"]
        path = base + "/orders/" + _path_order_id(order["order_id"])
        # B1 passes volume screening, but no permitted rotation fits its 200 mm sides.
        invalid = {"unit_id": order["order_id"], "box_id": "B1", "box_count": 1}
        response = client.patch(path, json={"expected_revision": 0, "segments": [invalid]})
        assert response.status_code == 422, response.text
        assert client.get(base).json()["orders"][1] == order


def test_select_priced_box_for_current_route(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(
        client,
        quotes=[
            ["S1", "苏州", "上海", "2-8℃", "B1", "20", "24"],
            ["S1", "苏州", "北京", "2-8℃", "B2", "90", "24"],
        ],
    )
    assert client.post("/api/v1/datasets/validate").json() == []
    for mode in ("scalar", "preview_3d", "shadow_3d", "enforce_3d"):
        response = client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "mode": mode}}
        )
        assert response.status_code == 200, response.text
        order = response.json()["orders"][1]
        assert order["current_amount"] == "90.00"
        assert order["proposals"][0]["segments"][0]["box_id"] == "B2"


def test_usable_volume_retains_sub_centiliter_precision(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(
        client,
        geo=[["S1", "B1", "100", "100", "100.4", "2-8℃"]],
        quotes=[["S1", "苏州", "北京", "2-8℃", "B1", "100", "24"]],
        pv=[["SAP1", "示例药品", "2-8℃", "100", "100", "80.3"]],
    )
    client.post(
        "/api/v1/orders/import",
        files={"file": ("orders.csv", _order_csv([_order_row("P1", "01", "1")]), "text/csv")},
    )
    response = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
    assert response.status_code == 200, response.text
    assert response.json()["orders"][0]["current_amount"] == "100.00"


def test_drafts_preserve_supplier_price_and_aggregate_across_reload(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    base = f"/api/v1/simulations/{simulation['simulation_id']}"
    first, second = simulation["orders"]
    assert first["selected_supplier_id"] == "S2"
    unit = second["proposals"][0]["segments"][0]["unit_id"]
    items = [
        {"order_id": first["order_id"], "expected_revision": 0, "supplier_id": "S1"},
        {
            "order_id": second["order_id"],
            "expected_revision": 0,
            "segments": [{"unit_id": unit, "box_id": "B1", "box_count": 1, "unit_price": "123.45"}],
        },
    ]
    endpoint = base + "/orders/" + _path_order_id(str(items[0].pop("order_id")))
    applied = client.post(endpoint + "/preview", json=items[0]).raise_for_status().json()
    other = base + "/orders/" + _path_order_id(str(items[1].pop("order_id")))
    assert client.post(other + "/preview", json=items[1]).json()["code"] == "UNSAVED_ORDER"
    validation = client.get(base + "/validation").json()
    assert "UNSAVED_ORDER" in {b["code"] for b in validation["blockers"]}
    refreshed = client.get(base).json()
    assert refreshed["cost_summary"] == applied["cost_summary"]
    assert refreshed["cost_summary"]["current"] == "290.00"
    assert refreshed["orders"][0]["selected_supplier_id"] == "S1"
    assert refreshed["orders"][1] == second
    assert client.post(base + "/commit").status_code == 409
    saves = [
        {"order_id": o["order_id"], "draft_id": o["draft_id"], "expected_revision": o["revision"]}
        for o in refreshed["orders"]
        if o["draft_id"]
    ]
    assert len(saves) == 1
    path = base + "/orders/" + _path_order_id(first["order_id"])
    for token in [None, "stale"]:
        stale = {"expected_revision": 0, "draft_id": token, "supplier_id": "S2"}
        for response in (
            client.patch(path, json=stale),
            client.post(path + "/preview", json=stale),
        ):
            assert response.status_code == 409
            assert response.json()["code"] == "DRAFT_CONFLICT"
    for save in saves:
        endpoint = base + "/orders/" + _path_order_id(save.pop("order_id"))
        client.patch(endpoint, json=save).raise_for_status()
    assert client.get(base).json()["cost_summary"] == refreshed["cost_summary"]
    draft = client.post(other + "/preview", json=items[1]).raise_for_status().json()["order"]
    client.patch(
        other, json={"expected_revision": 0, "draft_id": draft["draft_id"]}
    ).raise_for_status()
    final = client.get(base).json()
    assert final["cost_summary"]["current"] == "323.45"
    assert final["orders"][0]["selected_supplier_id"] == "S1"
    assert final["orders"][1]["current_amount"] == "123.45"
    assert all(not o["draft_id"] and o["revision"] == 1 for o in final["orders"])
    assert client.post(base + "/commit").status_code == 200


def test_editable_content_errors_block_simulation(client: TestClient) -> None:
    _seed_all(client)
    for column in ("药物名称", "医院名称", "最小包装单位"):
        row = _order_row("BAD", "01", "1")
        row[column] = ""
        response = client.post(
            "/api/v1/orders/import",
            files={"file": ("bad.csv", _order_csv([_order_row("ok", "02", "1"), row]), "text/csv")},
        )
        assert response.status_code == 200
        assert len(client.get("/api/v1/orders").json()["rows"]) == 2
        blocked = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
        assert blocked.status_code == 422 and blocked.json()["code"] == "ORDER_INVALID"


def test_custom_scope_keeps_all_quotes_and_checks_competitor_capacity(client: TestClient) -> None:
    _seed_all(client)
    for limit, benchmark, matched in [(10, "285.00", 2), (4, "290.00", 2)]:
        _upload(
            client,
            "cap",
            _csv(
                CAP_COLUMNS,
                [
                    _row(
                        CAP_COLUMNS,
                        supplier_id="S2",
                        box_id="B1",
                        sap_code="SAP1",
                        max_qty=str(limit),
                    )
                ],
            ),
        )
        simulation = client.post(
            "/api/v1/simulations", json={"parameters": {"mode": "scalar", "suppliers": ["S1"]}}
        ).json()
        target = simulation["orders"][0]
        path = (
            f"/api/v1/simulations/{simulation['simulation_id']}"
            f"/orders/{_path_order_id(target['order_id'])}"
        )
        saved = client.patch(
            path,
            json={
                "expected_revision": 0,
                "segments": [{"unit_id": target["order_id"], "box_id": "B1", "box_count": 2}],
            },
        )
        assert saved.status_code == 200, saved.text
        summary = saved.json()["cost_summary"]
        assert summary["benchmark_mean"] == benchmark
        assert summary["benchmark_count"] == matched
        assert summary["pool_difference"] is None and summary["current"] == "300.00"
        assert len(saved.json()["order"]["proposals"]) == 1


def test_manual_price_requires_quoted_box_and_route_duration(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(client, quotes=[["S1", "苏州", "北京", "2-8℃", "B2", "200", "24"]])
    params = {"mode": "scalar", "suppliers": ["S1"]}
    missing = client.post(
        "/api/v1/simulations", json={"parameters": dict(params, default_origin_city="南京")}
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "ORDER_LINES_EXCLUDED"
    assert "南京 至 北京" in missing.json()["message"]

    sim = client.post("/api/v1/simulations", json={"parameters": params}).raise_for_status().json()
    base = f"/api/v1/simulations/{sim['simulation_id']}"
    oid = _order_id("P002", "02")
    path = base + "/orders/" + _path_order_id(oid)
    segment = {"unit_id": oid, "box_id": "B1", "box_count": 1}
    body = {"expected_revision": 0, "supplier_id": "S1", "segments": [segment]}
    for price in (None, "123.45"):
        segment["unit_price"] = price
        rejected = client.patch(path, json=body)
        assert rejected.status_code == 422
        assert rejected.json()["code"] == "BOX_NO_QUOTE"

    segment["box_id"] = "B2"
    result = client.patch(path, json=body)
    assert result.status_code == 200, result.text
    assert result.json()["order"]["current_amount"] == "123.45"
    assert result.json()["cost_summary"]["manual_released"] == 1
    assert client.post(base + "/commit").is_success
    book = load_workbook(io.BytesIO(client.get(base + "/exports/simulation").content))
    assert book["竞价池比价"]["C3"].value == "人工指定·已计入"
    assert book["异常内容"].max_row == 1


def test_no_silent_row_loss_or_destination_merge(client: TestClient) -> None:
    _seed_datasets(client)
    first = _order_row("P001", "01", "3")
    for changes, expected in [
        ({"医院所在城市": "苏州"}, "DESTINATION_CONFLICT"),
        ({"运输温区": "2~8℃|干冰"}, "ORDER_LINES_EXCLUDED"),
        ({"药物SAP编码": "X"}, "ORDER_LINES_EXCLUDED"),
    ]:
        data = _order_csv([first, {**first, **changes}])
        assert (
            client.post(
                "/api/v1/orders/import", files={"file": ("orders.csv", data, "text/csv")}
            ).status_code
            == 200
        )
        response = client.post(
            "/api/v1/simulations", json={"parameters": {"mode": "scalar", "suppliers": ["S1"]}}
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == expected


def test_discard_restores_target_quote_and_blocks_second_draft(client: TestClient) -> None:
    _seed_all(client)
    _limit_sap1(client, "B1", 4, "S1", "S2")
    sim = _create(client)
    base = f"/api/v1/simulations/{sim['simulation_id']}"
    first, second = sim["orders"]
    path = base + "/orders/" + _path_order_id(first["order_id"])
    other = base + "/orders/" + _path_order_id(second["order_id"])
    original = client.patch(path, json={"expected_revision": 0, "supplier_id": "S1"}).json()
    preview = (
        client.post(
            path + "/preview",
            json={
                "expected_revision": 1,
                "segments": [{"unit_id": first["order_id"], "box_id": "B1", "box_count": 3}],
            },
        )
        .raise_for_status()
        .json()
    )
    next_draft = (
        client.post(
            path + "/preview",
            json={
                "expected_revision": 1,
                "draft_id": preview["order"]["draft_id"],
                "supplier_id": "S2",
            },
        )
        .raise_for_status()
        .json()
    )
    pending = client.post(
        other + "/preview", json={"expected_revision": 0, "supplier_id": "S1"}
    ).json()
    body = {"expected_revision": 1, "draft_id": preview["order"]["draft_id"]}
    assert client.post(path + "/discard", json=body).status_code == 409
    body["draft_id"] = next_draft["order"]["draft_id"]
    restored = client.post(path + "/discard", json=body)
    assert restored.status_code == 200, restored.text
    assert restored.json()["order"] == original["order"]
    assert (
        restored.json()["cost_summary"]["benchmark_mean"] == sim["cost_summary"]["benchmark_mean"]
    )
    assert restored.json()["cost_summary"]["current"] == "290.00"
    assert pending["code"] == "UNSAVED_ORDER"
    assert client.get(base).json()["orders"][1] == second
    assert client.post(path + "/discard", json=body).status_code == 409
    assert client.post(base + "/commit").status_code == 200


def test_mixed_sap_limit_aggregates_repeated_lines(client: TestClient) -> None:
    _seed_datasets(client)
    _replace_master(
        client, pv=[[code, "示例药品", "2-8℃", "100", "100", "100"] for code in ("SAP1", "SAP2")]
    )
    _upload(
        client,
        "cap",
        _csv(
            CAP_COLUMNS,
            [
                _row(CAP_COLUMNS, supplier_id="S1", box_id=box, sap_code="SAP1", max_qty="2")
                for box in ("B1", "B2")
            ],
        ),
    )
    row = _order_row("P001", "01", "2")
    data = _order_csv([row, row, {**row, "药物SAP编码": "SAP2"}])
    assert (
        client.post(
            "/api/v1/orders/import", files={"file": ("orders.csv", data, "text/csv")}
        ).status_code
        == 200
    )
    sim = client.post(
        "/api/v1/simulations", json={"parameters": {"mode": "scalar", "suppliers": ["S1"]}}
    ).json()
    order = sim["orders"][0]
    assert order["proposals"][0]["segments"][0]["box_count"] == 2
    path = f"/api/v1/simulations/{sim['simulation_id']}/orders/" + _path_order_id(order["order_id"])
    result = client.patch(
        path,
        json={
            "expected_revision": 0,
            "segments": [
                {
                    "unit_id": order["order_id"],
                    "box_id": "B2",
                    "box_count": 1,
                    "unit_price": "100.00",
                }
            ],
        },
    )
    assert result.status_code == 422
    assert result.json()["code"] == "CAPACITY_EXCEEDED"


def test_partial_manual_price_keeps_other_zone_on_live_tariff(client: TestClient) -> None:
    _seed_datasets(client)
    zones = ("2-8℃", "15-25℃")
    _replace_master(
        client,
        quotes=[
            ["S1", "苏州", "北京", zone, box, price, "24"]
            for zone in zones
            for box, price in (("B1", "100.00"), ("B2", "200.00"))
        ],
        geo=[["S1", box, "200", "200", "200", zone] for zone in zones for box in ("B1", "B2")],
    )
    data = _order_csv([{**_order_row("P001", "01", "1"), "运输温区": t} for t in zones])
    assert client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", data, "text/csv")}
    ).is_success
    sim = client.post(
        "/api/v1/simulations", json={"parameters": {"mode": "scalar", "suppliers": ["S1"]}}
    ).json()
    order = sim["orders"][0]
    path = f"/api/v1/simulations/{sim['simulation_id']}/orders/" + _path_order_id(order["order_id"])
    first, second = order["proposals"][0]["segments"]
    result = client.patch(
        path,
        json={
            "expected_revision": 0,
            "segments": [
                {"unit_id": first["unit_id"], "box_id": "B1", "box_count": 1, "unit_price": "88.00"}
            ],
        },
    )
    assert result.status_code == 200, result.text
    updated = result.json()["order"]
    assert updated["current_amount"] == "188.00"
    assert [s["manual_price"] for s in updated["proposals"][0]["segments"]] == [True, False]
    result = client.patch(
        path,
        json={
            "expected_revision": 1,
            "segments": [{"unit_id": second["unit_id"], "box_id": "B2", "box_count": 1}],
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["order"]["current_amount"] == "288.00"


def test_cost_is_the_only_strategy_in_every_mode(
    client: TestClient,
) -> None:
    _seed_all(client)
    _replace_master(
        client,
        quotes=[
            ["S1", "苏州", "北京", "2-8℃", box, price, "24"]
            for box, price in (("B1", "90.00"), ("B2", "200.00"), ("B3", "380.00"))
        ],
        geo=[
            ["S1", "B1", "200", "200", "200", "2-8℃"],
            ["S1", "B2", "300", "300", "300", "2-8℃"],
            ["S1", "B3", "200", "200", "400", "2-8℃"],
        ],
    )
    for mode, extras in [
        ("scalar", {}),
        ("preview_3d", {"strategy": "cost"}),
        ("shadow_3d", {"strategy": "cost"}),
        ("enforce_3d", {}),
    ]:
        params = {"suppliers": ["S1"], "mode": mode, **extras}
        response = client.post("/api/v1/simulations", json={"parameters": params})
        assert response.is_success, response.text
        sim = response.json()
        base = "/api/v1/simulations/" + sim["simulation_id"]
        saved = client.get(base).json()["parameters"]
        assert saved["strategy"] == "cost"
        assert "compare_multi_box_cost" not in saved
        order = sim["orders"][0]
        proposal = order["proposals"][0]
        segment = proposal["segments"][0]
        assert (segment["box_id"], segment["box_count"], order["current_amount"]) == (
            "B1",
            2,
            "180.00",
        )
        if mode == "enforce_3d":
            assert proposal["packing_status"] == "FEASIBLE"
        assert client.post(base + "/commit").is_success
    assert (
        client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "strategy": "other"}}
        ).status_code
        == 422
    )


def test_cost_prefers_cheaper_split_across_suppliers(
    client: TestClient,
) -> None:
    _seed_all(client)
    _replace_master(
        client,
        quotes=[
            ["S1", "苏州", "北京", "2-8℃", "B2", "200", "24"],
            ["S2", "苏州", "北京", "2-8℃", "B1", "90", "24"],
        ],
    )
    for extras in ({}, {"strategy": "cost"}):
        params = dict(suppliers=["S1", "S2"], **extras)
        result = (
            client.post("/api/v1/simulations", json={"parameters": params})
            .raise_for_status()
            .json()
        )
        order = result["orders"][0]
        assert order["selected_supplier_id"] == "S2"
        assert order["current_amount"] == "180.00"
        assert {p["supplier_id"]: p["segments"][0]["box_count"] for p in order["proposals"]} == {
            "S1": 1,
            "S2": 2,
        }
        assert result["orders"][1]["selected_supplier_id"] == "S2"


def test_cost_cannot_prefer_higher_freight_for_better_utilization(
    client: TestClient,
) -> None:
    _seed_all(client)
    _replace_master(
        client,
        geo=[[sid, "B2", x, x, "400", "2-8℃"] for sid, x in (("S1", "200"), ("S2", "400"))],
        quotes=[
            [sid, "苏州", "北京", "2-8℃", "B2", price, "24"]
            for sid, price in (("S1", "200"), ("S2", "190"))
        ],
    )
    result = client.post(
        "/api/v1/simulations",
        json={"parameters": {"suppliers": ["S1", "S2"], "strategy": "cost"}},
    ).json()
    assert result["parameters"]["mode"] == "enforce_3d"
    assert result["orders"][0]["selected_supplier_id"] == "S2"
    assert result["cost_summary"]["benchmark_mean"] == "390.00"
    assert result["cost_summary"]["current"] == "380.00"


def test_default_rejects_cheapest_box_when_orientation_fails(client: TestClient) -> None:
    _seed_all(client)
    _replace_master(client, pv=[["SAP1", "示例药品", "2-8℃", "250", "50", "50"]])
    for extras in ({}, {"strategy": "cost"}):
        result = client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], **extras}}
        ).json()
        assert result["parameters"]["strategy"] == "cost"
        assert result["orders"][1]["proposals"][0]["segments"][0]["box_id"] == "B2"


def test_partial_batch_keeps_whole_tickets_out_of_costs_and_appointments(
    client: TestClient,
) -> None:
    _seed_datasets(client)
    valid = _order_row("VALID", "01", "1")
    partial = _order_row("PARTIAL", "02", "1")
    rows = [
        valid,
        partial,
        {**partial, "药物SAP编码": "UNKNOWN"},
        {**_order_row("CITY", "03", "1"), "医院所在城市": "临汾市"},
        {**_order_row("ZONE", "04", "1"), "运输温区": "干冰"},
        {**_order_row("RATE", "05", "1"), "医院所在城市": "苏州"},
    ]
    assert client.post(
        "/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows), "text/csv")}
    ).is_success
    result = client.post(
        "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], "mode": "scalar"}}
    ).json()
    assert len(result["orders"]) == 1
    assert result["orders"][0]["order_id"].startswith("VALID|")
    assert result["cost_summary"]["current"] == "100.00"
    pending = result["pending_orders"]
    assert len(pending) == 4
    assert "第 3 行 缺少产品尺寸 UNKNOWN" in pending["PARTIAL|02|0002"][0]
    assert "临汾市" in pending["CITY|03|0003"][0]
    assert "箱型规格" in pending["ZONE|04|0004"][0]
    assert "供应商报价" in pending["RATE|05|0005"][0]
    assert len(client.get("/api/v1/orders").json()["rows"]) == len(rows)
    base = "/api/v1/simulations/" + result["simulation_id"]
    assert client.get(base).json()["pending_orders"] == pending
    assert client.post(base + "/commit").is_success
    book = load_workbook(io.BytesIO(client.get(base + "/exports/appointment").content))
    assert all("PARTIAL" not in str(cell.value) for sheet in book for row in sheet for cell in row)
    results = load_workbook(io.BytesIO(client.get(base + "/exports/simulation").content))
    assert any(row[0] == "PARTIAL|02|0002" for row in results["异常内容"].values)


def test_review_uses_draft_and_keeps_saved_orders(client: TestClient) -> None:
    _seed_all(client)
    saved = client.get("/api/v1/orders").json()
    lines = saved["rows"]
    payload = {"rows": [dict(r) for r in lines], "origin": "苏州", "suppliers": ["S1"]}
    path = "/api/v1/datasets/review"
    assert client.post(path, json=payload).json() == []
    payload["rows"][1].update(drug_sap="UNKNOWN", hospital_city="未知城市", zone_raw="未知温区")
    issues = client.post(path, json=payload).json()
    assert {(e["row"], e["field"], e["master"]) for e in issues} == {
        (2, "drug_sap", "pv"),
        (2, "hospital_city", "quotes"),
        (2, "zone_raw", "zones"),
    }
    assert client.get("/api/v1/orders").json() == saved


def test_saved_legacy_strategy_cannot_reenable_single_carton_priority(client: TestClient) -> None:
    _seed_all(client)
    repo = client.app.state.workspaces.original.datasets.repository
    old = {"strategy": "boxes", "compare_multi_box_cost": False, "alpha": "0.75"}
    repo.save_center(repo.center_state()[0], {}, [], False, old)
    settings = client.get("/api/v1/master").raise_for_status().json()["settings"]
    sim = _create(client)
    for payload in (settings, sim["parameters"]):
        assert payload["strategy"] == "cost"
        assert payload["alpha"] == "0.75"
        assert "compare_multi_box_cost" not in payload
    assert sim["orders"][0]["current_amount"] == "180.00"


def test_master_calculation_settings_survive_restart_and_isolate_sample(tmp_path: Path) -> None:
    url = "/api/v1/master"
    with _client(tmp_path) as client:
        _seed_all(client)
        initial = client.get(url).json()
        assert initial["settings"]["alpha"] == "0.9"
        assert initial["settings"]["strategy"] == "cost"
        assert "compare_multi_box_cost" not in initial["settings"]
        settings = {
            "alpha": "0.65",
            "strategy": "cost",
            "mode": "enforce_3d",
            "rules": {
                "products": {"SAP1": {"rotations": ["XYZ"], "max_layers": 2}},
                "boxes": [
                    {"supplier": "S1", "box": "B1", "temperature": "2-8℃", "reserved_height_mm": 5}
                ],
            },
        }
        payload = {"revision": initial["revision"], "settings": settings}
        saved = client.put(url, json=payload)
        assert saved.status_code == 200, saved.text
        assert saved.json()["settings"]["strategy"] == "cost"
        assert "compare_multi_box_cost" not in saved.json()["settings"]
        assert saved.json()["data"] == initial["data"]
        assert client.put(url, json=payload).status_code == 409
        payload["revision"] = saved.json()["revision"]
        settings["rules"] = {"products": {"missing": {}}}
        assert client.put(url, json=payload).status_code == 422
        assert client.post("/api/v1/orders/sample").status_code == 200
        assert client.get(url).json()["settings"]["strategy"] == "cost"
        assert client.delete("/api/v1/orders/sample").status_code == 200
        assert client.get(url).json()["settings"] == saved.json()["settings"]
        assert _create(client)["parameters"]["strategy"] == "cost"
    with _client(tmp_path) as client:
        assert client.get(url).json()["settings"] == saved.json()["settings"]
        _seed_all(client)
        parameters = _create(client)["parameters"]
        assert parameters["alpha"] == "0.65"
        assert "compare_multi_box_cost" not in parameters
        assert parameters["rules"]["products"]["SAP1"]["rotations"] == ["XYZ"]
        assert parameters["rules"]["boxes"][0]["reserved_height_mm"] == 5


def test_reserved_ticket_fields_do_not_merge_before_validation(client: TestClient) -> None:
    _seed_datasets(client)
    rows = [
        dict(_order_row("A|B", "C", "1"), 收货中心SAP编号="01", 药物SAP编码="UNKNOWN"),
        dict(_order_row("A", "B|C", "1"), 收货中心SAP编号="01"),
    ]
    result = (
        client.post("/api/v1/orders/import", files={"file": ("orders.csv", _order_csv(rows))})
        .raise_for_status()
        .json()
    )
    assert result["imported"] == 2
    overview = client.get("/api/v1/datasets").raise_for_status().json()["order_summary"]
    assert overview["ticket_count"] == 2
    calculation = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
    assert calculation.status_code == 422
    assert calculation.json()["code"] == "ORDER_ID_INVALID"
    corrected = [dict(row, plan_id="A", center_id="C", drug_sap="SAP1") for row in result["orders"]]
    client.put(
        "/api/v1/orders", json={"rows": corrected, "revision": overview["revision"]}
    ).raise_for_status()
    assert [order["order_id"] for order in _create(client)["orders"]] == ["A|C|01"]
