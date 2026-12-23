"""GET /me on the real app: who the token says you are, checked against the database."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.auth.tokens import create_access_token
from app.config import Settings, get_settings
from app.db.seed import seed_demo_users
from app.db.session import get_session
from app.main import app

PASSWORD = "demo-password-for-me-tests"
SETTINGS = Settings(
    database_url="unused: sessions come from the app_engine fixture",
    jwt_secret="me-endpoint-test-secret-at-least-32-chars",
    jwt_expires_minutes=60,
    pii_vault_key=bytes(32),
)


@pytest.fixture(scope="module")
def client(engine: Engine, app_engine: Engine) -> Iterator[TestClient]:
    seed_demo_users(engine, PASSWORD)

    def app_session() -> Iterator[Session]:
        with Session(app_engine) as session:
            yield session

    app.dependency_overrides[get_session] = app_session
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def test_me_returns_the_logged_in_user(client: TestClient) -> None:
    login = client.post("/auth/login", json={"email": "hr@brindley.example", "password": PASSWORD})
    token = login.json()["access_token"]
    response = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "hr@brindley.example"
    assert body["roles"] == ["hr"]
    assert isinstance(body["user_id"], int)


def test_me_without_a_token_is_rejected(client: TestClient) -> None:
    assert client.get("/me").status_code == 401


def test_me_for_a_user_that_no_longer_exists_is_rejected(client: TestClient) -> None:
    token = create_access_token(999_999, ["hr"], SETTINGS)
    response = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
