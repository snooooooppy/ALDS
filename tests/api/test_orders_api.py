from __future__ import annotations

import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _upload(client: TestClient, filename: str, content: bytes):
    return client.post(
        "/api/v1/orders/import",
        files={"file": (filename, content, "text/csv")},
    )


def test_import_35_columns_and_update(client: TestClient) -> None:
    response = _upload(client, "orders_35.csv", (FIXTURES / "orders_35.csv").read_bytes())

    assert response.status_code == 200, response.text
    rows = response.json()["orders"]
    assert len(rows) == 2
    assert rows[0]["plan_id"] == "P001"

    changed = [dict(row) for row in rows]
    changed[0]["qty"] = changed[0]["qty"] + 1
    saved = client.put("/api/v1/orders", json={"rows": changed})
    assert saved.status_code == 200, saved.text

    listed = client.get("/api/v1/orders").json()["rows"]
    assert listed[0]["qty"] == changed[0]["qty"]


def test_import_merged_backup(client: TestClient) -> None:
    text = (FIXTURES / "orders_35.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    for row in rows:
        row[19:21] = ["backup收货人及电话" if row is rows[0] else "张三-13800000000"]
    rows[2][19] = "李四/王五 138 0000 0001"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    response = _upload(client, "merged.csv", buffer.getvalue().encode())
    assert response.is_success
    first, second = response.json()["orders"]
    assert (first["backup_receiver"], first["backup_contact"]) == ("张三", "13800000000")
    assert (second["backup_receiver"], second["backup_contact"]) == ("李四/王五", "13800000001")
    assert response.json()["warnings"] == []

    rows[1][19] = "张三 123"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    result = _upload(client, "merged.csv", buffer.getvalue().encode()).json()
    assert result["orders"][0]["backup_receiver"] == "张三 123"
    assert result["orders"][0]["backup_contact"] == ""
    assert "第 2 行" in result["warnings"][0]

    rows[0].append("Backup收货人")
    for row in rows[1:]:
        row.append("其他人")
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    response = _upload(client, "conflicting.csv", buffer.getvalue().encode())
    assert response.status_code == 422
    assert response.json()["code"] == "ORDER_HEADERS_MISMATCH"


def test_import_rejects_fractional_quantity(client: TestClient) -> None:
    text = (FIXTURES / "orders_35.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    qty_index = rows[0].index("数量（不拆盒发货，单只产品请注意数量）")
    rows[1][qty_index] = "1.5"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)

    response = _upload(client, "bad_orders.csv", buffer.getvalue().encode("utf-8"))

    assert response.status_code == 422
    assert response.json()["code"] == "ORDER_QTY_INVALID"


def test_order_template_and_sample(client: TestClient) -> None:
    template = client.get("/api/v1/orders/template")
    assert template.status_code == 200
    assert template.content[:2] == b"PK"

    sample = client.post("/api/v1/orders/sample")
    assert sample.status_code == 200
    assert sample.json()["imported"] == 64
    assert len(client.get("/api/v1/orders").json()["rows"]) == 64
