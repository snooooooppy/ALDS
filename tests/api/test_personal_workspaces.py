import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from alds.adapters.persistence.accounts import SESSION_COOKIE, Accounts
from alds.application import simulations
from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from alds.ops.calculator import solve
from tests.api.test_security import _settings
from tests.api.test_simulations import _order_csv, _order_row, _seed_datasets

BASE = "https://192.0.2.10:8501"
API = "/api/v1"
PASSWORD = "synthetic-only"


def login(client: TestClient, name: str) -> None:
    client.headers["Origin"] = BASE
    response = client.post(API + "/session/login", json={"username": name, "password": PASSWORD})
    assert response.status_code == 204, response.text
    cookie = response.headers["set-cookie"]
    assert all(part in cookie for part in ("Secure", "HttpOnly", "Path=/;", "SameSite=strict"))
    # TestClient bypasses the gateway's /clinical/ rewrite.
    token = response.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, token)
    client.headers["X-ALDS-Token"] = client.get(API + "/session").raise_for_status().json()["token"]


def upload(client: TestClient, plan: str) -> None:
    data = _order_csv([_order_row(plan, "01", "10")])
    imported = client.post(
        API + "/orders/import", files={"file": ("same.csv", data, "text/csv")}
    ).raise_for_status()
    client.headers["X-ALDS-Batch"] = imported.json()["batch_id"]
    bind_version(client)


def bind_version(client: TestClient) -> None:
    overview = client.get(API + "/datasets").raise_for_status().json()
    client.headers["X-ALDS-Master"] = overview["master_revision"]
    client.headers["X-ALDS-Revision"] = str(overview["order_summary"]["revision"])


