from __future__ import annotations

import io
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings


def _order_key(row: dict[str, object]) -> str:
    return "|".join(
        str(row.get(key, "") or "").strip() for key in ("plan_id", "center_id", "center_sap")
    )


@pytest.fixture
def seeded_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(tmp_path),
    )
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        token = client.get("/api/v1/session").json()["token"]
        client.headers["X-ALDS-Token"] = token
        yield client


def test_full_execution_flow(seeded_client: TestClient) -> None:
    client = seeded_client

    # 1. 首次启动为空，载入示例后生成三张表
    datasets = client.get("/api/v1/datasets").json()
    assert set(datasets["missing"]) == {"quotes", "geo", "pv"}
    assert client.post("/api/v1/orders/sample").json()["imported"] == 64

    preview = client.get("/api/v1/datasets/quotes/preview").json()
    supplier_index = preview["columns"].index("供应商")
    suppliers = sorted({row[supplier_index] for row in preview["rows"] if row[supplier_index]})
    parameters = {
        "suppliers": suppliers,
        "default_origin_city": "苏州",
        "alpha": "0.80",
    }

    # 2. 参数设置：先跑一次，筛出可完整计价的订单，构造可提交方案
    first = client.post("/api/v1/simulations", json={"parameters": parameters})
    assert first.status_code == 200, first.text
    first_body = first.json()
    complete_ids = {
        order["order_id"] for order in first_body["orders"] if order["status"]["complete"]
    }
    blocked_ids = {
        blocker["order_id"]
        for blocker in client.get(
            f"/api/v1/simulations/{first_body['simulation_id']}/validation"
        ).json()["blockers"]
        if blocker["order_id"]
    }
    complete_ids -= blocked_ids
    assert complete_ids

    rows = client.get("/api/v1/orders").json()["rows"]
    kept = [row for row in rows if _order_key(row) in complete_ids]
    assert client.put("/api/v1/orders", json={"rows": kept}).status_code == 200

    created = client.post("/api/v1/simulations", json={"parameters": parameters})
    assert created.status_code == 200, created.text
    simulation = created.json()
    simulation_id = simulation["simulation_id"]
    assert {order["order_id"] for order in simulation["orders"]} == complete_ids

    validation = client.get(f"/api/v1/simulations/{simulation_id}/validation").json()
    assert validation["valid"] is True, validation

    # 3. 模拟结果：单票预览 → 保存，其他订单不变
    target = simulation["orders"][0]
    other = simulation["orders"][1]
    selected = next(
        proposal
        for proposal in target["proposals"]
        if proposal["supplier_id"] == target["selected_supplier_id"]
    )
    segment = selected["segments"][0]
    assert target["rows"]
    assert target["plan_no"]
    assert segment["box_options"]
    assert segment["editable"] is True
    assert segment["unit_price"]
    path = f"/api/v1/simulations/{simulation_id}/orders/{quote(target['order_id'], safe='')}"
    body = {
        "segments": [
            {
                "unit_id": segment["unit_id"],
                "box_id": segment["box_id"],
                "box_count": segment["box_count"] + 1,
            }
        ],
        "expected_revision": 0,
    }

    preview_response = client.post(f"{path}/preview", json=body)
    assert preview_response.status_code == 200, preview_response.text
    assert preview_response.json()["revision"] == 1

    body["draft_id"] = preview_response.json()["order"]["draft_id"]
    saved = client.patch(path, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 1

    refreshed = client.get(f"/api/v1/simulations/{simulation_id}").json()
    refreshed_target = next(
        order for order in refreshed["orders"] if order["order_id"] == target["order_id"]
    )
    refreshed_other = next(
        order for order in refreshed["orders"] if order["order_id"] == other["order_id"]
    )
    assert refreshed_target["current_amount"] != target["current_amount"]
    assert refreshed_target["revision"] == 1
    assert refreshed_other["current_amount"] == other["current_amount"]
    assert refreshed["cost_summary"]["current"] == saved.json()["cost_summary"]["current"]

    # 4. 校验与导出：未提交禁止导出；提交后两类 Excel 与页面金额一致
    blocked = client.get(f"/api/v1/simulations/{simulation_id}/exports/simulation")
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "SIMULATION_NOT_COMMITTED"

    committed = client.post(f"/api/v1/simulations/{simulation_id}/commit")
    assert committed.status_code == 200, committed.text
    assert committed.json()["valid"] is True

    result_export = client.get(f"/api/v1/simulations/{simulation_id}/exports/simulation")
    appointment_export = client.get(f"/api/v1/simulations/{simulation_id}/exports/appointment")
    assert result_export.status_code == 200, result_export.text
    assert appointment_export.status_code == 200, appointment_export.text

    result_book = load_workbook(io.BytesIO(result_export.content))
    assert result_book.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"]
    summary_rows = list(result_book["成本汇总"].iter_rows(values_only=True))
    assert summary_rows[2][1] == refreshed["cost_summary"]["current"]

    appointment_book = load_workbook(io.BytesIO(appointment_export.content))
    assert appointment_book.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"]
    detail_rows = list(appointment_book["供应商预约信息"].iter_rows(values_only=True))
    assert len(detail_rows) > 1

    # 保存后撤销提交，导出重新被拦截
    second_save = client.patch(path, json={**body, "expected_revision": 1, "draft_id": None})
    assert second_save.status_code == 200, second_save.text
    assert client.get(f"/api/v1/simulations/{simulation_id}/exports/simulation").status_code == 409
