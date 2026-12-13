import csv
import io
from pathlib import Path

from openpyxl import load_workbook

from alds.adapters.spreadsheets.schemas import ORDER_FIELDS

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ORDER_ID = "P001|01|SAPC1"


def _order_csv() -> bytes:
    header = [field.cn for field in ORDER_FIELDS]
    values = {
        "plan_id": "P001",
        "center_id": "01",
        "center_sap": "SAPC1",
        "sap_code": "CN05-IBI363010",
        "drug_name": "注射用重组蛋白A",
        "zone_raw": "2-8℃",
        "qty": "10",
        "hospital_city": "北京",
    }
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerow([values.get(field.key, "") for field in ORDER_FIELDS])
    return buffer.getvalue().encode("utf-8-sig")


def _upload(client, csrf: str, kind: str, filename: str, content: bytes) -> int:
    response = client.post(
        "/api/v1/datasets",
        data={"kind": kind},
        files={"file": (filename, content, "application/octet-stream")},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _datasets(client, csrf: str) -> dict:
    data = FIXTURES / "data"
    return {
        "quotes": [
            _upload(
                client, csrf, "quotes", "S1.csv",
                (data / "quotes_v2/分配报价_S1_生生物流.csv").read_bytes(),
            ),
            _upload(
                client, csrf, "quotes", "S2.csv",
                (data / "quotes_v2/分配报价_S2_中集冷云.csv").read_bytes(),
            ),
        ],
        "geo": _upload(client, csrf, "geo", "geo.csv", (data / "箱型几何规格.csv").read_bytes()),
        "pv": _upload(client, csrf, "pv", "pv.csv", (data / "产品体积主数据.csv").read_bytes()),
        "cap": _upload(
            client, csrf, "cap", "cap.csv", (data / "分配模拟容量矩阵.csv").read_bytes()
        ),
        "orders": _upload(client, csrf, "orders", "orders.csv", _order_csv()),
        "region": _upload(
            client, csrf, "region", "region.csv", (data / "区域字典.csv").read_bytes()
        ),
        "zones": _upload(
            client, csrf, "zones", "zones.csv", (data / "业务温区字典.csv").read_bytes()
        ),
        "allowed_boxes": _upload(
            client, csrf, "allowed_boxes", "allowed.csv", (data / "温区允许箱型.csv").read_bytes()
        ),
        "volume_map": _upload(
            client, csrf, "volume_map", "volume_map.csv",
            (data / "分配模拟体积档映射.csv").read_bytes(),
        ),
    }


def _create_batch(client, csrf: str) -> dict:
    response = client.post(
        "/api/v1/batches",
        json={
            "dataset_version_ids": _datasets(client, csrf),
            "alpha": "0.80",
            "origin_city": "苏州",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_result_export_has_five_sheets(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    assert batch["revision_no"] == 0
    assert batch["result"]["order_ids"] == [ORDER_ID]
    assert batch["params"]["alpha"] == "0.80"
    assert "orders" in batch["dataset_version_ids"]
    assert any(item["version_id"] for item in batch["source_files"])

    response = client.post(
        f"/api/v1/batches/{batch['batch_id']}/exports",
        json={"kind": "result"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["异常内容", "比价情况", "成本最优", "成本最差", "成本汇总"]
    summary = workbook["成本汇总"]
    assert summary.max_row == 7
    assert summary["A2"].value == "最优选择成本"


def test_appointment_requires_released_revision(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    batch_id = batch["batch_id"]

    blocked = client.post(
        f"/api/v1/batches/{batch_id}/exports",
        json={"kind": "appointment"},
        headers={"X-CSRF-Token": csrf},
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "APPOINTMENT_REQUIRES_RELEASE"

    released = client.post(
        f"/api/v1/batches/{batch_id}/release",
        json={"reason": "批次放行"},
        headers={"X-CSRF-Token": csrf},
    )
    assert released.status_code == 200, released.text
    assert released.json()["revision_kind"] == "released"

    response = client.post(
        f"/api/v1/batches/{batch_id}/exports",
        json={"kind": "appointment"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    workbook = load_workbook(io.BytesIO(response.content))
    assert workbook.sheetnames == ["原订单推荐信息", "供应商预约信息", "箱型数量汇总"]
    assert workbook["原订单推荐信息"].max_column == 40


def test_export_is_repeatable(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    batch_id = batch["batch_id"]
    first = client.post(
        f"/api/v1/batches/{batch_id}/exports",
        json={"kind": "result"},
        headers={"X-CSRF-Token": csrf},
    )
    second = client.post(
        f"/api/v1/batches/{batch_id}/exports",
        json={"kind": "result"},
        headers={"X-CSRF-Token": csrf},
    )
    assert first.content == second.content


def test_save_conflict_and_idempotency(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    batch_id = batch["batch_id"]
    comparison = batch["result"]["comparisons"][0]
    other = next(
        proposal["supplier_id"]
        for proposal in comparison["proposals"]
        if proposal["supplier_id"] != comparison["selected_supplier_id"]
    )
    body = {
        "changes": {"selected_supplier": other},
        "expected_order_version": 1,
        "mutation_id": "m1",
    }
    saved = client.patch(
        f"/api/v1/batches/{batch_id}/orders/{ORDER_ID}",
        json=body,
        headers={"X-CSRF-Token": csrf},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision_no"] == 1

    again = client.patch(
        f"/api/v1/batches/{batch_id}/orders/{ORDER_ID}",
        json=body,
        headers={"X-CSRF-Token": csrf},
    )
    assert again.status_code == 200
    assert again.json()["idempotent"] is True
    assert again.json()["revision_no"] == 1

    stale = client.patch(
        f"/api/v1/batches/{batch_id}/orders/{ORDER_ID}",
        json={"changes": {"selected_supplier": other}, "expected_order_version": 1},
        headers={"X-CSRF-Token": csrf},
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "ORDER_VERSION_CONFLICT"


def test_csrf_required(client, csrf) -> None:
    response = client.post(
        "/api/v1/batches",
        json={"dataset_version_ids": {}, "alpha": "0.80", "origin_city": "苏州"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "CSRF_INVALID"


def test_unauthenticated_rejected(client) -> None:
    assert client.get("/api/v1/batches/1").status_code == 401


def test_audit_is_admin_only_and_lists_events(client, csrf) -> None:
    _create_batch(client, csrf)
    response = client.get("/api/v1/audit")
    assert response.status_code == 200
    actions = {event["action"] for event in response.json()["events"]}
    assert "batch.create" in actions


def test_batch_list_and_revision_history(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    batch_id = batch["batch_id"]

    listed = client.get("/api/v1/batches")
    assert listed.status_code == 200
    ids = [item["id"] for item in listed.json()["batches"]]
    assert batch_id in ids

    client.post(
        f"/api/v1/batches/{batch_id}/release",
        json={"reason": "放行"},
        headers={"X-CSRF-Token": csrf},
    )
    history = client.get(f"/api/v1/batches/{batch_id}/revisions")
    assert history.status_code == 200
    revisions = history.json()["revisions"]
    assert [item["revision_no"] for item in revisions] == [0, 1]
    assert revisions[1]["kind"] == "released"


def test_release_rejects_stale_expected_revision(client, csrf) -> None:
    batch = _create_batch(client, csrf)
    response = client.post(
        f"/api/v1/batches/{batch['batch_id']}/release",
        json={"reason": "放行", "expected_revision_no": 99},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "REVISION_CONFLICT"
