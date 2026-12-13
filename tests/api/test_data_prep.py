import io

from openpyxl import load_workbook

from tests.api.test_exports import _datasets, _order_csv

FIXTURES = __import__("pathlib").Path(__file__).resolve().parents[1] / "fixtures"


def _upload(client, csrf, kind, filename, content):
    response = client.post(
        "/api/v1/datasets",
        data={"kind": kind},
        files={"file": (filename, content, "application/octet-stream")},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_template_downloads(client, csrf) -> None:
    response = client.get("/api/v1/templates/orders")
    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content))
    assert len([cell.value for cell in workbook["订单上传模板"][1]]) == 35

    packing = client.get("/api/v1/templates/packing")
    assert packing.status_code == 200
    assert len(load_workbook(io.BytesIO(packing.content)).worksheets[0][1]) == 9

    assert client.get("/api/v1/templates/unknown").status_code == 404


def test_preview_orders_and_geo(client, csrf) -> None:
    orders = _upload(client, csrf, "orders", "orders.csv", _order_csv())
    preview = client.get(f"/api/v1/datasets/{orders['id']}/preview")
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["kind"] == "orders"
    assert len(body["columns"]) == 35
    assert body["total"] == 1
    assert body["rows"][0]["order_id"] == "P001|01|SAPC1"

    geo = _upload(
        client, csrf, "geo", "geo.csv", (FIXTURES / "data/箱型几何规格.csv").read_bytes()
    )
    geo_preview = client.get(f"/api/v1/datasets/{geo['id']}/preview?alpha=0.8").json()
    assert any(column["key"] == "effective_volume_l" for column in geo_preview["columns"])
    assert geo_preview["rows"][0]["effective_volume_l"]


