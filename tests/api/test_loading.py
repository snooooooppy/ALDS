"""Home page summaries and synchronous file parsing on the API worker pool."""

import asyncio
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from alds.adapters.persistence import repositories
from alds.adapters.spreadsheets.reader import Table, read_table
from alds.application import master_center, orders

from .test_datasets import PV

ORDERS = Path(__file__).resolve().parents[1] / "fixtures" / "orders_35.csv"


def test_overview_decodes_core_tables_once_and_omits_order_details(client: TestClient) -> None:
    workspace = client.app.state.workspaces.original
    with (
        patch.object(repositories, "_to_snapshot", wraps=repositories._to_snapshot) as decode,
        patch.object(workspace.orders, "rows", side_effect=AssertionError("full order copy")),
    ):
        result = client.get("/api/v1/datasets").raise_for_status().json()
    assert sorted(call.args[0].kind for call in decode.call_args_list) == ["geo", "pv", "quotes"]
    assert result["suppliers"] == client.get("/api/v1/datasets/suppliers").json()
    assert result["order_summary"] == {
        "filename": "",
        "row_count": 0,
        "ticket_count": 0,
        "revision": 0,
    }


def test_order_summary_follows_edits_and_workspace_changes(client: TestClient) -> None:
    url = "/api/v1/datasets"
    imported = client.post(
        "/api/v1/orders/import", files={"file": ("test.csv", ORDERS.read_bytes())}
    )
    rows = imported.raise_for_status().json()["orders"]
    assert client.get(url).json()["order_summary"] == {
        "filename": "test.csv",
        "row_count": 2,
        "ticket_count": 2,
        "revision": 1,
    }
    first = rows[0]
    edited = [first, dict(first, qty=2), dict(first, center_sap="01"), dict(first, center_id="1")]
    saved = client.put("/api/v1/orders", json={"rows": edited, "revision": 1}).raise_for_status()
    original = client.get(url).json()
    assert original["order_summary"] == {
        "filename": "test.csv",
        "row_count": 4,
        "ticket_count": 3,
        "revision": saved.json()["revision"],
    }
    client.post("/api/v1/orders/sample").raise_for_status()
    sample = client.get(url).json()
    assert sample["workspace_id"] != original["workspace_id"]
    assert sample["suppliers"] == client.get(url + "/suppliers").json()
    assert sample["order_summary"] == {
        "filename": "",
        "row_count": 64,
        "ticket_count": 50,
        "revision": 1,
    }
    client.delete("/api/v1/orders/sample").raise_for_status()
    assert client.get(url).json() == original


@pytest.mark.parametrize(
    ("route", "field"),
    [("orders/import", "file"), ("datasets/pv/import", "files"), ("master/pv/preview", "file")],
)
def test_upload_parsing_runs_off_the_event_loop(client: TestClient, route: str, field: str) -> None:
    def parse(data: bytes, filename: str, *, order_csv: bool = False) -> Table:
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        assert order_csv == is_order
        return read_table(data, filename, order_csv=order_csv)

    is_order = route == "orders/import"
    module = orders if is_order else master_center
    payload = ORDERS.read_bytes() if is_order else PV
    with patch.object(module, "read_table", side_effect=parse) as reader:
        client.post(f"/api/v1/{route}", files={field: ("test.csv", payload)}).raise_for_status()
        reader.assert_called_once()
