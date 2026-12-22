"""Explicit offline HTTPS acceptance. Never install the temporary trust anchor."""

import ssl
import subprocess
from pathlib import Path

import httpx

from tests.api import test_full_flow
from tests.integration.gateway import running_gateway


def test_https_gateway(tmp_path: Path) -> None:
    tls = tmp_path / "tls"
    tls.mkdir()
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=ALDS test",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            "server.key",
            "-out",
            "fullchain.pem",
        ],
        cwd=tls,
        check=True,
        capture_output=True,
    )
    ca = tls / "ca.pem"
    ca.write_bytes((tls / "fullchain.pem").read_bytes())
    with (
        running_gateway(tls) as origin,
        httpx.Client(
            base_url=origin + "/clinical/",
            headers={"Origin": origin},
            verify=ssl.create_default_context(cafile=ca),
            timeout=180,
            trust_env=False,
        ) as clinical,
    ):
        assert clinical.get("/api/v1/session").status_code == 401
        clinical.post(
            "/api/v1/session/login", json={"username": "sample", "password": "synthetic-only"}
        ).raise_for_status()
        clinical.headers["X-ALDS-Token"] = (
            clinical.get("/api/v1/session").raise_for_status().json()["token"]
        )
        payload = {"hidden_order_columns": []}
        assert clinical.put("/api/v1/preferences", json=payload).status_code == 200
        wrong = {"Origin": origin.replace("https:", "http:")}
        assert clinical.put("/api/v1/preferences", json=payload, headers=wrong).status_code == 403
        test_full_flow.test_full_execution_flow(clinical)
        clinical.post("/api/v1/session/logout").raise_for_status()
        assert clinical.get("/api/v1/session").status_code == 401


def test_http_trial_gateway() -> None:
    with (
        running_gateway(http_trial=True) as origin,
        httpx.Client(
            base_url=origin + "/clinical/", headers={"Origin": origin}, timeout=180, trust_env=False
        ) as client,
    ):
        assert client.get("/api/v1/session").status_code == 401
        client.post(
            "/api/v1/session/login", json={"username": "sample", "password": "synthetic-only"}
        ).raise_for_status()
        client.headers["X-ALDS-Token"] = (
            client.get("/api/v1/session").raise_for_status().json()["token"]
        )
        test_full_flow.test_full_execution_flow(client)
        client.post("/api/v1/session/logout").raise_for_status()
        assert client.get("/api/v1/session").status_code == 401
