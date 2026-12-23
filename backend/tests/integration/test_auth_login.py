"""POST /auth/login against the real database, reading users as safedocs_app."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.auth.tokens import decode_access_token
from app.config import Settings, get_settings
from app.db.seed import DEMO_USERS, seed_demo_users
from app.db.session import get_session
from app.main import app

PASSWORD = "demo-password-for-tests"
SETTINGS = Settings(
    database_url="unused: sessions come from the app_engine fixture",
    jwt_secret="integration-test-secret-at-least-32-chars",
    jwt_expires_minutes=60,
    pii_vault_key=bytes(32),
)


@pytest.fixture(scope="module")
def client(engine: Engine, app_engine: Engine) -> Iterator[TestClient]:
    """API client whose sessions connect as safedocs_app, with seeded demo users."""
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


def _login(client: TestClient, email: str, password: str) -> tuple[int, dict[str, str]]:
    response = client.post("/auth/login", json={"email": email, "password": password})
    return response.status_code, response.json()


@pytest.mark.parametrize(("email", "roles"), DEMO_USERS)
def test_each_demo_user_logs_in_and_gets_their_roles(
    client: TestClient, email: str, roles: list[str]
) -> None:
    status, body = _login(client, email, PASSWORD)
    assert status == 200
    assert body["token_type"] == "bearer"
    assert decode_access_token(body["access_token"], SETTINGS).roles == roles


def test_email_is_matched_case_insensitively(client: TestClient) -> None:
    email = DEMO_USERS[0][0]
    status, _ = _login(client, f"  {email.upper()} ", PASSWORD)
    assert status == 200


def test_wrong_password_is_rejected(client: TestClient) -> None:
    status, body = _login(client, DEMO_USERS[0][0], "wrong-password")
    assert status == 401
    assert "access_token" not in body


def test_unknown_email_gets_the_same_answer_as_a_wrong_password(client: TestClient) -> None:
    wrong_password = _login(client, DEMO_USERS[0][0], "wrong-password")
    unknown_email = _login(client, "nobody@brindley.example", PASSWORD)
    assert unknown_email == wrong_password


def test_missing_fields_are_a_validation_error(client: TestClient) -> None:
    assert client.post("/auth/login", json={"email": "x"}).status_code == 422


def test_real_session_connects_as_safedocs_app(app_engine: Engine) -> None:
    settings = Settings(
        app_engine.url.render_as_string(hide_password=False), "z" * 32, 60, bytes(32)
    )
    for session in get_session(settings):
        assert session.scalar(text("SELECT current_user")) == "safedocs_app"


def test_seeding_twice_keeps_one_user_per_email(engine: Engine) -> None:
    seed_demo_users(engine, PASSWORD)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == len(DEMO_USERS)


def test_seed_stores_hashes_not_passwords(engine: Engine) -> None:
    with engine.connect() as conn:
        hashes = conn.execute(text("SELECT password_hash FROM users")).scalars().all()
    assert hashes
    assert all(h.startswith("$argon2id$") and PASSWORD not in h for h in hashes)
