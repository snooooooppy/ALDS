from __future__ import annotations

import pytest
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


@pytest.mark.parametrize(
    ("content_type", "body", "field", "value"),
    [
        ("text/plain", b"unparsed", "body", None),
        ("application/octet-stream", b"\xff", "body", None),
        ("application/json", b"NaN", "body", None),
        ("application/json", b'{"invalid": [Infinity]}', "body.invalid", None),
        ("application/json", b'"\\ud800"', "body", None),
        ("application/json", b"123", "body", 123),
    ],
)
def test_invalid_preferences_keep_validation_response(
    client: TestClient, content_type: str, body: bytes, field: str, value: int | None
) -> None:
    response = client.put(
        "/api/v1/preferences",
        content=body,
        headers={"Content-Type": content_type, "X-Request-ID": "malformed-body"},
    )

    assert response.status_code == 422
    error = response.json()
    assert error["code"] == "VALIDATION_ERROR"
    assert error["request_id"] == "malformed-body"
    assert error["details"] == [{"row": None, "field": field, "value": value}]
