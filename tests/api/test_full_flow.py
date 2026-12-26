from __future__ import annotations

import io
from decimal import Decimal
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

    # 1. 首次启动载入业务模板，示例计算使用独立工作区
    datasets = client.get("/api/v1/datasets").json()
    assert datasets["missing"] == []
    assert not datasets["sample_mode"]
    assert client.post("/api/v1/orders/sample").json()["imported"] == 64

    assert client.get("/api/v1/datasets").json()["sample_mode"]
    suppliers = client.get("/api/v1/datasets/suppliers").raise_for_status().json()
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
    assert len(complete_ids) == 50
    assert sum(len(order["rows"]) for order in first_body["orders"]) == 64
    assert first_body["cost_summary"]["current"] == "19782.96"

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
    target = next(order for order in simulation["orders"] if order["plan_no"] == "P101")
    other = next(order for order in simulation["orders"] if order["plan_no"] == "P102")
    assert (target["selected_supplier_id"], target["current_amount"]) == ("中集冷云", "279.00")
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
    assert segment["box_id"] != "BX130"
    path = f"/api/v1/simulations/{simulation_id}/orders/{quote(target['order_id'], safe='')}"
    body = {
        "segments": [
            {
                "unit_id": segment["unit_id"],
                "box_id": "BX130",
                "box_count": 1,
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
    assert refreshed_target["current_amount"] == "585.90"
    assert refreshed["cost_summary"]["current"] == "20089.86"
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
    assert result_book.sheetnames == [
        "异常内容",
        "执行方案",
        "竞价池比价",
        "全库基准分析",
        "成本汇总",
    ]
    # Every detailed amount should be summable once per ticket, even when
    # several suppliers could provide the same bill of cartons.
    costs = refreshed["cost_summary"]
    assert [sheet.max_row - 1 for sheet in result_book] == [0, 50, 150, 150, 6]
    summary = result_book["成本汇总"]
    for metric, sheet, column, row, count in [
        ("current", "执行方案", "C", 3, "covered"),
        ("benchmark_mean", "全库基准分析", "I", 4, "benchmark_count"),
        ("benchmark_saving", "全库基准分析", "J", 5, "benchmark_count"),
        ("pool_alternative", "竞价池比价", "N", 6, "pool_count"),
        ("pool_difference", "竞价池比价", "O", 7, "pool_count"),
    ]:
        cells = result_book[sheet][column][1:]
        amounts = [Decimal(str(cell.value)) for cell in cells if cell.data_type == "n"]
        assert len(amounts) == summary[f"C{row}"].value == costs[count]
        assert sum(amounts) == Decimal(str(summary[f"B{row}"].value)) == Decimal(costs[metric])
    execution = next(r for r in result_book["执行方案"].values if r[0] == target["order_id"])
    assert "BX130×1" in execution[4]
    assert execution[7] == "是"

    appointment_book = load_workbook(io.BytesIO(appointment_export.content))
    assert appointment_book.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"]
    detail_rows = list(appointment_book["原订单推荐信息"].iter_rows(values_only=True))
    assert len(detail_rows) == 65  # 64 行订单明细和 1 行表头

    booking = list(appointment_book.worksheets[1].values)
    assert booking[0][:3] == ("序号", "供应商", "取件日期")
    assert all(row[1] and row[2:5] == (None, None, None) for row in booking[1:])
    assert sum(row[19] for row in booking[1:]) == sum(
        row[2] for row in list(appointment_book.worksheets[2].values)[1:]
    )

    # 已确认后不可在线修改，重复下载保持同一套原件。
    second_save = client.patch(path, json={**body, "expected_revision": 1, "draft_id": None})
    assert second_save.status_code == 409 and second_save.json()["code"] == "LOCKED"
    assert (
        client.get(f"/api/v1/simulations/{simulation_id}/exports/simulation").content
        == result_export.content
    )
    assert "示例数据" in result_book.worksheets[0]["A1"].comment.text
    assert "示例数据" in appointment_book.worksheets[0]["A1"].comment.text
