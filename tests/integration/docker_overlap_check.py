"""T17. Exercise Streamlit WebSocket login/upload while clinical workers are busy."""

import subprocess
import time
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

import httpx

from tests.api.test_simulations import _order_csv, _order_row, _seed_datasets
from tests.integration.gateway import running_gateway

JOBS = "/api/v1/calculation-jobs"


def submit(client, count):
    data = _order_csv([_order_row(f"P{1000 + i}", "01", str(1 + i % 27)) for i in range(count)])
    batch = (
        client.post("/api/v1/orders/import", files={"file": ("same.csv", data, "text/csv")})
        .raise_for_status()
        .json()["batch_id"]
    )
    client.headers["X-ALDS-Batch"] = batch
    client.headers["X-ALDS-Revision"] = "1"
    client.headers["X-ALDS-Master"] = client.get("/api/v1/datasets").json()["master_revision"]
    return (
        client.post(
            JOBS,
            headers={"Idempotency-Key": str(count)},
            json={"parameters": {"suppliers": ["S1", "S2"]}},
        )
        .raise_for_status()
        .json()["id"]
    )


def wait(client, path, expected):
    for _ in range(600):
        state = client.get(path).raise_for_status().json()["status"]
        if state == expected:
            return
        assert state in ("queued", "running", "QUEUED", "RUNNING", "PENDING"), state
        time.sleep(0.25)
    raise AssertionError(path)


def test_overlap():
    password = uuid4().hex
    with (
        running_gateway(http_trial=True, commercial_password=password) as origin,
        httpx.Client(
            base_url=origin + "/clinical/", headers={"Origin": origin}, timeout=90, trust_env=False
        ) as c,
    ):
        c.post(
            "/api/v1/session/login", json={"username": "sample", "password": "synthetic-only"}
        ).raise_for_status()
        c.headers["X-ALDS-Token"] = c.get("/api/v1/session").raise_for_status().json()["token"]
        _seed_datasets(c)
        short = submit(c, 1)
        wait(c, JOBS + "/" + short, "succeeded")
        path = "/api/v1/simulations/" + short
        oid = c.get(path).raise_for_status().json()["orders"][0]["order_id"]
        original = c.headers["X-ALDS-Batch"]
        script = Path(__file__).with_name("commercial_upload.mjs")
        with subprocess.Popen(
            ["node", str(script)], stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True
        ) as browser:
            try:
                assert browser.stdout and browser.stdout.readline().strip() == "ready"
                job = JOBS + "/" + submit(c, 300)
                wait(c, job, "running")
                assert browser.stdin
                browser.stdin.write(password + "\n")
                browser.stdin.close()
                c.headers["X-ALDS-Batch"] = original
                preview = (
                    c.post(path + "/orders/" + quote(oid, safe="") + "/packing-jobs?revision=0")
                    .raise_for_status()
                    .json()
                )
                assert httpx.get(origin, trust_env=False).status_code == 200
                wait(c, "/api/v1/packing-jobs/" + preview["job_id"], "DONE")
                assert browser.wait(timeout=60) == 0
                assert c.get(job).raise_for_status().json()["status"] == "running"
                wait(c, job, "succeeded")
            finally:
                if browser.poll() is None:
                    browser.terminate()


def test_five_contexts():
    with (
        running_gateway(http_trial=True, five_users=True) as origin,
        httpx.Client(
            base_url=origin + "/clinical/", headers={"Origin": origin}, timeout=90, trust_env=False
        ) as c,
    ):
        c.post(
            "/api/v1/session/login", json={"username": "sample", "password": "synthetic-only"}
        ).raise_for_status()
        c.headers["X-ALDS-Token"] = c.get("/api/v1/session").raise_for_status().json()["token"]
        _seed_datasets(c)
        rows = _order_csv([_order_row(f"P{i}", "01", "10") for i in (101, 102)])
        subprocess.run(
            ["node", str(Path(__file__).with_name("personal_browser.mjs"))],
            input=rows,
            check=True,
            timeout=360,
        )
