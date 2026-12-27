"""Replay synthetic personal jobs in a temporary database, including backup and restore.

Run with uv run --frozen python -m scripts.benchmark_personal dist/replay.
The first observation per case is a warm-up. Times are in seconds.
"""

import argparse
import csv
import json
import os
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import median
from unittest.mock import patch

from fastapi.testclient import TestClient

from alds.application.samples import sample_path
from alds.application.simulation_engine import order_id
from alds.bootstrap.application import create_app
from alds.ops.backup import restore_database
from alds.ops.maintenance import ZONE, daily, verify
from tests.api.support import local_settings
from tests.api.test_calculations import URL
from tests.api.test_personal_workspaces import API, BASE, PASSWORD, bind_version, login
from tests.api.test_simulations import _order_csv

QUANTITY = "数量（不拆盒发货，单只产品请注意数量）"


def samples(extended=False):
    def read(name):
        with sample_path(name + ".csv").open(encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    data = {k: ("sample.csv", read(k)) for k in ("pv", "geo", "quotes")}
    if extended:
        products = data["pv"][1]
        products.extend(
            dict(products[1], sap_code=f"SKU-{i}", name=f"合成品{i}", length_mm=str(30 + i))
            for i in range(100)
        )
    from alds.domain.master import TEMPERATURES, default_zone

    for row in data["geo"][1]:
        row["enabled"] = "1"
    return data, [default_zone(t, i) for i, t in enumerate(TEMPERATURES, 1)], {"alpha": "0.80"}


def rows(n):
    with sample_path("orders_50.csv").open(encoding="utf-8-sig") as f:
        src = list(csv.DictReader(f))
    if n == 50:
        return src
    if n in ("products", "mixed"):
        rows = []
        for i in range(100 if n == "products" else 300):
            first = {**src[0], "方案编号": f"B{i:04d}", QUANTITY: str(i % 8 + 1)}
            if n == "products":
                first.update(药物SAP编码=f"SKU-{i}", 药物名称=f"合成品{i}")
            else:
                rows.append(
                    {
                        **first,
                        "药物SAP编码": "CN05-IBI363005" if i % 10 else "MISSING",
                        "运输温区": "15-25℃",
                        "药物名称": "合成品",
                    }
                )
            rows.append(first)
        return rows
    out = []
    for i in range(n // 50):
        for j, r in enumerate(src):
            row = {
                **r,
                "方案编号": f"V{i}-" + r["方案编号"],
                QUANTITY: str(1 + (int(r[QUANTITY]) + 7 * i + j) % 24),
            }
            out.append(row)
    return out


def replay(app, c, p, n, output, cfg):
    data = _order_csv(rows(n))
    durations = []
    owner = int(c.get(API + "/session").raise_for_status().headers["X-ALDS-User-ID"])
    for i in range(6):
        # Successful tasks stay locked. Prepare an independent batch outside the timed section.
        c.headers["X-ALDS-Batch"] = (
            c.post(API + "/orders/import", files={"file": ("batch.csv", data, "text/csv")})
            .raise_for_status()
            .json()["batch_id"]
        )
        bind_version(c)
        suppliers = c.get(API + "/datasets").raise_for_status().json()["suppliers"]
        t = time.time()
        jid = (
            c.post(
                URL,
                headers={"Idempotency-Key": f"{n}-{i}"},
                json=dict(parameters=dict(suppliers=suppliers, default_origin_city="苏州")),
            )
            .raise_for_status()
            .json()["id"]
        )
        ack = time.time()
        deadline = time.monotonic() + 960
        while time.monotonic() < deadline and p.poll() is None:
            job = app.state.calculations.get(owner, jid)
            if job["status"] not in ["running", "queued"]:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError(f"worker unavailable or timed out: {jid}")
        assert job["status"] == "succeeded", job
        path = API + "/simulations/" + jid
        result = c.get(path).raise_for_status().json()
        cost = result["cost_summary"]
        observation = dict(
            n=n,
            i=i,
            ack=ack - t,
            queue=job["started"] - t,
            solve=job["finished"] - job["started"],
            total=job["finished"] - t,
            read=time.time() - job["finished"],
            covered=cost["covered"],
            amount=cost["current"],
            db_bytes=sum(f.stat().st_size for f in cfg.paths.data_dir.glob("alds.db*")),
        )
        print(json.dumps(observation), flush=True)
        if i:
            durations.append(observation["total"])
        expected = {"mixed": 270, "products": 100}.get(n, n)
        assert cost["covered"] == expected
        if n == "mixed":
            assert len(result["pending_orders"]) == 30
        if n in (50, 300):
            assert cost["current"] == {50: "19782.96", 300: "127861.98"}[n]
        (output / f"{n}-{i}.json").write_text(json.dumps(result, ensure_ascii=False))
        if n == 100 and i == 5:
            selected = result["orders"][:70]
            version = (
                c.put(
                    path + "/selection",
                    json={
                        "positions": [o["source_order"] for o in selected],
                        "version": result["selection_version"],
                    },
                )
                .raise_for_status()
                .json()["version"]
            )
            answer = (
                c.post(
                    path + "/shipment?confirm=true",
                    headers={"Idempotency-Key": "confirm"},
                    json={
                        "revisions": {o["order_id"]: o["revision"] for o in selected},
                        "selection_version": version,
                    },
                )
                .raise_for_status()
                .json()
            )
            assert answer["remaining"] == 30, answer["remaining"]
            url = API + "/reports/" + jid + "/remaining"
            remaining = c.get(url).raise_for_status().content
            imported = (
                c.post(API + "/orders/import", files={"file": ("remaining.xlsx", remaining)})
                .raise_for_status()
                .json()
            )
            assert imported["batch_id"] != c.headers["X-ALDS-Batch"]
            assert {order_id(r) for r in imported["orders"]} == {
                o["order_id"] for o in result["orders"][70:]
            }
            assert c.get(url).raise_for_status().content == remaining
            print("70+30 OK")
    print(n, "median", median(durations))


def bench(tmp, output, extended):
    os.environ.update(
        ALDS_SERVER="1",
        ALDS_REQUIRE_LOGIN="1",
        ALDS_PUBLIC_SCHEME="https",
        ALDS_PUBLIC_HOST="192.0.2.10",
        ALDS_DATA_DIR=tmp,
    )
    cfg = local_settings(Path(tmp))
    with patch("alds.application.initial_data._read_initial_datasets", lambda: samples(extended)):
        app = create_app(cfg)
    app.state.accounts.manage("create", "alice", PASSWORD, maintain=True, admin=True)
    p = subprocess.Popen([sys.executable, "-m", "alds.ops.calculator"])
    try:
        with TestClient(app, base_url=BASE) as c:
            login(c, "alice")
            for n in ["products", "mixed"] if extended else [50, 300, 100]:
                replay(app, c, p, n, output, cfg)
            t = time.time()
            daily(cfg.paths, datetime.now(ZONE))
            b = next((cfg.paths.backup_dir / "daily").iterdir())
            print("backup", time.time() - t, (b / "alds.db").stat().st_size)
            t = time.time()
            verify(b)
            restored = restore_database(b / "alds.db", Path(tmp) / "restored" / "alds.db")
            print("restore", time.time() - t)
            with closing(sqlite3.connect(restored)) as db:
                assert db.execute("SELECT count(*) FROM clinical_session").fetchone() == (0,)
                assert db.execute(
                    "SELECT count(*) FROM calculation_job WHERE status='succeeded'"
                ).fetchone() == (12 if extended else 18,)
                files = [
                    kind for (kind,) in db.execute("SELECT kind FROM report_file ORDER BY kind")
                ]
                assert files == ([] if extended else ["appointment", "remaining", "simulation"])
    finally:
        p.terminate()
        p.wait(timeout=15)
        print(
            "RSS",
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--extended", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp:
        bench(tmp, args.output, args.extended)
