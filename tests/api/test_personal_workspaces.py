from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from alds.adapters.persistence.accounts import SESSION_COOKIE, Accounts
from alds.bootstrap.application import create_app
from alds.ops.backup import backup_database, restore_database
from tests.api.test_security import _settings
from tests.api.test_simulations import _create, _order_csv, _order_row, _seed_datasets

BASE = "https://192.0.2.10:8501"
API = "/api/v1"
PASSWORD = "synthetic-only"


def login(client: TestClient, name: str) -> None:
    client.headers["Origin"] = BASE
    response = client.post(API + "/session/login", json={"username": name, "password": PASSWORD})
    assert response.status_code == 204, response.text
    cookie = response.headers["set-cookie"]
    assert all(
        part in cookie for part in ("Secure", "HttpOnly", "Path=/clinical/", "SameSite=strict")
    )
    # TestClient bypasses the gateway's /clinical/ rewrite.
    token = response.cookies.get(SESSION_COOKIE)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, token)
    client.headers["X-ALDS-Token"] = client.get(API + "/session").raise_for_status().json()["token"]


def upload(client: TestClient, plan: str) -> None:
    data = _order_csv([_order_row(plan, "01", "10")])
    client.post(
        API + "/orders/import", files={"file": ("same.csv", data, "text/csv")}
    ).raise_for_status()


def test_personal_workspaces(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    with pytest.raises(ValueError, match="HTTPS"):
        create_app(_settings(tmp_path))
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    app = create_app(_settings(tmp_path))
    accounts = app.state.accounts
    accounts.manage("create", "alice", PASSWORD)
    accounts.manage("create", "bob", PASSWORD)
    with TestClient(app, base_url=BASE) as a, TestClient(app, base_url=BASE) as b:
        assert a.get(API + "/orders").status_code == 401
        assert a.post(API + "/session/login", json={}).status_code == 403
        login(a, "alice")
        login(b, "bob")
        _seed_datasets(a)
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
        path = API + "/simulations/" + _create(b)["simulation_id"]
        assert a.get(path).status_code == 404
        assert a.get(path + "/exports/simulation").status_code == 404
        assert a.post(path + "/commit").status_code == 404
        a.post(API + "/orders/sample").raise_for_status()
        assert not b.get(API + "/datasets").json()["sample_mode"]
        assert b.get(path).status_code == 200
        a.delete(API + "/orders/sample").raise_for_status()
        assert a.get(API + "/orders").json()["rows"][0]["plan_id"] == "P101"
        master = a.get(API + "/master").json()
        master["data"]["pv"][0]["name"] = "修改后"
        a.put(
            API + "/master", json={"data": master["data"], "revision": master["revision"]}
        ).raise_for_status()
        assert b.post(path + "/commit").json()["code"] == "SIMULATION_EXPIRED"
        with pytest.raises(ValueError, match="管理员"):
            accounts.manage("disable", "alice")
        a.post(API + "/session/logout").raise_for_status()
        assert a.get(API + "/session").status_code == 401
        a.headers.pop("X-ALDS-Token")
        login(a, "bob")
        backup = backup_database(accounts.path, tmp_path / "snapshots")
        restored = Accounts(restore_database(backup, tmp_path / "restored.db"))
        assert restored.resolve(b.cookies[SESSION_COOKIE]) is None
        accounts.manage("disable", "bob")
        for client in (a, b):
            assert client.get(path).status_code == 401
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "0")
    with pytest.raises(RuntimeError, match="共享模式"):
        create_app(_settings(tmp_path))
