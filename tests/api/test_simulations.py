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

QUOTE_COLUMNS = list(FIELDS["quotes"])
GEO_COLUMNS = list(FIELDS["geo"])
PV_COLUMNS = list(FIELDS["pv"])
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


def _seed_datasets(client: TestClient) -> None:
    quote_rows = []
    for supplier, price_small, price_large in (
        ("S1", "100.00", "200.00"),
        ("S2", "90.00", "190.00"),
    ):
        for low, high, price in (
            ("0", "10", price_small),
            ("11", "100", price_large),
        ):
            quote_rows.append(
                _row(
                    QUOTE_COLUMNS,
                    supplier_id=supplier,
                    temperature="2-8℃",
                    volume_range=f"{low}-{high}",
                    origin_city="苏州",
                    dest_city="北京",
                    unit_price=price,
                )
            )
    _upload(client, "quotes", _csv(QUOTE_COLUMNS, quote_rows))

    geo_rows = [
        _row(
            GEO_COLUMNS,
            supplier_id=supplier,
            box_id=box,
            billing_volume_l=nominal,
            temperature="2-8℃",
            inner_l_mm=inner,
            inner_w_mm=inner,
            inner_h_mm=inner,
        )
        for supplier in ("S1", "S2")
        for box, nominal, inner in (("B1", "10", "200"), ("B2", "30", "300"))
    ]
    _upload(client, "geo", _csv(GEO_COLUMNS, geo_rows))

    _upload(
        client,
        "pv",
        _csv(
            PV_COLUMNS,
            [
                _row(
                    PV_COLUMNS,
                    sap_code="SAP1",
                    length_mm="100",
                    width_mm="100",
                    height_mm="100",
                )
            ],
        ),
    )

    cap_rows = [
        _row(CAP_COLUMNS, supplier_id=supplier, box_id=box, sap_code="SAP1", max_qty=qty)
        for supplier in ("S1", "S2")
        for box, qty in (("B1", "10"), ("B2", "20"))
    ]
    _upload(client, "cap", _csv(CAP_COLUMNS, cap_rows))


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
    simulation = _create(client)

    assert simulation["simulation_id"]
    assert len(simulation["orders"]) == 2
    assert all(order["status"]["kind"] == "ok" for order in simulation["orders"])
    target = simulation["orders"][0]
    other_before = simulation["orders"][1]["current_amount"]
    segment = target["proposals"][0]["segments"][0]

    preview = client.post(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(target['order_id'])}/preview",
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 2,
                }
            ],
            "expected_revision": 0,
        },
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["revision"] == 1

    saved = client.patch(
        f"/api/v1/simulations/{simulation['simulation_id']}/orders/{_path_order_id(target['order_id'])}",
        json={
            "draft_id": preview.json()["order"]["draft_id"],
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": "B1",
                    "box_count": 2,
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
                    "box_id": segment["box_id"],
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

    second = client.patch(
        path,
        json={
            "segments": [
                {
                    "unit_id": segment["unit_id"],
                    "box_id": segment["box_id"],
                    "box_count": 2,
                }
            ],
            "expected_revision": 1,
        },
    )
    assert second.status_code == 200, second.text
    assert second.json()["order"]["status"]["text"] == "人工指定·已计入"
    assert second.json()["order"]["current_amount"] == "300.00"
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
    assert result_book.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"]
    summary_rows = list(result_book["成本汇总"].iter_rows(values_only=True))
    assert summary_rows[2][1] == simulation["cost_summary"]["current"]

    appointment_export = client.get(f"/api/v1/simulations/{sid}/exports/appointment")
    assert appointment_export.status_code == 200, appointment_export.text
    appointment_book = load_workbook(io.BytesIO(appointment_export.content))
    assert appointment_book.sheetnames == ["Sheet1"]
    detail_rows = list(appointment_book["Sheet1"].iter_rows(values_only=True))
    assert len(detail_rows) > 1


def test_saving_after_commit_requires_recommit(client: TestClient) -> None:
    _seed_all(client)
    simulation = _create(client)
    sid = simulation["simulation_id"]
    target = simulation["orders"][0]
    segment = target["proposals"][0]["segments"][0]
    assert client.post(f"/api/v1/simulations/{sid}/commit").status_code == 200

    saved = client.patch(
        f"/api/v1/simulations/{sid}/orders/{_path_order_id(target['order_id'])}",
        json={
            "segments": [{"unit_id": segment["unit_id"], "box_id": "B1", "box_count": 2}],
            "expected_revision": 0,
        },
    )
    assert saved.status_code == 200, saved.text
    refreshed = client.get(f"/api/v1/simulations/{sid}").json()
    assert refreshed["committed"] is False
    assert client.get(f"/api/v1/simulations/{sid}/exports/simulation").status_code == 409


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
    data = build_appointment_workbook([order, dict(order, plan_no="P002")])
    book = load_workbook(io.BytesIO(data))
    sheet = book["Sheet1"]
    assert sheet["G2"].value == "'=1+1"
    assert sheet["E2"].value == "01"
    assert sheet["F3"].value == "002"
    assert sheet["I3"].value == 20
    assert sheet["K4"].value == "BX28"
    assert sheet["M2"].value == 585.9
    assert sheet["N5"].value == 864.9
    assert sheet["D5"].value == "P002"
    assert sheet["A2"].value == "⚪"
    assert sheet.max_column == 14
    reference = load_workbook(Path(__file__).parents[1] / "fixtures" / "模拟结果订单信息.xlsx")
    assert book.sheetnames == reference.sheetnames
    assert next(sheet.values) == next(reference["Sheet1"].values)
    assert sheet.merged_cells == reference["Sheet1"].merged_cells

    segment = order["proposals"][0]["segments"][1]
    segment["box_parts"] = [
        {"box_id": "BX12", "count": 2, "unit_price": "100.00"},
        {"box_id": "BX28", "count": 1, "unit_price": "79.00"},
    ]
    mixed = load_workbook(io.BytesIO(build_appointment_workbook([order])))["Sheet1"]
    assert [mixed[f"K{i}"].value for i in (4, 5)] == ["BX12", "BX28"]
    assert [mixed[f"M{i}"].value for i in (4, 5)] == [100, 79]
    assert mixed["I5"].value is None
    assert mixed["N2"].value == 864.9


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


def test_select_priced_box_for_current_route(client: TestClient) -> None:
    _seed_all(client)
    _upload(
        client,
        "quotes",
        (
            ",".join(QUOTE_COLUMNS) + "\nS1,2-8℃,0-10,苏州,上海,20\nS1,2-8℃,11-100,苏州,北京,90\n"
        ).encode(),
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
    _upload(client, "geo", (",".join(GEO_COLUMNS) + "\nS1,B1,10,100,100,100.4,2-8℃\n").encode())
    _upload(client, "pv", b"sap_code,length_mm,width_mm,height_mm\nSAP1,100,100,80.3\n")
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
    for item in items:
        endpoint = base + "/orders/" + _path_order_id(str(item.pop("order_id")))
        applied = client.post(endpoint + "/preview", json=item).raise_for_status().json()
    validation = client.get(base + "/validation").json()
    assert "UNSAVED_ORDER" in {b["code"] for b in validation["blockers"]}
    refreshed = client.get(base).json()
    assert refreshed["cost_summary"] == applied["cost_summary"]
    assert refreshed["cost_summary"]["current"] == "323.45"
    assert refreshed["orders"][0]["selected_supplier_id"] == "S1"
    assert refreshed["orders"][1]["current_amount"] == "123.45"
    assert client.post(base + "/commit").status_code == 409
    saves = [
        {"order_id": o["order_id"], "draft_id": o["draft_id"], "expected_revision": o["revision"]}
        for o in refreshed["orders"]
    ]
    assert all(o["draft_id"] for o in saves)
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
    final = client.get(base).json()
    assert final["cost_summary"] == refreshed["cost_summary"]
    assert final["orders"][0]["selected_supplier_id"] == "S1"
    assert final["orders"][1]["current_amount"] == "123.45"
    assert all(not o["draft_id"] and o["revision"] == 1 for o in final["orders"])
    assert client.post(base + "/commit").status_code == 200


def test_failed_import_does_not_replace_orders_or_expire_simulation(client: TestClient) -> None:
    _seed_all(client)
    sim = _create(client)
    original = client.get("/api/v1/orders").json()
    for column in ("药物名称", "医院名称", "最小包装单位"):
        row = _order_row("BAD", "01", "1")
        row[column] = ""
        response = client.post(
            "/api/v1/orders/import",
            files={"file": ("bad.csv", _order_csv([_order_row("ok", "02", "1"), row]), "text/csv")},
        )
        assert response.status_code == 422
        assert client.get("/api/v1/orders").json() == original
        assert not client.get(f"/api/v1/simulations/{sim['simulation_id']}").json()["expired"]


def test_custom_scope_keeps_all_quotes_and_checks_competitor_capacity(client: TestClient) -> None:
    _seed_all(client)
    for limit, best in [(10, "270.00"), (4, "290.00")]:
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
        assert summary["best"] == best
        assert summary["worst"] == summary["current"] == "300.00"
        assert len(saved.json()["order"]["proposals"]) == 1


def test_no_route_requires_explicit_manual_price(client: TestClient) -> None:
    _seed_all(client)
    simulation = client.post(
        "/api/v1/simulations",
        json={"parameters": {"mode": "scalar", "suppliers": ["S1"], "default_origin_city": "南京"}},
    ).json()
    target = simulation["orders"][0]
    assert target["selected_supplier_id"] is None
    assert target["current_amount"] is None
    segment = target["proposals"][0]["segments"][0]
    path = (
        f"/api/v1/simulations/{simulation['simulation_id']}"
        f"/orders/{_path_order_id(target['order_id'])}"
    )
    body = {
        "expected_revision": 0,
        "supplier_id": "S1",
        "segments": [{"unit_id": segment["unit_id"], "box_id": "B2", "box_count": 1}],
    }
    assert client.patch(path, json=body).status_code == 422
    body["segments"][0]["unit_price"] = "123.45"
    result = client.patch(path, json=body)
    assert result.status_code == 200, result.text
    assert result.json()["cost_summary"]["current"] == "123.45"
    assert result.json()["cost_summary"]["manual_released"] == 1
    assert result.json()["cost_summary"]["best"] == "0.00"
    base = f"/api/v1/simulations/{simulation['simulation_id']}"
    other = simulation["orders"][1]["order_id"]
    body["segments"][0]["unit_id"] = other
    assert client.patch(base + "/orders/" + _path_order_id(other), json=body).is_success
    assert client.post(base + "/commit").is_success
    book = load_workbook(io.BytesIO(client.get(base + "/exports/simulation").content))
    assert book["比价情况"]["C2"].value == "人工指定·已计入"
    assert book["成本汇总"]["B5"].value == "不可比"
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


def test_discard_restores_only_target_quote_and_preserves_other_draft(client: TestClient) -> None:
    _seed_all(client)
    sim = _create(client)
    base = f"/api/v1/simulations/{sim['simulation_id']}"
    first, second = sim["orders"]
    path = base + "/orders/" + _path_order_id(first["order_id"])
    other = base + "/orders/" + _path_order_id(second["order_id"])
    original = client.patch(path, json={"expected_revision": 0, "supplier_id": "S1"}).json()
    preview = client.post(
        path + "/preview",
        json={
            "expected_revision": 1,
            "segments": [{"unit_id": first["order_id"], "box_id": "B1", "box_count": 3}],
        },
    ).json()
    next_draft = client.post(
        path + "/preview",
        json={
            "expected_revision": 1,
            "draft_id": preview["order"]["draft_id"],
            "supplier_id": "S2",
        },
    ).json()
    pending = client.post(
        other + "/preview", json={"expected_revision": 0, "supplier_id": "S1"}
    ).json()
    body = {"expected_revision": 1, "draft_id": preview["order"]["draft_id"]}
    assert client.post(path + "/discard", json=body).status_code == 409
    body["draft_id"] = next_draft["order"]["draft_id"]
    restored = client.post(path + "/discard", json=body)
    assert restored.status_code == 200, restored.text
    assert restored.json()["order"] == original["order"]
    assert restored.json()["cost_summary"]["best"] == sim["cost_summary"]["best"]
    assert restored.json()["cost_summary"]["current"] == "300.00"
    assert client.get(base).json()["orders"][1] == pending["order"]
    assert client.post(path + "/discard", json=body).status_code == 409
    assert client.post(base + "/commit").status_code == 409


def test_mixed_sap_limit_aggregates_repeated_lines(client: TestClient) -> None:
    _seed_datasets(client)
    _upload(
        client,
        "pv",
        _csv(
            PV_COLUMNS,
            [
                _row(PV_COLUMNS, sap_code=code, length_mm="100", width_mm="100", height_mm="100")
                for code in ("SAP1", "SAP2")
            ],
        ),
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
    _upload(
        client,
        "quotes",
        _csv(
            QUOTE_COLUMNS,
            [
                _row(
                    QUOTE_COLUMNS,
                    supplier_id="S1",
                    temperature=t,
                    volume_range=band,
                    origin_city="苏州",
                    dest_city="北京",
                    unit_price=price,
                )
                for t in zones
                for band, price in [("0-10", "100.00"), ("11-100", "200.00")]
            ],
        ),
    )
    _upload(
        client,
        "geo",
        _csv(
            GEO_COLUMNS,
            [
                _row(
                    GEO_COLUMNS,
                    supplier_id="S1",
                    box_id=bid,
                    billing_volume_l=v,
                    temperature=t,
                    inner_l_mm="200",
                    inner_w_mm="200",
                    inner_h_mm="200",
                )
                for t in zones
                for bid, v in [("B1", "10"), ("B2", "30")]
            ],
        ),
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


def test_selection_strategies_choose_different_boxes_and_keep_freight(client: TestClient) -> None:
    _seed_all(client)
    _upload(
        client,
        "quotes",
        _csv(
            QUOTE_COLUMNS,
            [
                _row(
                    QUOTE_COLUMNS,
                    supplier_id="S1",
                    temperature="2-8℃",
                    volume_range=band,
                    origin_city="苏州",
                    dest_city="北京",
                    unit_price=price,
                )
                for band, price in [("0-10", "90.00"), ("11-30", "200.00"), ("31-100", "380.00")]
            ],
        ),
    )
    _upload(
        client,
        "geo",
        _csv(
            GEO_COLUMNS,
            [
                _row(
                    GEO_COLUMNS,
                    supplier_id="S1",
                    box_id=bid,
                    billing_volume_l=v,
                    temperature="2-8℃",
                    inner_l_mm=x,
                    inner_w_mm=x,
                    inner_h_mm=z,
                )
                for bid, v, x, z in [
                    ("B1", "10", "200", "200"),
                    ("B2", "30", "300", "300"),
                    ("B3", "40", "200", "400"),
                ]
            ],
        ),
    )
    for mode in ("scalar", "preview_3d", "shadow_3d", "enforce_3d"):
        for strategy, bid, n, price in [
            ("boxes", "B3", 1, "380.00"),
            ("cost", "B1", 2, "180.00"),
            ("balanced", "B2", 1, "200.00"),
        ]:
            params = {"suppliers": ["S1"], "mode": mode, "strategy": strategy}
            response = client.post("/api/v1/simulations", json={"parameters": params})
            assert response.is_success, response.text
            sim = response.json()
            base = "/api/v1/simulations/" + sim["simulation_id"]
            assert client.get(base).json()["parameters"]["strategy"] == strategy
            order = sim["orders"][0]
            proposal = order["proposals"][0]
            segment = proposal["segments"][0]
            assert (segment["box_id"], segment["box_count"], order["current_amount"]) == (
                bid,
                n,
                price,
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


def test_balanced_can_prefer_higher_freight_with_better_utilization(client: TestClient) -> None:
    _seed_all(client)
    _upload(
        client,
        "geo",
        _csv(
            GEO_COLUMNS,
            [
                _row(
                    GEO_COLUMNS,
                    supplier_id=sid,
                    box_id="B2",
                    billing_volume_l="30",
                    temperature="2-8℃",
                    inner_l_mm=x,
                    inner_w_mm=x,
                    inner_h_mm="400",
                )
                for sid, x in [("S1", "200"), ("S2", "400")]
            ],
        ),
    )
    for strategy, supplier in [("cost", "S2"), ("balanced", "S1")]:
        result = client.post(
            "/api/v1/simulations",
            json={"parameters": {"suppliers": ["S1", "S2"], "strategy": strategy}},
        ).json()
        assert result["parameters"]["mode"] == "enforce_3d"
        assert result["orders"][0]["selected_supplier_id"] == supplier
        assert result["cost_summary"]["best"] == "380.00"
        assert result["cost_summary"]["current"] == (
            "400.00" if strategy == "balanced" else "380.00"
        )


def test_default_rejects_cheapest_box_when_orientation_fails(client: TestClient) -> None:
    _seed_all(client)
    _upload(
        client,
        "pv",
        _csv(
            PV_COLUMNS,
            [_row(PV_COLUMNS, sap_code="SAP1", length_mm="250", width_mm="50", height_mm="50")],
        ),
    )
    for extras in ({}, {"strategy": "cost"}, {"strategy": "balanced"}):
        result = client.post(
            "/api/v1/simulations", json={"parameters": {"suppliers": ["S1"], **extras}}
        ).json()
        assert result["parameters"]["strategy"] == extras.get("strategy", "boxes")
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


def test_master_calculation_settings_survive_restart_and_isolate_sample(tmp_path: Path) -> None:
    url = "/api/v1/master"
    with _client(tmp_path) as client:
        _seed_all(client)
        initial = client.get(url).json()
        assert initial["settings"]["alpha"] == "0.80"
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
        assert saved.json()["data"] == initial["data"]
        assert client.put(url, json=payload).status_code == 409
        payload["revision"] = saved.json()["revision"]
        settings["rules"] = {"products": {"missing": {}}}
        assert client.put(url, json=payload).status_code == 422
        assert client.post("/api/v1/orders/sample").status_code == 200
        assert client.get(url).json()["settings"]["strategy"] == "boxes"
        assert client.delete("/api/v1/orders/sample").status_code == 200
        assert client.get(url).json()["settings"] == saved.json()["settings"]
        assert _create(client)["parameters"]["strategy"] == "cost"
    with _client(tmp_path) as client:
        assert client.get(url).json()["settings"] == saved.json()["settings"]
        _seed_all(client)
        parameters = _create(client)["parameters"]
        assert parameters["alpha"] == "0.65"
        assert parameters["rules"]["products"]["SAP1"]["rotations"] == ["XYZ"]
        assert parameters["rules"]["boxes"][0]["reserved_height_mm"] == 5
