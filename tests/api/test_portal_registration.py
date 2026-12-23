from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from alds.bootstrap.application import create_app
from tests.api.test_personal_workspaces import API, BASE, PASSWORD, login
from tests.api.test_security import _settings

REGISTER = API + "/session/register"
LOGIN = API + "/session/login"


@pytest.fixture
def portal(tmp_path, monkeypatch):
    monkeypatch.setenv("ALDS_SERVER", "1")
    monkeypatch.setenv("ALDS_PUBLIC_HOST", "192.0.2.10")
    monkeypatch.setenv("ALDS_PUBLIC_SCHEME", "https")
    monkeypatch.setenv("ALDS_REQUIRE_LOGIN", "1")
    cfg = _settings(tmp_path)
    with TestClient(create_app(cfg), base_url=BASE, headers={"Origin": BASE}) as client:
        yield client, cfg


def test_direct_admin_login_and_reset(portal):
    client, cfg = portal
    initial = {"username": "admin", "password": "admin123"}
    assert client.post(LOGIN, json=initial).status_code == 204
    assert client.get(API + "/session").headers["X-ALDS-Maintain"] == "1"
    with TestClient(create_app(cfg), base_url=BASE, headers={"Origin": BASE}) as again:
        assert again.post(LOGIN, json=initial).status_code == 204
        again.app.state.accounts.manage("reset", "admin", PASSWORD)
    with TestClient(create_app(cfg), base_url=BASE, headers={"Origin": BASE}) as restarted:
        assert restarted.post(LOGIN, json=initial).status_code == 401
        login(restarted, "admin")


def test_pending_admin_can_login_after_upgrade(portal):
    client, cfg = portal
    with closing(client.app.state.accounts.connect()) as db, db:
        db.execute("UPDATE clinical_account SET reset_required=2 WHERE username='admin'")
        db.execute("INSERT INTO schema_meta VALUES('admin_activation','obsolete')")
    with TestClient(create_app(cfg), base_url=BASE, headers={"Origin": BASE}) as again:
        assert (
            again.post(LOGIN, json={"username": "admin", "password": "admin123"}).status_code == 204
        )
        with closing(again.app.state.accounts.connect()) as db:
            assert not db.execute(
                "SELECT 1 FROM schema_meta WHERE key='admin_activation'"
            ).fetchone()


def test_register(portal):
    client, cfg = portal
    data = {"username": "业务员01", "password": PASSWORD}
    assert (
        client.post(REGISTER, json=data, headers={"Origin": "https://other.invalid"}).status_code
        == 403
    )
    for invalid in [
        dict(data, username="Admin"),
        dict(data, username=" "),
        dict(data, password="short"),
        dict(data, admin=True, maintain=True),
        dict(data, password="x" * 257),
    ]:
        r = client.post(REGISTER, json=invalid)
        assert r.status_code == 422 and PASSWORD not in r.text and "x" * 257 not in r.text
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: client.post(REGISTER, json=data).status_code, range(2)))
    assert sorted(statuses) == [201, 409]
    with TestClient(create_app(cfg), base_url=BASE) as again:
        login(again, data["username"])
        assert again.get(API + "/session").headers["X-ALDS-Maintain"] == "0"
        assert again.get(API + "/master/logs").status_code == 403
        assert again.get(API + "/orders").status_code == 200
        with closing(again.app.state.accounts.connect()) as db:
            assert db.execute(
                "SELECT admin,maintain FROM clinical_account WHERE username=?", (data["username"],)
            ).fetchone() == (0, 0)
            assert db.execute(
                "SELECT count(*) FROM clinical_account_event WHERE action='register'"
            ).fetchone() == (1,)
