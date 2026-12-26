from __future__ import annotations

import csv
import io
from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response
from openpyxl import Workbook

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def _upload(client: TestClient, filename: str, content: bytes) -> Response:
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


def test_import_preserves_invalid_quantity_for_review(client: TestClient) -> None:
    text = (FIXTURES / "orders_35.csv").read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    qty_index = rows[0].index("数量（不拆盒发货，单只产品请注意数量）")
    rows[1][qty_index] = "1.5"
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)

    response = _upload(client, "bad_orders.csv", buffer.getvalue().encode("utf-8"))

    draft = response.raise_for_status().json()["orders"]
    assert draft[0]["qty"] == "1.5"
    draft[1]["qty"] = ""
    draft[1]["hospital_name"] = ""
    saved = client.put("/api/v1/orders", json={"rows": draft, "revision": 1})
    assert saved.raise_for_status().json()["rows"] == draft
    assert client.get("/api/v1/orders").json()["rows"] == draft
    response = client.post("/api/v1/simulations", json={"parameters": {"suppliers": ["S1"]}})
    assert response.status_code == 422
    assert response.json()["code"] == "ORDER_INVALID"
    assert {(d["row"], d["field"]) for d in response.json()["details"]} == {
        (1, "qty"),
        (2, "qty"),
        (2, "hospital_name"),
    }


def test_order_template_and_sample(client: TestClient) -> None:
    template = client.get("/api/v1/orders/template")
    assert template.status_code == 200
    assert template.content[:2] == b"PK"

    sample = client.post("/api/v1/orders/sample")
    assert sample.status_code == 200
    assert sample.json()["imported"] == 64
    assert len(client.get("/api/v1/orders").json()["rows"]) == 64


def test_multiple_files_or_sample_upload_rejected(client: TestClient) -> None:
    payload = (FIXTURES / "orders_35.csv").read_bytes()
    files = [("file", ("orders.csv", payload, "text/csv"))] * 2
    result = client.post("/api/v1/orders/import", files=files)
    assert result.status_code == 422 and result.json()["code"] == "ONE_FILE_REQUIRED"
    assert client.get("/api/v1/orders").json()["rows"] == []
    client.post("/api/v1/orders/sample").raise_for_status()
    assert _upload(client, "orders.csv", payload).json()["code"] == "SAMPLE_ONLY"
    assert len(client.get("/api/v1/orders").json()["rows"]) == 64


def test_sheet_choice_preserves_rows_formulas_and_configuration(client: TestClient) -> None:
    book = Workbook()
    book.worksheets[0].title = "空表"
    lines = list(
        csv.reader(io.StringIO((FIXTURES / "orders_35.csv").read_text(encoding="utf-8-sig")))
    )
    sheet = book.create_sheet("发运")
    sheet.append(lines[0])
    sheet.append([])
    sheet.append(lines[1])
    sheet["C3"].value = 3
    sheet["C3"].number_format = "0000"
    sheet["J3"].value = "=1+2"
    data = io.BytesIO()
    book.save(data)
    initial = _upload(client, "订单.xlsx", data.getvalue()).raise_for_status().json()
    assert initial["sheet"] == "发运"
    assert initial["source_rows"] == [3]
    assert initial["orders"][0]["center_id"] == "0003"
    assert initial["orders"][0]["qty"] == ""
    (warning,) = initial["warnings"]
    assert "第 3 行" in warning and "发运" in warning and "数量" in warning

    other = book.create_sheet("新发运")
    other.append(lines[0])
    other.append(lines[1])
    other.append(lines[1])
    data = io.BytesIO()
    book.save(data)
    result = _upload(client, "订单.xlsx", data.getvalue())
    assert result.status_code == 422 and result.json()["code"] == "SHEET_REQUIRED"
    assert [x["value"] for x in result.json()["details"]] == ["发运", "新发运"]
    assert client.get("/api/v1/orders").json()["sheet"] == "发运"
    response = client.post(
        "/api/v1/orders/import",
        files={"file": ("订单.xlsx", data.getvalue())},
        params={"sheet": "新发运", "origin": "上海", "supplier": ["S1", "S2"]},
    )
    duplicate = response.raise_for_status().json()
    assert duplicate["imported"] == 2
    assert duplicate["orders"][0] == duplicate["orders"][1]
    current = client.get("/api/v1/orders").json()
    assert current["origin"] == "上海" and current["suppliers"] == ["S1", "S2"]
    client.put(
        "/api/v1/orders",
        json={
            "rows": current["rows"],
            "revision": current["revision"],
            "origin": "苏州",
            "suppliers": ["S1"],
        },
    ).raise_for_status()
    updated = client.get("/api/v1/orders").json()
    assert updated["sheet"] == "新发运" and updated["source_rows"] == [2, 3]
    assert updated["origin"] == "苏州" and updated["suppliers"] == ["S1"]


def test_csv_source_lines_ignore_blank_rows_and_respect_multiline_values(
    client: TestClient,
) -> None:
    rows = list(
        csv.reader(io.StringIO((FIXTURES / "orders_35.csv").read_text(encoding="utf-8-sig")))
    )
    rows[1][0] = "甲\n乙"
    output = io.StringIO()
    csv.writer(output).writerows([[], rows[0], [], rows[1], [], rows[2]])
    result = (
        _upload(client, "空行.csv", output.getvalue().encode("utf-8-sig")).raise_for_status().json()
    )
    assert result["source_rows"] == [4, 7]
    assert result["orders"][0]["submitter"] == "甲\n乙"


def test_legacy_xls_formula_keeps_its_location_and_ignores_blank_cells(client: TestClient) -> None:
    # The BIFF8 fixture has an empty second row, an uncached J3 = 1+2,
    # and literal empty cells in the optional columns.
    payload = (FIXTURES / "orders_formula_legacy.xls").read_bytes()
    result = _upload(client, "订单.xls", payload).raise_for_status().json()
    assert result["source_rows"] == [3]
    assert result["orders"][0]["qty"] == ""
    assert result["orders"][0]["center_id"] == "01"
    (warning,) = result["warnings"]
    assert "旧表发运" in warning and "第 3 行" in warning and "数量" in warning
