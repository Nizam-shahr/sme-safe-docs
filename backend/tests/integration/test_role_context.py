"""Each request's JWT roles become the database role context, so RLS filters its queries.

The production app has no document listing endpoint yet (it arrives with upload and
review), so these tests mount a small route on their own app that uses the real
dependencies. Sessions connect as safedocs_app.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.auth.dependencies import get_role_session
from app.auth.tokens import create_access_token
from app.config import Settings, get_settings
from app.db.session import get_session

SETTINGS = Settings(
    database_url="unused: sessions come from the app_engine fixture",
    jwt_secret="role-context-test-secret-at-least-32-chars",
    jwt_expires_minutes=60,
    pii_vault_key=bytes(32),
)
INSERT_DOCUMENT = text(
    "INSERT INTO documents (title, source_path, doc_type, sensitivity, allowed_roles,"
    " label_status) VALUES (:title, 'seed', 'policy', 'internal', :roles, :status)"
)


@pytest.fixture(scope="module")
def client(engine: Engine, app_engine: Engine) -> Iterator[TestClient]:
    """A test app with one route that lists the documents the caller may see."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM documents"))
        for title, roles, status in [
            ("HR leave policy", ["hr"], "approved"),
            ("Payroll summary", ["finance"], "approved"),
            ("HR draft policy", ["hr"], "suggested"),
        ]:
            conn.execute(INSERT_DOCUMENT, {"title": title, "roles": roles, "status": status})

    test_app = FastAPI()

    @test_app.get("/visible-documents")
    def visible_documents(session: Annotated[Session, Depends(get_role_session)]) -> list[str]:
        return list(session.scalars(text("SELECT title FROM documents ORDER BY title")))

    @test_app.post("/visible-documents-then-commit")
    def then_commit(session: Annotated[Session, Depends(get_role_session)]) -> list[str]:
        # Like a write endpoint: commits, then the connection goes back to the pool.
        titles = list(session.scalars(text("SELECT title FROM documents ORDER BY title")))
        session.commit()
        return titles

    def app_session() -> Iterator[Session]:
        with Session(app_engine) as session:
            yield session

    test_app.dependency_overrides[get_session] = app_session
    test_app.dependency_overrides[get_settings] = lambda: SETTINGS
    yield TestClient(test_app)


def _get(client: TestClient, token: str | None) -> tuple[int, object]:
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    response = client.get("/visible-documents", headers=headers)
    return response.status_code, response.json()


def _token(roles: list[str], settings: Settings = SETTINGS, **kwargs: datetime) -> str:
    return create_access_token(1, roles, settings, **kwargs)


def test_hr_and_finance_see_different_rows(client: TestClient) -> None:
    assert _get(client, _token(["hr"])) == (200, ["HR leave policy"])
    assert _get(client, _token(["finance"])) == (200, ["Payroll summary"])


def test_a_user_with_two_roles_sees_both(client: TestClient) -> None:
    assert _get(client, _token(["hr", "finance"])) == (200, ["HR leave policy", "Payroll summary"])


def test_a_user_with_no_roles_sees_nothing(client: TestClient) -> None:
    assert _get(client, _token([])) == (200, [])


def test_missing_token_is_rejected(client: TestClient) -> None:
    status, _ = _get(client, None)
    assert status == 401


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        _token(["finance"], now=datetime.now(UTC) - timedelta(hours=2)),
        _token(
            ["finance"], Settings("unused", "a-different-secret-of-32-characters!!", 60, bytes(32))
        ),
    ],
    ids=["garbage", "expired", "wrong-secret"],
)
def test_invalid_tokens_are_rejected(client: TestClient, token: str) -> None:
    status, body = _get(client, token)
    assert status == 401
    assert body == {"detail": "Invalid or expired token"}


def test_roles_containing_commas_are_rejected(client: TestClient) -> None:
    status, _ = _get(client, _token(["hr,finance"]))
    assert status == 401


@pytest.mark.parametrize("path", ["/visible-documents", "/visible-documents-then-commit"])
def test_roles_do_not_leak_to_the_next_user_of_the_connection(
    client: TestClient, app_engine: Engine, path: str
) -> None:
    method = client.get if path == "/visible-documents" else client.post
    response = method(path, headers={"Authorization": f"Bearer {_token(['finance'])}"})
    assert response.json() == ["Payroll summary"]
    # The pool hands the same connection back; it must carry no roles any more.
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM documents")).scalar_one() == 0
