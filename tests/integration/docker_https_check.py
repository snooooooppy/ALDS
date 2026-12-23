"""Explicit offline HTTPS acceptance. Never install the temporary trust anchor."""

import ssl
import subprocess
import time
from pathlib import Path

import httpx

from tests.api import test_full_flow
from tests.api.test_simulations import _order_csv, _order_row, _seed_datasets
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
        assert client.get("/api/v1/governance").raise_for_status().json()["last_backup"]
        _seed_datasets(client)
        data = _order_csv([_order_row("P501", "01", "10")])
        imported = (
            client.post("/api/v1/orders/import", files={"file": ("a.csv", data, "text/csv")})
            .raise_for_status()
            .json()
        )
        client.headers["X-ALDS-Batch"] = imported["batch_id"]
        assert client.get("/api/v1/orders").json()["rows"][0]["plan_id"] == "P501"
        assert client.get("/api/v1/batches").json()[0]["id"] == imported["batch_id"]
        overview = client.get("/api/v1/datasets").raise_for_status().json()
        response = client.post(
            "/api/v1/calculation-jobs",
            headers={
                "X-ALDS-Master": overview["master_revision"],
                "X-ALDS-Revision": "1",
                "Idempotency-Key": "docker-http",
            },
            json={"parameters": {"suppliers": ["S1", "S2"]}},
        )
        assert response.status_code == 202, response.text
        jid = response.json()["id"]
        for _ in range(90):
            job = client.get("/api/v1/calculation-jobs/" + jid).raise_for_status().json()
            if job["status"] not in ("queued", "running"):
                break
            time.sleep(1)
        assert job["status"] == "succeeded", job
        result = client.get("/api/v1/simulations/" + jid).raise_for_status().json()
        assert result["orders"] and not result["expired"]
        assert client.get("/api/v1/plans").json()[0]["id"] == jid
        confirmed = (
            client.post(
                "/api/v1/simulations/" + jid + "/shipment?confirm=true",
                json={"revisions": {result["orders"][0]["order_id"]: 0}},
            )
            .raise_for_status()
            .json()
        )
        assert confirmed["report_id"].startswith("RPT-")
        del client.headers["X-ALDS-Batch"]
        assert client.get("/api/v1/reports").json() == [confirmed]
        for kind in ("appointment", "simulation"):
            assert (
                client.get("/api/v1/reports/" + jid + "/" + kind)
                .raise_for_status()
                .content.startswith(b"PK")
            )
        test_full_flow.test_full_execution_flow(client)
        client.post("/api/v1/session/logout").raise_for_status()
        assert client.get(origin + "/commercial/").status_code == 302
        assert client.get("/api/v1/session").status_code == 401
