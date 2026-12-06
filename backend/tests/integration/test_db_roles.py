"""Database roles and row-level security (CLAUDE.md, security rules).

Day 8 adds the full set of RLS attack tests; these check the setup itself.
"""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

OWNER = "safedocs_owner"
APP = "safedocs_app"


def test_neither_role_is_superuser_or_bypasses_rls(engine: Engine) -> None:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles"
                " WHERE rolname IN (:owner, :app)"
            ),
            {"owner": OWNER, "app": APP},
        ).all()
    assert {row.rolname for row in rows} == {OWNER, APP}
    for row in rows:
        assert not row.rolsuper, f"{row.rolname} is a superuser"
        assert not row.rolbypassrls, f"{row.rolname} has BYPASSRLS"


def test_migrations_run_as_the_owner(engine: Engine) -> None:
    with engine.connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar() == OWNER


@pytest.mark.parametrize("table", ["documents", "chunks"])
def test_rls_is_enabled_and_forced(engine: Engine, table: str) -> None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class"
                " WHERE oid = CAST(:t AS regclass)"
            ),
            {"t": table},
        ).one()
    assert row.relrowsecurity, f"RLS not enabled on {table}"
    assert row.relforcerowsecurity, f"RLS not forced on {table}"


def test_app_connects_as_safedocs_app(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT current_user")).scalar() == APP


def test_app_cannot_insert_documents(app_engine: Engine) -> None:
    with pytest.raises(ProgrammingError), app_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO documents (title, source_path, doc_type, sensitivity)"
                " VALUES ('x', 'x', 'x', 'x')"
            )
        )


def test_app_sees_only_approved_documents_for_its_roles(engine: Engine, app_engine: Engine) -> None:
    insert = text(
        "INSERT INTO documents (title, source_path, doc_type, sensitivity, allowed_roles,"
        " label_status) VALUES (:title, 'p', 'policy', 'internal', :roles, :status)"
    )
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM documents"))
        conn.execute(insert, {"title": "hr approved", "roles": ["hr"], "status": "approved"})
        conn.execute(insert, {"title": "hr suggested", "roles": ["hr"], "status": "suggested"})
        conn.execute(insert, {"title": "finance", "roles": ["finance"], "status": "approved"})

    with app_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.user_roles', 'hr', true)"))
        titles = conn.execute(text("SELECT title FROM documents")).scalars().all()
    assert titles == ["hr approved"]

    with app_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM documents")).scalar() == 0
