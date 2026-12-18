"""Verify Packvium in the packaged worker with an isolated sample database."""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen


def main() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with tempfile.TemporaryDirectory() as temp:
        cmd = [*sys.argv[1:], "--no-browser", "--port", str(port)]
        proc = subprocess.Popen(cmd, env={**os.environ, "ALDS_DATA_DIR": temp})
        headers = {"Content-Type": "application/json"}

        def call(path: str, body: dict[str, Any] | None = None) -> Any:
            req = Request(
                f"http://127.0.0.1:{port}/api/v1/" + path,
                data=None if body is None else json.dumps(body).encode(),
                headers=headers,
            )
            with urlopen(req, timeout=90) as response:
                return json.load(response)

        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("workbench exited")
                try:
                    headers["X-ALDS-Token"] = call("session")["token"]
                    break
                except OSError:
                    time.sleep(0.2)
            call("orders/sample", {})
            results = call(
                "simulations",
                {"parameters": {"suppliers": call("datasets/suppliers"), "mode": "shadow_3d"}},
            )
            order = next(
                (
                    o
                    for o in results["orders"]
                    if any(p["packing_status"] == "FEASIBLE" for p in o["proposals"])
                ),
                None,
            )
            if order is None:
                raise RuntimeError("no verified packing result")
            oid = quote(order["order_id"], safe="")
            path = f"simulations/{results['simulation_id']}/orders/{oid}"
            job = call(f"{path}/packing-jobs?revision={order['revision']}", {})
            url = f"packing-jobs/{job['job_id']}"
            for _ in range(300):
                status = call(url)
                if status["status"] != "RUNNING":
                    break
                time.sleep(0.1)
            if status["status"] != "DONE":
                raise RuntimeError(f"packing job failed or timed out: {status}")
            plan = next(p for p in call(f"{url}/plans") if p["bins"])
            detail = call(f"{url}/plans/{plan['plan_id']}/bins/{plan['bins'][0]['bin_id']}")
            if detail["engine"] != "Packvium 1.13.0" or not detail["placements"]:
                raise RuntimeError(f"expected Packvium 1.13.0 placements, got {detail['engine']}")
            call("shutdown", {})
            proc.wait(timeout=15)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


if __name__ == "__main__":
    main()