def test_personal_workspaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    with pytest.raises(ValueError, match="HTTPS"):
        create_app(_settings(tmp_path))
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    app = create_app(_settings(tmp_path))
    accounts = app.state.accounts
    accounts.manage("create", "alice", PASSWORD, maintain=True)
    accounts.manage("create", "bob", PASSWORD)
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        assert a.get(API + "/orders").status_code == 401
        assert a.post(API + "/session/login", json={}).status_code == 403
        login(a, "alice")
        login(b, "bob")
        _seed_datasets(a)
        assert b.get(API + "/master").status_code == 403
        assert b.post(API + "/master/quotes/preview").status_code == 403
        assert b.get(API + "/datasets/quotes/export").status_code == 403
        assert b.delete(API + "/datasets/quotes").status_code == 403
        assert b.get(API + "/master/logs").status_code == 403
        assert b.put(API + "/master", json={}).status_code == 403
        publish = {"action": "publish", "sap_code": "SAP1", "revision": 1, "product_version": 0}
        assert b.put(API + "/orders/dimensions", json=publish).status_code == 403
        assert (
            b.post(
                API + "/orders/sample", headers={"X-ALDS-Token": a.headers["X-ALDS-Token"]}
            ).status_code
            == 403
        )
        a.put(API + "/preferences", json={"hidden_order_columns": ["plan_id"]}).raise_for_status()
        assert not b.get(API + "/preferences").json()["preferences"]["hidden_order_columns"]
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(upload, [a, b], ["P101", "P102"]))
        for client, plan in [(a, "P101"), (b, "P102")]:
            assert client.get(API + "/orders").json()["rows"][0]["plan_id"] == plan
        queue = app.state.calculations

        def run_request(key: str) -> dict:
            response = b.post(
                API + "/calculation-jobs",
                headers={"Idempotency-Key": key},
                json={"parameters": {"suppliers": ["S1", "S2"]}},
            )
            assert response.status_code == 202, response.text
            job = queue.claim("test")
            assert job["id"] == response.json()["id"]
            return job

        def run_result(key: str) -> dict:
            job = run_request(key)
            assert queue.finish(job, "succeeded", result=solve(queue, job))
            return b.get(API + "/simulations/" + job["id"]).raise_for_status().json()

        saved = run_result("first")
        archived = saved["simulation_id"]
        b.post(
            API + "/simulations/" + archived + "/shipment?confirm=true",
            json={"revisions": {saved["orders"][0]["order_id"]: 0}},
        ).raise_for_status()
        report = API + "/reports/" + archived + "/simulation"
        before = b.get(report).raise_for_status().content
        assert a.get(report).status_code == 404
        upload(b, "P102")
        sim = run_result("second")
        path = API + "/simulations/" + sim["simulation_id"]
        order = path + "/orders/" + quote(sim["orders"][0]["order_id"], safe="")
        job = (
            API
            + "/packing-jobs/"
            + b.post(order + "/packing-jobs?revision=0").raise_for_status().json()["job_id"]
        )
        assert a.get(job).status_code == 404
        assert a.delete(job).status_code == 404
        assert (
            a.post(
                order + "/preview", json={"expected_revision": 0, "supplier_id": "S1"}
            ).status_code
            == 404
        )
        assert a.get(API + "/reports").json() == []
        assert a.get(API + "/reports/" + sim["simulation_id"] + "/simulation").status_code == 404
        assert a.get(path).status_code == 404
        assert a.get(path + "/exports/simulation").status_code == 404
        assert a.post(path + "/commit").status_code == 404
        a.post(API + "/orders/sample").raise_for_status()
        assert not b.get(API + "/datasets").json()["sample_mode"]
        assert b.get(path).status_code == 200
        assert b.get(job).status_code == 200
        b.delete(job).raise_for_status()
        draft = (
            b.post(order + "/preview", json={"expected_revision": 0, "supplier_id": "S1"})
            .raise_for_status()
            .json()["order"]["draft_id"]
        )
        a.delete(API + "/orders/sample").raise_for_status()
        assert a.get(API + "/orders").json()["rows"][0]["plan_id"] == "P101"
        b.patch(order, json={"expected_revision": 0, "draft_id": draft}).raise_for_status()
        assert b.get(report).raise_for_status().content == before
        master = a.get(API + "/master").json()
        master["data"]["pv"][0]["name"] = "修改后"
        a.put(
            API + "/master", json={"data": master["data"], "revision": master["revision"]}
        ).raise_for_status()
        assert not b.get(path).raise_for_status().json()["expired"]
        with pytest.raises(ValueError, match="管理员"):
            accounts.manage("disable", "admin")
        a.post(API + "/session/logout").raise_for_status()
        assert a.get(API + "/session").status_code == 401
        a.headers.pop("X-ALDS-Token")
        login(a, "bob")
        backup = backup_database(accounts.path, tmp_path / "snapshots")
        restored = Accounts(restore_database(backup, tmp_path / "restored.db"))
        assert restored.resolve(b.cookies[SESSION_COOKIE]) is None
        bind_version(b)
        original = simulations.run_scope

        def disable_during_solve(*args, **kwargs):
            answer = original(*args, **kwargs)
            accounts.manage("disable", "bob")
            return answer

        monkeypatch.setattr(simulations, "run_scope", disable_during_solve)
        upload(b, "P102")
        job = run_request("disable")
        assert not queue.finish(job, "succeeded", result=solve(queue, job))
        assert queue.get(job["owner"], job["id"])["status"] == "cancelled"
        with closing(accounts.connect()) as db:
            assert db.execute(
                "SELECT action FROM clinical_account_event ORDER BY id"
            ).fetchall() == [("bootstrap",), ("create",), ("create",), ("disable",)]
        for client in (a, b):
            assert client.get(path).status_code == 401
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "0")
    with pytest.raises(RuntimeError, match="共享模式"):
        create_app(_settings(tmp_path))