def test_in_place_order_edit(client, csrf) -> None:
    version = _upload(client, csrf, "orders", "orders.csv", _order_csv())
    url = f"/api/v1/datasets/{version['id']}/rows"
    headers = {"X-CSRF-Token": csrf}

    updated = client.put(
        url,
        json={
            "expected_sha256": version["sha256"],
            "patches": [{"index": 0, "values": {"hospital_address": "新地址"}}],
        },
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"]["id"] == version["id"]
    assert updated.json()["version"]["sha256"] != version["sha256"]

    preview = client.get(f"/api/v1/datasets/{version['id']}/preview").json()
    assert preview["rows"][0]["hospital_address"] == "新地址"

    stale = client.put(
        url,
        json={
            "expected_sha256": version["sha256"],
            "patches": [{"index": 0, "values": {"hospital_address": "旧地址"}}],
        },
        headers=headers,
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "DATASET_CONFLICT"

    current_sha = updated.json()["version"]["sha256"]
    forbidden = client.put(
        url,
        json={
            "expected_sha256": current_sha,
            "patches": [{"index": 0, "values": {"order_id": "x"}}],
        },
        headers=headers,
    )
    assert forbidden.status_code == 422
    assert forbidden.json()["code"] == "FIELD_NOT_EDITABLE"

    invalid = client.put(
        url,
        json={
            "expected_sha256": current_sha,
            "patches": [
                {
                    "index": 0,
                    "values": {"qty": "0"},
                }
            ],
        },
        headers=headers,
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "DATASET_INVALID"


def test_dataset_delete_and_suppliers(client, csrf) -> None:
    quotes = [
        _upload(
            client, csrf, "quotes", "S1.csv",
            (FIXTURES / "data/quotes_v2/分配报价_S1_生生物流.csv").read_bytes(),
        ),
        _upload(
            client, csrf, "quotes", "S2.csv",
            (FIXTURES / "data/quotes_v2/分配报价_S2_中集冷云.csv").read_bytes(),
        ),
    ]
    suppliers = client.get(
        "/api/v1/dataset-suppliers",
        params={"ids": ",".join(str(item["id"]) for item in quotes)},
    )
    assert suppliers.status_code == 200, suppliers.text
    assert {item["supplier_id"] for item in suppliers.json()["suppliers"]} == {"S1", "S2"}

    orders = _upload(client, csrf, "orders", "orders.csv", _order_csv())
    deleted = client.delete(
        f"/api/v1/datasets/{orders['id']}", headers={"X-CSRF-Token": csrf}
    )
    assert deleted.status_code == 200
    assert (
        client.get(f"/api/v1/datasets/{orders['id']}/preview").status_code == 404
    )

    cleared = client.delete(
        "/api/v1/datasets", params={"kind": "quotes"}, headers={"X-CSRF-Token": csrf}
    )
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 2


def test_samples_seed_and_batch(client, csrf) -> None:
    first = client.post("/api/v1/samples/load", headers={"X-CSRF-Token": csrf})
    assert first.status_code == 200, first.text
    versions = first.json()["versions"]
    assert {"quotes", "geo", "pv", "cap", "orders", "region", "zones",
            "allowed_boxes", "volume_map"} <= set(versions)

    second = client.post("/api/v1/samples/load", headers={"X-CSRF-Token": csrf})
    assert second.status_code == 200
    assert second.json()["versions"] == versions

    batch = client.post(
        "/api/v1/batches",
        json={
            "dataset_version_ids": versions,
            "alpha": "0.80",
            "origin_city": "苏州",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert batch.status_code == 200, batch.text
    assert len(batch.json()["result"]["order_ids"]) == 10


def test_batch_supplier_scope_validation(client, csrf) -> None:
    datasets = _datasets(client, csrf)
    unknown = client.post(
        "/api/v1/batches",
        json={
            "dataset_version_ids": datasets,
            "alpha": "0.80",
            "origin_city": "苏州",
            "supplier_ids": ["S9"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "SUPPLIER_UNKNOWN"

    scoped = client.post(
        "/api/v1/batches",
        json={
            "dataset_version_ids": datasets,
            "alpha": "0.80",
            "origin_city": "苏州",
            "supplier_ids": ["S1"],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert scoped.status_code == 200, scoped.text
    assert scoped.json()["result"]["supplier_ids"] == ["S1"]

    missing = client.post(
        "/api/v1/batches",
        json={"dataset_version_ids": {"orders": datasets["orders"]},
              "alpha": "0.80", "origin_city": "苏州"},
        headers={"X-CSRF-Token": csrf},
    )
    assert missing.status_code == 422
    assert missing.json()["code"] == "DATASET_MISSING"


def test_full_sample_order_detail_and_validation_use_batch_snapshot(client, csrf) -> None:
    headers = {"X-CSRF-Token": csrf}
    sample = client.post("/api/v1/samples/load?scenario=full", headers=headers)
    assert sample.status_code == 200, sample.text
    versions = sample.json()["versions"]
    response = client.post(
        "/api/v1/batches", json={"dataset_version_ids": versions}, headers=headers
    )
    assert response.status_code == 200, response.text
    batch = response.json()
    assert len(batch["result"]["order_ids"]) == 50
    assert batch["result"]["supplier_ids"] == ["S1", "S2", "S3"]

    base = f"/api/v1/batches/{batch['batch_id']}"
    comparisons = batch["result"]["comparisons"]
    order = next(item for item in comparisons if any(len(s["lines"]) > 1 for s in item["segments"]))
    url = f"{base}/orders/{order['order_id']}/detail"
    detail = client.get(url).json()
    assert len(detail["columns"]) == 35
    assert len(detail["rows"]) > 1
    assert all(row["sap_code"] for row in detail["rows"])
    assert client.get(f"{base}/orders/nonexistent/detail").status_code == 404

    check = client.get(f"{base}/validation?revision=0").json()
    assert check["revision_no"] == 0
    assert check["snapshot_current"]
    assert check["problems"]
    assert all(item["passed"] for item in client.get("/api/v1/samples/diagnostics").json()["checks"])

    order_version = versions["orders"][0]
    deleted = client.delete(f"/api/v1/datasets/{order_version}", headers=headers)
    assert deleted.status_code == 200
    assert client.get(url).json() == detail


def test_run_with_geometry_when_capacity_matrix_is_omitted(client, csrf) -> None:
    datasets = _datasets(client, csrf)
    datasets.pop("cap")
    response = client.post(
        "/api/v1/batches",
        json={"dataset_version_ids": datasets},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"]["cost_summary"]["covered"] == 1
