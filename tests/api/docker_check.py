"""显式验收两个版本都必须支持的临床网关契约和完整发运流程。"""

import httpx

from tests.integration.gateway import running_gateway

from . import test_full_flow


def test_docker_gateway() -> None:
    with (
        running_gateway() as origin,
        httpx.Client(
            base_url=origin + "/clinical/", headers={"Origin": origin}, timeout=180, trust_env=False
        ) as clinical,
    ):
        assert clinical.get("/api/v1/health").json()["status"] == "ok"
        assert "/clinical/assets/" in clinical.get("/master-data").raise_for_status().text
        assert clinical.get("/api/v1/unknown").status_code == 404
        token = clinical.get("/api/v1/session").raise_for_status().json()["token"]
        clinical.headers["X-ALDS-Token"] = token
        for headers in [{"Origin": "http://evil.test"}, {"X-ALDS-Token": "invalid"}]:
            assert clinical.post("/api/v1/orders/sample", headers=headers).status_code == 403
        assert clinical.post("/api/v1/shutdown").status_code == 403
        test_full_flow.test_full_execution_flow(clinical)
