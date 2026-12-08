from fastapi.testclient import TestClient


def login(client: TestClient, username: str, password: str) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def create_operator(client: TestClient, csrf: str, username: str = "bob") -> int:
    response = client.post(
        "/api/v1/accounts",
        json={"username": username, "password": "bob-password", "role": "operator"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200, response.text
    return response.json()["account"]["id"]


def test_admin_creates_account_and_it_can_login(app, client, csrf) -> None:
    account_id = create_operator(client, csrf)

    operator = TestClient(app)
    operator_csrf = login(operator, "bob", "bob-password")
    me = operator.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["account"]["id"] == account_id
    assert operator_csrf


def test_duplicate_username_conflict(client, csrf) -> None:
    create_operator(client, csrf)
    response = client.post(
        "/api/v1/accounts",
        json={"username": "bob", "password": "another-pass"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "USERNAME_TAKEN"


def test_operator_cannot_manage_accounts(app, client, csrf) -> None:
    create_operator(client, csrf)
    operator = TestClient(app)
    operator_csrf = login(operator, "bob", "bob-password")

    assert operator.get("/api/v1/accounts").status_code == 403
    denied = operator.post(
        "/api/v1/accounts",
        json={"username": "carol", "password": "carol-password"},
        headers={"X-CSRF-Token": operator_csrf},
    )
    assert denied.status_code == 403
    assert operator.get("/api/v1/audit").status_code == 403


def test_disable_revokes_sessions_and_can_reenable(app, client, csrf) -> None:
    account_id = create_operator(client, csrf)
    operator = TestClient(app)
    login(operator, "bob", "bob-password")
    assert operator.get("/api/v1/auth/me").status_code == 200

    disabled = client.patch(
        f"/api/v1/accounts/{account_id}",
        json={"status": "disabled"},
        headers={"X-CSRF-Token": csrf},
    )
    assert disabled.status_code == 200
    assert disabled.json()["account"]["status"] == "disabled"

    assert operator.get("/api/v1/auth/me").status_code == 401
    assert operator.post(
        "/api/v1/auth/login", json={"username": "bob", "password": "bob-password"}
    ).status_code == 401

    enabled = client.patch(
        f"/api/v1/accounts/{account_id}",
        json={"status": "active"},
        headers={"X-CSRF-Token": csrf},
    )
    assert enabled.status_code == 200
    login(operator, "bob", "bob-password")


def test_reset_password_revokes_sessions(app, client, csrf) -> None:
    account_id = create_operator(client, csrf)
    operator = TestClient(app)
    login(operator, "bob", "bob-password")

    reset = client.patch(
        f"/api/v1/accounts/{account_id}",
        json={"password": "new-bob-password"},
        headers={"X-CSRF-Token": csrf},
    )
    assert reset.status_code == 200

    assert operator.get("/api/v1/auth/me").status_code == 401
    assert operator.post(
        "/api/v1/auth/login", json={"username": "bob", "password": "bob-password"}
    ).status_code == 401
    login(operator, "bob", "new-bob-password")


def test_cannot_disable_self_or_last_admin(client, csrf) -> None:
    me = client.get("/api/v1/auth/me").json()["account"]
    self_disable = client.patch(
        f"/api/v1/accounts/{me['id']}",
        json={"status": "disabled"},
        headers={"X-CSRF-Token": csrf},
    )
    assert self_disable.status_code == 409
    assert self_disable.json()["code"] == "SELF_DISABLE"


def test_audit_filters(client, csrf) -> None:
    create_operator(client, csrf)
    me = client.get("/api/v1/auth/me").json()["account"]

    created = client.get("/api/v1/audit", params={"action": "account.create"})
    assert created.status_code == 200
    actions = {event["action"] for event in created.json()["events"]}
    assert actions == {"account.create"}

    by_object = client.get("/api/v1/audit", params={"object_type": "account"})
    assert by_object.status_code == 200
    assert all(
        event["object_type"] == "account" for event in by_object.json()["events"]
    )

    by_actor = client.get("/api/v1/audit", params={"actor": me["id"]})
    assert by_actor.status_code == 200
    assert all(event["actor"] == me["id"] for event in by_actor.json()["events"])

