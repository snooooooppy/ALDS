from __future__ import annotations

from fastapi.testclient import TestClient


def test_preferences_default(client: TestClient) -> None:
    response = client.get("/api/v1/preferences")

    assert response.status_code == 200
    assert response.json() == {"preferences": {"hidden_order_columns": []}}


def test_preferences_roundtrip(client: TestClient) -> None:
    saved = client.put(
        "/api/v1/preferences",
        json={"hidden_order_columns": ["药物名称", "药物名称", " 药物SAP编码 "]},
    )

    assert saved.status_code == 200
    assert saved.json() == {"preferences": {"hidden_order_columns": ["药物名称", "药物SAP编码"]}}
    assert client.get("/api/v1/preferences").json() == saved.json()
