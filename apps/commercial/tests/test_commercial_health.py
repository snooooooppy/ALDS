from fastapi.testclient import TestClient

from commercial.application import create_app


def test_commercial_health_is_independent() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").json() == {"status": "ok", "service": "commercial"}
        assert client.get("/api/v1/orders").status_code == 404
