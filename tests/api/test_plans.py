"""Clinical plans, ticket lineage, immutable two-workbook archive and crash boundaries."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from alds.adapters.persistence.plans import Plans
from alds.application import dispatch
from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from alds.ops.calculator import solve
from tests.api.test_calculations import API, BASE, PASSWORD, bind_version, login, setup, submit
from tests.api.test_security import _settings
from tests.api.test_simulations import _order_csv, _order_row


@pytest.fixture(autouse=True)
def personal(monkeypatch):
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")


def multiple(c):
    rows = [_order_row(f"P{i}", "01", "10") for i in [101, 102, 103]]
    rows[-1]["药物SAP编码"] = "MISSING"
    r = c.post(API + "/orders/import", files={"file": ("rows.csv", _order_csv(rows), "text/csv")})
    c.headers["X-ALDS-Batch"] = r.raise_for_status().json()["batch_id"]
    bind_version(c)
    return c.headers["X-ALDS-Batch"]


def run(app, c, key):
    sid = submit(c, key)["id"]
    q = app.state.calculations
    job = q.claim("p4")
    assert job["id"] == sid
    assert q.finish(job, "succeeded", result=solve(q, job))
    return API + "/simulations/" + sid


def commit(c, path, oid, key="confirm", **kwargs):
    return c.post(
        path + "/shipment?confirm=true",
        headers={"Idempotency-Key": key},
        json={"revisions": {oid: 0}, **kwargs},
    )


def test_concurrent_confirm_and_remaining(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        setup(app, a)
        batch = multiple(a)
        path = run(app, a, "one")
        other = run(app, a, "two")
        view = a.get(path).raise_for_status().json()
        assert len(view["pending_orders"]) == 1
        assert view["plan_number"] != a.get(other).json()["plan_number"]
        first, second = [o["order_id"] for o in view["orders"]]
        report = API + "/reports/" + view["simulation_id"]
        assert a.post(path + "/commit").status_code == 409
        assert a.get(path + "/exports/appointment").status_code == 404
        login(b, "alice")
        b.headers["X-ALDS-Batch"] = batch
        gate = Barrier(2)

        def send(c):
            gate.wait(5)
            return commit(c, path, first).raise_for_status().json()

        with ThreadPoolExecutor(2) as pool:
            x, y = pool.map(send, [a, b])
        assert x == y and x["remaining"] == 2 and x["report_id"].startswith("RPT-")
        assert a.get(API + "/reports").json() == [x]
        assert commit(a, path, second).status_code == 409
        assert commit(a, other, second).status_code == 409
        assert commit(a, other, first, "second").json()["code"] == "TICKET_CONFIRMED"
        conflict = a.post(other + "/shipment", json={"revisions": {first: 0, second: 0}})
        assert conflict.status_code == 409
        assert conflict.json()["details"] == [{"field": "order_id", "row": None, "value": first}]
        a.post(other + "/shipment", json={"revisions": {second: 0}}).raise_for_status()
        assert (
            a.get(path + "/exports/appointment").content == a.get(report + "/appointment").content
        )
        assert len(a.get(API + "/batches").json()) == 2
        url = report + "/batches/remaining"
        with ThreadPoolExecutor(2) as pool:
            p, q = pool.map(lambda c: c.post(url).raise_for_status().json()["batch_id"], [a, b])
        assert p == q
        a.headers["X-ALDS-Batch"] = p
        assert [r["plan_id"] for r in a.get(API + "/orders").json()["rows"]] == ["P102", "P103"]
        bind_version(a)
        remaining = run(app, a, "left")
        assert commit(a, remaining, second, "left").status_code == 200
        assert commit(b, other, second, "sibling").status_code == 409
        revision = a.post(report + "/batches/revision").raise_for_status().json()["batch_id"]
        a.headers["X-ALDS-Batch"] = revision
        assert [r["plan_id"] for r in a.get(API + "/orders").json()["rows"]] == ["P101"]
        bind_version(a)
        revised = run(app, a, "rev")
        assert commit(a, revised, first, "rev").json()["code"] == "POSSIBLE_DUPLICATE"
        assert commit(a, revised, first, "rev", acknowledge_duplicate=True).status_code == 200


def test_adjustments_restart_backup_and_ownership(tmp_path: Path):
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        app.state.accounts.manage("create", "bob", PASSWORD)
        batch = multiple(a)
        path = run(app, a, "one")
        view = a.get(path).json()
        oid = view["orders"][0]["order_id"]
        order = path + "/orders/" + quote(oid, safe="")
        assert a.put(path + "/selection", json={"positions": [1], "version": 0}).json() == {
            "version": 1
        }
        assert a.put(path + "/selection", json={"positions": [2], "version": 0}).status_code == 409
        draft = (
            a.post(order + "/preview", json={"supplier_id": "S1", "expected_revision": 0})
            .raise_for_status()
            .json()["order"]
        )
        assert commit(a, path, oid, selection_version=1).status_code == 409
    with TestClient(create_app(cfg), base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        loaded = a.get(path).raise_for_status().json()
        assert loaded["orders"][0] == draft and loaded["positions"] == [1]
        saved = (
            a.patch(order, json={"expected_revision": 0, "draft_id": draft["draft_id"]})
            .raise_for_status()
            .json()["order"]
        )
        assert saved["revision"] == 1
        assert a.patch(order, json={"expected_revision": 0, "supplier_id": "S2"}).status_code == 409
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        assert a.get(path).json()["orders"][0] == saved
        reset = (
            a.post(order + "/recalculate?confirm_reset=true&revision=1").raise_for_status().json()
        )
        assert reset["order"]["selected_supplier_id"] == view["orders"][0]["selected_supplier_id"]
        assert commit(a, path, oid).status_code == 409
        response = (
            a.post(
                path + "/shipment?confirm=true",
                json={"revisions": {oid: 2}, "selection_version": 1},
            )
            .raise_for_status()
            .json()
        )
        report = API + "/reports/" + response["simulation_id"]
        files = {
            k: a.get(report + "/" + k).raise_for_status().content
            for k in ("simulation", "appointment")
        }
        backup = backup_database(app.state.database.path, tmp_path / "backup")
    restored = _settings(tmp_path / "restored")
    restore_database(backup, restored.paths.database_path)
    app = create_app(restored)
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        login(a, "alice")
        login(b, "bob")
        assert b.get(API + "/reports").json() == []
        assert b.post(report + "/batches/remaining").status_code == 404
        assert a.get(API + "/reports").json() == [response]
        for k, content in files.items():
            assert content.startswith(b"PK")
            assert a.get(report + "/" + k).content == content
            assert b.get(report + "/" + k).status_code == 404
        a.headers["X-ALDS-Batch"] = batch
        assert a.get(path).json()["committed"]
        assert a.patch(order, json={"supplier_id": "S1", "expected_revision": 2}).status_code == 409
        with app.state.calculations.connect(True) as db:
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            db.execute("UPDATE report_file SET content=x'00' WHERE kind='appointment'")
        assert a.get(report + "/appointment").status_code == 500


def test_archive_faults_and_late_price_change(tmp_path, monkeypatch):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE, raise_server_exceptions=False) as a:
        setup(app, a)
        path = run(app, a, "test")
        oid = a.get(path).json()["orders"][0]["order_id"]

        def fail(*args, **kwargs):
            raise OSError("synthetic")

        with monkeypatch.context() as m:
            m.setattr(dispatch, "build_appointment_workbook", fail)
            assert commit(a, path, oid).status_code == 500
        q = app.state.calculations
        with q.connect(True) as db:
            db.execute("""CREATE TRIGGER fail_second BEFORE INSERT ON report_file
                WHEN NEW.kind='appointment' BEGIN SELECT RAISE(ABORT,'synthetic'); END""")
        assert commit(a, path, oid).status_code == 500
        with q.connect(True) as db:
            for table in ("shipment_request", "shipment_report", "confirmed_ticket", "report_file"):
                assert not db.execute("SELECT 1 FROM " + table).fetchone()
            db.execute("DROP TRIGGER fail_second")
        assert commit(a, path, oid).status_code == 200
        multiple(a)
        path = run(app, a, "late")
        original = dispatch.build_appointment_workbook

        def change(*args, **kwargs):
            content = original(*args, **kwargs)
            state = a.get(API + "/master").json()
            state["data"]["quotes"][0]["unit_price"] = "144.00"
            a.put(
                API + "/master", json={"revision": state["revision"], "data": state["data"]}
            ).raise_for_status()
            return content

        monkeypatch.setattr(dispatch, "build_appointment_workbook", change)
        assert commit(a, path, oid, "other", acknowledge_duplicate=True).status_code == 409
        assert len(a.get(API + "/reports").json()) == 1


def test_ticket_write_and_sibling_races(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        setup(app, a)
        login(b, "alice")
        b.headers["X-ALDS-Batch"] = a.headers["X-ALDS-Batch"]
        first = run(app, a, "a")
        second = run(app, a, "b")
        assert [p["id"] for p in a.get(API + "/plans").json()] == [
            second.split("/")[-1],
            first.split("/")[-1],
        ]
        oid = a.get(first).json()["orders"][0]["order_id"]
        target = first + "/orders/" + quote(oid, safe="")
        gate = Barrier(2)

        def save(c):
            gate.wait(10)
            return c.patch(target, json={"expected_revision": 0, "supplier_id": "S1"}).status_code

        def confirm(c):
            gate.wait(10)
            path, rev = (first, 1) if c is a else (second, 0)
            return c.post(
                path + "/shipment?confirm=true", json={"revisions": {oid: rev}}
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(save, [a, b])) == [200, 409]
            assert sorted(pool.map(confirm, [a, b])) == [200, 409]
        assert len(a.get(API + "/reports").json()) == 1
        with app.state.calculations.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM confirmed_ticket").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM report_file").fetchone()[0] == 2


def test_split_ticket_duplicate_after_upgrade(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        rows = [_order_row("P101", "01", qty) for qty in ("10", "11")]
        imported = a.post(
            API + "/orders/import", files={"file": ("split.csv", _order_csv(rows), "text/csv")}
        )
        a.headers["X-ALDS-Batch"] = imported.raise_for_status().json()["batch_id"]
        current = a.get(API + "/orders").json()["rows"]
        current[1]["plan_id"] = "P102"
        a.put(API + "/orders", json={"rows": current, "revision": 1}).raise_for_status()
        bind_version(a)
        path = run(app, a, "split")
        ids = [o["order_id"] for o in a.get(path).json()["orders"]]
        assert len(ids) == 2
        assert commit(a, path, ids[0], "partial").json()["code"] == "SPLIT_TICKET"
        a.post(
            path + "/shipment?confirm=true",
            headers={"Idempotency-Key": "both"},
            json={"revisions": dict.fromkeys(ids, 0)},
        ).raise_for_status()
        multiple(a)
        next_path = run(app, a, "again")
        for oid in ids:
            assert commit(a, next_path, oid).json()["code"] == "POSSIBLE_DUPLICATE"

        # Recreate the v1 reservation that only remembered the final split.
        plans = Plans(app.state.calculations.journal)
        with plans.connect(True) as db:
            db.execute("DROP TABLE confirmed_current_ticket")
            db.execute("ALTER TABLE confirmed_ticket ADD COLUMN current TEXT")
            db.execute("UPDATE confirmed_ticket SET current=?", (ids[-1],))
            db.execute("CREATE INDEX confirmed_current ON confirmed_ticket(current)")
            db.execute("UPDATE schema_meta SET value='1' WHERE key='plans'")
        plans.initialize()
        for oid in ids:
            assert commit(a, next_path, oid).json()["code"] == "POSSIBLE_DUPLICATE"


def test_legacy_quotes_reopen_and_confirm_across_restart(tmp_path):
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        batch = multiple(a)
        sid = submit(a, "legacy")["id"]
        queue = app.state.calculations
        job = queue.claim("legacy")
        data = json.loads(solve(queue, job))
        for comparison in data["result"]["comparisons"]:
            comparison.pop("independent_quotes")
            for offer in comparison["quotes"]:
                if offer["supplier_id"] != comparison["selected_supplier"]:
                    offer.update(amount=None, reason="旧版缺少同箱型报价")
        assert queue.finish(job, "succeeded", result=json.dumps(data))
        path = API + "/simulations/" + sid
        view = a.get(path).raise_for_status().json()
        oid = view["orders"][0]["order_id"]
        order = path + "/orders/" + quote(oid, safe="")
        a.post(
            order + "/preview?persist=false", json={"supplier_id": "S1", "expected_revision": 0}
        ).raise_for_status()
        assert a.get(path).json()["orders"] == view["orders"]
        archived = commit(a, path, oid).raise_for_status().json()["cost"]["orders"][0]
        assert archived["pool_difference"] is not None
    with TestClient(create_app(cfg), base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        restored = a.get(path).raise_for_status().json()
        assert restored["committed"]
        assert restored["cost_summary"]["orders"][0] == archived


def test_missing_report_totals_use_only_frozen_selected_orders(tmp_path):
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        batch = multiple(a)
        path = run(app, a, "old")
        view = a.get(path).raise_for_status().json()
        oid = view["orders"][0]["order_id"]
        summary = commit(a, path, oid).raise_for_status().json()
        expected = summary["cost"]["pool_difference"]
        assert expected is not None
        summary["cost"].update(pool_difference=None, pool_count=0, pool_alternative=None)
        frozen = summary["cost"]["orders"][0]
        frozen.update(pool_difference=None, pool_alternative=None)
        for offer in frozen["quotes"]:
            if offer["supplier_id"] in frozen["pool_alternative_suppliers"]:
                offer.update(amount=None, reason="旧版缺少同箱型报价")
        frozen["pool_alternative_suppliers"] = []
        with app.state.calculations.connect(True) as db:
            sid = view["simulation_id"]
            job = json.loads(
                db.execute("SELECT result FROM calculation_job WHERE id=?", (sid,)).fetchone()[0]
            )
            for comparison in job["result"]["comparisons"]:
                comparison.pop("independent_quotes", None)
                if comparison["order_id"] == oid:
                    comparison["quotes"] = frozen["quotes"]
            db.execute("UPDATE calculation_job SET result=? WHERE id=?", (json.dumps(job), sid))
            db.execute(
                "UPDATE shipment_report SET summary=? WHERE sid=?",
                (json.dumps(summary), view["simulation_id"]),
            )
    with TestClient(create_app(cfg), base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        reopened = a.get(path).raise_for_status().json()
        assert reopened["cost_summary"]["orders"][0]["pool_difference"] == expected
        restored = (
            a.post(path + "/shipment", json={"revisions": {oid: 0}}).raise_for_status().json()
        )
        assert restored["cost"]["pool_difference"] == expected
        assert restored["order_ids"] == [oid]
