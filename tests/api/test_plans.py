"""Clinical tasks, complete tickets, immutable workbook archives and crash boundaries."""

import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from threading import Barrier
from time import sleep
from urllib.parse import quote, unquote
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from alds.adapters.persistence.plans import Plans
from alds.application import dispatch
from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from alds.ops.calculator import solve
from alds.ops.maintenance import validate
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


def choose(c, path, positions, version=0):
    return (
        c.put(path + "/selection", json={"positions": positions, "version": version})
        .raise_for_status()
        .json()["version"]
    )


def test_concurrent_confirm_and_remaining(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        setup(app, a)
        batch = multiple(a)
        path = run(app, a, "one")
        view = a.get(path).raise_for_status().json()
        assert len(view["pending_orders"]) == 1
        assert view["default_positions"] == [1, 2]
        assert view["positions"] is None
        assert a.get(API + "/plans").status_code == 404
        first, second = [o["order_id"] for o in view["orders"]]
        report = API + "/reports/" + view["simulation_id"]
        assert a.post(path + "/commit").status_code == 409
        assert a.get(path + "/exports/appointment").status_code == 404
        assert commit(a, path, first).status_code == 409
        assert choose(a, path, [1]) == 1
        login(b, "alice")
        b.headers["X-ALDS-Batch"] = batch
        gate = Barrier(2)

        def send(c):
            gate.wait(5)
            return commit(c, path, first, selection_version=1).raise_for_status().json()

        with ThreadPoolExecutor(2) as pool:
            x, y = pool.map(send, [a, b])
        assert x == y and x["remaining"] == 2 and x["report_id"].startswith("RPT-")
        assert a.get(API + "/reports").json() == [x]
        assert commit(a, path, second).status_code == 409
        assert x["files"] == ["simulation", "appointment", "remaining"]
        assert "duplicate" not in x
        assert a.get(path).json()["shipment_ids"] == [first]
        assert a.get(path).json()["cost_summary"]["total"] == 1
        assert a.put(path + "/selection", json={"positions": [], "version": 1}).status_code == 409
        assert a.post(report + "/batches/remaining").status_code == 404
        assert a.post(report + "/batches/revision").status_code == 404
        files = {}
        for kind in x["files"]:
            file = a.get(report + "/" + kind).raise_for_status()
            name = unquote(file.headers["content-disposition"].split("''")[-1])
            assert name.startswith(view["batch_number"].removeprefix("ORD-") + "-")
            assert a.get(path + "/exports/" + kind).content == file.content
            files[name] = file.content
        archive = a.get(report + "/zip").raise_for_status()
        assert archive.headers["content-type"] == "application/zip"
        assert archive.content == a.get(report + "/zip").content
        with ZipFile(BytesIO(archive.content)) as zipped:
            assert {n: zipped.read(n) for n in zipped.namelist()} == files
        content = a.get(report + "/remaining").content
        sheet = load_workbook(BytesIO(content)).worksheets[0]
        assert sheet.max_column == 35
        assert [r[1:3] for r in list(sheet.values)[1:]] == [("P102", "01"), ("P103", "01")]
        again = a.post(API + "/orders/import", files={"file": ("remaining.xlsx", content)})
        assert again.raise_for_status().json()["batch_id"] != batch
        assert [r["plan_id"] for r in again.json()["orders"]] == ["P102", "P103"]
        assert a.get(report + "/remaining").content == content

        # Only request keys, never business tickets, conflict across tasks.
        assert multiple(a) != batch
        other = run(app, a, "two")
        assert view["batch_number"] != a.get(other).json()["batch_number"]
        assert choose(a, other, [1]) == 1
        assert commit(a, other, first, selection_version=1).status_code == 409
        assert commit(a, other, first, "again", selection_version=1).status_code == 200
        assert len(a.get(API + "/reports").json()) == 2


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
        validate(backup)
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
        assert a.get(report + "/zip").status_code == 500
        assert a.get(report + "/simulation").content == files["simulation"]


def test_frozen_ticket_from_submission_to_archive(tmp_path: Path):
    app = create_app(_settings(tmp_path))
    queue = app.state.calculations
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        line = dict(_order_row("P101", "01", "1"), 药物SAP编码="NEW")

        def upload():
            response = a.post(
                API + "/orders/import", files={"file": ("one.csv", _order_csv([line]))}
            )
            a.headers["X-ALDS-Batch"] = response.raise_for_status().json()["batch_id"]
            bind_version(a)

        upload()
        state = a.get(API + "/orders").json()
        temp = dict(length_mm="10", width_mm="20", height_mm="30")
        a.put(
            API + "/orders/dimensions",
            json=dict(
                revision=state["revision"],
                product_version=state["product_version"],
                action="temporary",
                sap_code="NEW",
                dimensions=temp,
            ),
        ).raise_for_status()
        bind_version(a)
        master = a.get(API + "/master").json()
        old = submit(a, "old")

        # Publish a larger product (only B2 fits), higher rates and new packing rules
        # while the original ticket is still waiting in the queue.
        data = master["data"]
        data["pv"].append(dict(data["pv"][0], sap_code="NEW", length_mm="260"))
        for rate in data["quotes"]:
            rate["unit_price"] = (
                "160.00"
                if rate["box_id"] == "B1"
                else ("210.00" if rate["supplier_id"] == "S2" else "220.00")
            )
        settings = dict(master["settings"], alpha="0.70")
        settings["rules"] = dict(settings["rules"], products={"NEW": {"rotations": ["XYZ"]}})
        a.put(
            API + "/master", json=dict(revision=master["revision"], data=data, settings=settings)
        ).raise_for_status()
        job = queue.claim("a10")
        assert job["id"] == old["id"]
        assert queue.finish(job, "succeeded", result=solve(queue, job))
        base = API + "/simulations/" + old["id"]
        initial = a.get(base).raise_for_status().json()
        ticket = initial["orders"][0]
        assert ticket["rows"][0]["temporary_dimensions"] == temp
        assert initial["parameters"]["rules"]["products"] == {}
        assert ticket["current_amount"] == "90.00"
        oid = ticket["order_id"]
        order = base + "/orders/" + quote(oid, safe="")
        draft = (
            a.post(order + "/preview", json=dict(expected_revision=0, supplier_id="S1"))
            .raise_for_status()
            .json()["order"]
        )
        token = draft["draft_id"]
        estimate = (
            a.post(base + "/shipment", json=dict(revisions={oid: 0}, draft_id=token))
            .raise_for_status()
            .json()
        )
        assert estimate["cost"]["current"] == draft["current_amount"] == "100.00"
        preview = (
            a.post(order + "/packing-jobs", params=dict(revision=0, draft_id=token))
            .raise_for_status()
            .json()
        )
        url = API + "/packing-jobs/" + preview["job_id"]
        for _ in range(300):
            if a.get(url).raise_for_status().json()["status"] == "DONE":
                break
            sleep(0.03)
        plan = a.get(url + "/plans").raise_for_status().json()[0]
        bins = a.get(url + "/plans/1/original").raise_for_status().json()
        assert plan["supplier"] == "S1" and plan["amount"] == "100.00"
        assert sorted(bins[0]["placements"][0]["oriented_size_mm"]) == [10, 20, 30]
        a.patch(order, json=dict(expected_revision=0, draft_id=token)).raise_for_status()
        archived = (
            a.post(base + "/shipment?confirm=true", json=dict(revisions={oid: 1}))
            .raise_for_status()
            .json()
        )
        assert archived["cost"] == estimate["cost"]
        report = a.get(API + "/reports/" + old["id"] + "/simulation").raise_for_status()
        book = load_workbook(BytesIO(report.content))
        assert book["成本汇总"]["B3"].value == 100
        assert any("10 × 20 × 30" in str(r[7]) for r in book["异常内容"].values)

        upload()
        new = a.get(run(app, a, "new")).raise_for_status().json()
        fresh = new["orders"][0]
        assert fresh["current_amount"] == "210.00"
        assert fresh["rows"][0]["temporary_dimensions"] is None
        assert new["parameters"]["rules"]["products"]["NEW"]["rotations"] == ["XYZ"]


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
        old = a.get(path).json()["cost_summary"]["orders"][0]["current"]
        assert choose(a, path, [1]) == 1
        response = commit(a, path, oid, "other", selection_version=1).raise_for_status()
        assert response.json()["cost"]["current"] == old
        assert len(a.get(API + "/reports").json()) == 2


def test_ticket_write_and_confirmation_races(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        setup(app, a)
        login(b, "alice")
        b.headers["X-ALDS-Batch"] = a.headers["X-ALDS-Batch"]
        first = run(app, a, "a")
        oid = a.get(first).json()["orders"][0]["order_id"]
        target = first + "/orders/" + quote(oid, safe="")
        gate = Barrier(2)

        def save(c):
            gate.wait(10)
            return c.patch(target, json={"expected_revision": 0, "supplier_id": "S1"}).status_code

        def confirm(c):
            gate.wait(10)
            path, rev = first, (1 if c is a else 0)
            return c.post(
                path + "/shipment?confirm=true", json={"revisions": {oid: rev}}
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(save, [a, b])) == [200, 409]
            assert sorted(pool.map(confirm, [a, b])) == [200, 409]
        assert len(a.get(API + "/reports").json()) == 1
        with app.state.calculations.connect() as db:
            assert db.execute("SELECT COUNT(*) FROM confirmed_ticket").fetchone()[0] == 0
            assert db.execute("SELECT COUNT(*) FROM shipment_report").fetchone()[0] == 1
            assert db.execute("SELECT COUNT(*) FROM report_file").fetchone()[0] == 2


def test_split_ticket_and_old_report_after_upgrade(tmp_path):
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
        choose(a, path, [1])
        assert (
            commit(a, path, ids[0], "partial", selection_version=1).json()["code"] == "SPLIT_TICKET"
        )
        choose(a, path, [2, 1], 1)
        a.post(
            path + "/shipment?confirm=true",
            headers={"Idempotency-Key": "both"},
            json={"revisions": dict.fromkeys(ids, 0), "selection_version": 2},
        ).raise_for_status()
        report = API + "/reports/" + path.rsplit("/", 1)[1]
        archived = a.get(report + "/simulation").raise_for_status().content
        assert a.get(report + "/remaining").status_code == 404
        multiple(a)
        next_path = run(app, a, "again")

        # Recreate the v1 reservation that only remembered the final split.
        plans = Plans(app.state.calculations.journal)
        with plans.connect(True) as db:
            db.execute("DROP TABLE confirmed_current_ticket")
            db.execute("ALTER TABLE confirmed_ticket ADD COLUMN current TEXT")
            db.execute(
                """INSERT INTO confirmed_ticket(root,original,sid,current)
                SELECT batch,'original',id,? FROM calculation_job WHERE id=?""",
                (ids[-1], path.rsplit("/", 1)[1]),
            )
            db.execute("""UPDATE shipment_report SET summary=json_set(
                json_remove(summary, '$.files','$.batch_number','$.carriers'), '$.duplicate', 1
            )""")
            db.execute("CREATE INDEX confirmed_current ON confirmed_ticket(current)")
            db.execute("UPDATE schema_meta SET value='1' WHERE key='plans'")
        plans.initialize()
        assert a.get(report + "/simulation").content == archived
        assert a.get(API + "/reports").json()[0]["files"] == ["simulation", "appointment"]
        a.post(
            next_path + "/shipment?confirm=true", json={"revisions": dict.fromkeys(ids, 0)}
        ).raise_for_status()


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
        choose(a, path, [1])
        archived = (
            commit(a, path, oid, selection_version=1).raise_for_status().json()["cost"]["orders"][0]
        )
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
        choose(a, path, [1])
        summary = commit(a, path, oid, selection_version=1).raise_for_status().json()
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


def test_empty_selection_and_unselected_draft_survive_restart(tmp_path):
    cfg = _settings(tmp_path)
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        batch = multiple(a)
        path = run(app, a, "one")
        assert choose(a, path, []) == 1
        assert (
            a.put(path + "/selection", json={"positions": [1, 1], "version": 1}).status_code == 422
        )
        first, second = [o["order_id"] for o in a.get(path).json()["orders"]]
        order = path + "/orders/" + quote(first, safe="")
        draft = (
            a.post(order + "/preview", json={"expected_revision": 0, "supplier_id": "S1"})
            .raise_for_status()
            .json()["order"]
        )
        assert (
            a.post(
                path + "/orders/" + quote(second, safe="") + "/preview",
                json={"expected_revision": 0, "supplier_id": "S1"},
            ).status_code
            == 409
        )
        assert a.post(order + "/packing-jobs?revision=0").status_code == 409
        assert a.post(
            order + "/packing-jobs", params={"revision": 0, "draft_id": draft["draft_id"]}
        ).is_success
    with TestClient(create_app(cfg), base_url=BASE) as a:
        login(a, "alice")
        a.headers["X-ALDS-Batch"] = batch
        view = a.get(path).raise_for_status().json()
        assert view["selection_version"] == 1 and view["positions"] == []
        assert view["default_positions"] == [1, 2] and view["orders"][0] == draft
        assert choose(a, path, [2], 1) == 2
        assert commit(a, path, second, selection_version=2).json()["code"] == "UNSAVED_ORDER"
        a.post(
            order + "/discard", json={"expected_revision": 0, "draft_id": draft["draft_id"]}
        ).raise_for_status()
        assert commit(a, path, second, selection_version=2).is_success


def test_fifty_tickets_ship_forty_five_with_complete_remaining_rows(tmp_path):
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE) as a:
        setup(app, a)
        rows = [_order_row(f"P{i:03}", "01", "3") for i in range(1, 51)]
        for row in rows[-3:]:
            row["药物SAP编码"] = "MISSING"
        rows.insert(0, dict(rows[45]))
        imported = a.post(API + "/orders/import", files={"file": ("fifty.csv", _order_csv(rows))})
        a.headers["X-ALDS-Batch"] = imported.raise_for_status().json()["batch_id"]
        bind_version(a)
        path = run(app, a, "fifty")
        view = a.get(path).raise_for_status().json()
        assert len(view["pending_orders"]) == 3 and len(view["default_positions"]) == 47
        included = [o for o in view["orders"] if o["plan_no"] not in {"P046", "P047"}]
        assert len(included) == 45
        choose(a, path, [o["source_order"] for o in included])
        selection = dict(revisions={o["order_id"]: 0 for o in included}, selection_version=1)
        preview = a.post(path + "/shipment", json=selection).raise_for_status().json()
        confirmed = (
            a.post(path + "/shipment?confirm=true", json=selection).raise_for_status().json()
        )
        assert preview["cost"] == confirmed["cost"]
        assert confirmed["remaining"] == 5
        assert Decimal(confirmed["cost"]["current"]) == 45 * Decimal("90.00")
        assert confirmed["carriers"] == [dict(supplier="S2", count=45, boxes=45, amount="4050.00")]
        report = API + "/reports/" + view["simulation_id"]
        remaining = load_workbook(BytesIO(a.get(report + "/remaining").content)).worksheets[0]
        assert [r[1] for r in list(remaining.values)[1:]] == [
            "P046",
            "P046",
            "P047",
            "P048",
            "P049",
            "P050",
        ]
        book = load_workbook(BytesIO(a.get(report + "/appointment").content))
        assert len(book.worksheets) == 3
        assert [r[1] for r in list(book.worksheets[0].values)[1:]] == [
            o["plan_no"] for o in included
        ]