def test_http_trial_transition(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "http-test")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "http")
    cfg = _settings(tmp_path)
    with pytest.raises(ValueError, match="内网"):
        create_app(cfg)
    host = "10.20.30.40"
    monkeypatch.setenv("ALDS_PUBLIC_HOST", host)
    origin = f"http://{host}:8501"
    app = create_app(cfg)
    store = app.state.accounts
    data = {"username": "sample", "password": PASSWORD}
    url = API + "/session/login"
    with TestClient(app, base_url=origin, headers={"Origin": origin}) as client:
        assert client.post(API + "/session/register", json=data).status_code == 201
        assert (
            client.post(url, json=data, headers={"Origin": "https://" + host + ":8501"}).status_code
            == 403
        )
        assert client.post(url, json={**data, "remember": True}).status_code == 400
        response = client.post(url, json=data)
        assert response.status_code == 204
        cookie = response.headers["set-cookie"]
        assert "Secure" not in cookie and "Max-Age" not in cookie
        assert "HttpOnly" in cookie and "SameSite=strict" in cookie
        token = response.cookies[store.cookie]
        assert store.resolve(token)
        with closing(store.connect()) as db:
            assert (
                8 * 3600 - 60
                < db.execute("SELECT expires-unixepoch() FROM clinical_session").fetchone()[0]
                <= 8 * 3600
            )
        with monkeypatch.context() as clock:
            now = time.time()
            clock.setattr(time, "time", lambda: now + 3601)
            assert store.resolve(token)
            clock.setattr(time, "time", lambda: now + 8 * 3600)
            assert store.resolve(token) is None
        client.cookies.clear()
        client.cookies.set(store.cookie, token)
        assert client.get(API + "/session").is_success
        assert client.post(API + "/orders/sample").status_code == 403
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    secure = create_app(cfg)
    with TestClient(
        secure,
        base_url="https://" + host + ":8501",
        headers={"Origin": "https://" + host + ":8501"},
    ) as client:
        assert not secure.state.accounts.resolve(token)
        assert client.post(url, json=data).status_code == 401
        secure.state.accounts.manage("reset", "sample", "replacement-only")
        assert client.post(url, json={**data, "password": "replacement-only"}).status_code == 204
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "http")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "http-test")
    with pytest.raises(RuntimeError, match="降级"):
        create_app(cfg)


def test_upgrade_retry_and_preferences(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = _settings(tmp_path)
    with TestClient(create_app(cfg), base_url="http://127.0.0.1") as client:
        token = client.get(API + "/session").json()["token"]
        client.put(
            API + "/preferences",
            json={"hidden_order_columns": ["plan_id"]},
            headers={"X-ALDS-Token": token},
        ).raise_for_status()
    store = Accounts(cfg.paths.database_path)
    with closing(store.connect()) as db, db:
        db.execute(
            "CREATE TRIGGER fail_version BEFORE INSERT ON schema_meta "
            "WHEN NEW.key='clinical_transport' BEGIN "
            "SELECT RAISE(ABORT,'interrupted'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        store.initialize(True, cfg.paths.backup_dir)
    with closing(store.connect()) as db, db:
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name LIKE 'clinical_%'"
        ).fetchall()
        db.execute("DROP TRIGGER fail_version")
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    app = create_app(cfg)
    with TestClient(app, base_url=BASE) as client:
        store.manage("reset", "admin", PASSWORD)
        login(client, "admin")
        assert client.get(API + "/preferences").json()["preferences"]["hidden_order_columns"] == [
            "plan_id"
        ]
    store.initialize(True, cfg.paths.backup_dir)
    with closing(store.connect()) as db, db:
        assert db.execute("SELECT COUNT(*) FROM clinical_account").fetchone() == (1,)
        db.execute("UPDATE schema_meta SET value='999' WHERE key='clinical_accounts'")
    with pytest.raises(RuntimeError, match="版本"):
        store.initialize(True, cfg.paths.backup_dir)


def test_v1_upgrade_preserves_https_only(tmp_path: Path) -> None:
    cfg = _settings(tmp_path)
    with TestClient(create_app(cfg), base_url="http://127.0.0.1"):
        pass
    store = Accounts(cfg.paths.database_path)
    with closing(store.connect()) as db, db:
        store._create_v1(db)
        db.execute("INSERT INTO schema_meta VALUES('clinical_accounts','1')")
        db.execute("""INSERT INTO clinical_account(username,salt,verifier,admin,maintain)
                      VALUES ('existing',randomblob(16),randomblob(64),1,1)""")
    with pytest.raises(RuntimeError, match="降级"):
        Accounts(store.path, secure=False).initialize(True, cfg.paths.backup_dir)
    store.initialize(True, cfg.paths.backup_dir)
    store.manage("reset", "existing", PASSWORD)
    token = store.login("existing", PASSWORD, 3600)
    store.initialize(True, cfg.paths.backup_dir)
    user = store.resolve(token)
    assert user and user.admin and user.maintain and user.username == "existing"
