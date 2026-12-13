from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from alds.bootstrap.runtime_paths import RuntimePaths
from alds.config.settings import Settings


def test_seeded_sample_data_can_simulate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ALDS_SKIP_SAMPLE_SEED", raising=False)
    settings = Settings(
        host="127.0.0.1",
        port=18765,
        log_level="WARNING",
        paths=RuntimePaths.resolve(tmp_path),
    )

    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        token = client.get("/api/v1/session").json()["token"]
        client.headers["X-ALDS-Token"] = token

        datasets = client.get("/api/v1/datasets").json()
        assert datasets["missing"] == []

        sample = client.post("/api/v1/orders/sample")
        assert sample.status_code == 200
        assert sample.json()["imported"] == 64

        preview = client.get("/api/v1/datasets/quotes/preview").json()
        index = preview["columns"].index("供应商编码")
        suppliers = sorted({row[index] for row in preview["rows"] if row[index]})

        response = client.post(
            "/api/v1/simulations",
            json={
                "parameters": {
                    "suppliers": suppliers,
                    "default_origin_city": "苏州",
                    "alpha": "0.80",
                }
            },
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["orders"]
        assert body["cost_summary"]["current"]
