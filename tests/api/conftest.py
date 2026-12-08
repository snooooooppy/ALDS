import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from alds.application.accounts import create_account
from alds.config import Settings
from alds.web.deps import get_db, get_settings
from alds.web.main import create_app

USERNAME = "alice"
PASSWORD = "correct-horse"


@pytest.fixture()
def app(db_engine):
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    with factory() as session:
        create_account(session, username=USERNAME, password=PASSWORD, role="admin")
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

    application = create_app()
    application.dependency_overrides[get_db] = _get_db
    application.dependency_overrides[get_settings] = lambda: Settings(
        db_url="sqlite://", cookie_secure=False
    )
    return application


@pytest.fixture()
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def csrf(client) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"username": USERNAME, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]
