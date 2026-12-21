"""Run explicitly after building the images. Only disposable volumes receive sample data."""

import os
import subprocess
import time
from uuid import uuid4

import httpx

from . import test_full_flow


def test_docker_gateway() -> None:
    project = "alds-check-" + uuid4().hex[:12]
    origin = "http://127.0.0.1:18501"
    host = f"{project}.test"
    env = dict(os.environ, ALDS_BIND_IP="127.0.0.1", ALDS_PORT="18501", ALDS_PUBLIC_HOST=host)

    def compose(*args: str) -> None:
        subprocess.run(
            ["docker", "compose", "-f", "compose.yaml", "-p", project, *args],
            check=True,
            env=env,
        )

    def start(*services: str) -> None:
        compose("up", "-d", "--no-build", "--wait", "--wait-timeout", "90", *services)

    def ready(client: httpx.Client, app: str) -> None:
        # DNS may still cache the previous container address briefly.
        for _ in range(20):
            if client.get(f"/{app}/api/v1/health").status_code == 200:
                break
            time.sleep(0.5)
        assert client.get(f"/{app}/api/v1/health").json()["status"] == "ok"
        assert f"/{app}/assets/" in client.get(f"/{app}/").raise_for_status().text
        assert client.get(f"/{app}/api/v1/unknown").status_code == 404

    try:
        start("gateway", "commercial")
        with httpx.Client(base_url=origin, trust_env=False) as client:
            assert client.get("/").status_code == 200
            ready(client, "commercial")
            assert client.get("/clinical/").status_code == 502
            compose("stop", "commercial")
            start("clinical")
            compose("restart", "gateway")
            start("gateway")
            assert client.get("/", headers={"Host": f"{host}:18501"}).status_code == 200
            assert client.get("/", headers={"Host": "evil.test:18501"}).status_code == 400
            ready(client, "clinical")
            assert client.get("/commercial/").status_code == 502
            assert client.get("/api/v1/health").status_code == 404
            assert client.get("/clinical/master-data").status_code == 200
            redirect = client.get("/master-data?source=bookmark")
            assert redirect.headers["location"] == "/clinical/master-data?source=bookmark"
            start("commercial")
            ready(client, "commercial")
            slash = client.get("/commercial/api/v1/health/?probe=1")
            assert slash.headers["location"] == "/commercial/api/v1/health?probe=1"
            assert client.get("/commercial/api/v1/datasets").status_code == 404

        with httpx.Client(
            base_url=origin + "/clinical/", headers={"Origin": origin}, timeout=120, trust_env=False
        ) as clinical:
            token = clinical.get("/api/v1/session").raise_for_status().json()["token"]
            clinical.headers["X-ALDS-Token"] = token
            for headers in [{"Origin": "http://evil.test"}, {"X-ALDS-Token": "invalid"}]:
                assert clinical.post("/api/v1/orders/sample", headers=headers).status_code == 403
            assert clinical.post("/api/v1/shutdown").status_code == 403
            test_full_flow.test_full_execution_flow(clinical)
    finally:
        compose("down", "--volumes")
