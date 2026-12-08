import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from alds.application.accounts import create_account
from alds.config import Settings
from alds.web.deps import get_db, get_settings
from alds.web.main import create_app


@pytest.fixture()
def client(db_engine):
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with factory() as session:
        create_account(session, username="alice", password="correct-horse")
        session.commit()

    def _get_db():
        session = factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        db_url="sqlite://", cookie_secure=False
    )
    with TestClient(app) as test_client:
        yield test_client


def test_login_me_logout(client):
    response = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "correct-horse"}
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["account"]["username"] == "alice"
    assert payload["csrf_token"]

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["account"]["username"] == "alice"

    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_wrong_password_rejected(client):
    response = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong-password"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_me_requires_login(client):
    assert client.get("/api/v1/auth/me").status_code == 401
