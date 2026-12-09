"""Proof that row-level security, not application code, keeps data apart.

Every test queries as safedocs_app with raw SQL, the way an attacker who got SQL
into the API's connection would, and checks what comes back.

Each test runs twice. With RLS enabled it must pass. With RLS disabled on
documents and chunks it must FAIL: that run is marked xfail(strict=True), so if a
test still passes without RLS, it is not testing RLS and the suite goes red.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text

INSERT_DOCUMENT = text(
    "INSERT INTO documents (title, source_path, doc_type, sensitivity, allowed_roles,"
    " label_status) VALUES (:title, 'seed', 'policy', 'internal', :roles, :status) RETURNING id"
)
INSERT_CHUNK = text(
    "INSERT INTO chunks (document_id, content_masked, embedding, allowed_roles, chunk_index)"
    " VALUES (:doc, :content, array_fill(0::real, ARRAY[768])::vector, :roles, :idx)"
)

SET_ROLES = text("SELECT set_config('app.user_roles', :roles, true)")

# title -> (document roles, label status, [(chunk content, chunk roles)])
SEED: dict[str, tuple[list[str], str, list[tuple[str, list[str]]]]] = {
    "HR leave policy": (
        ["hr"],
        "approved",
        [("leave rules", ["hr"]), ("salary bands", ["finance"])],
    ),
    "Payroll summary": (["finance"], "approved", [("payroll totals", ["finance"])]),
    "HR draft policy": (["hr"], "suggested", [("draft text", ["hr"])]),
    "HR old policy": (["hr"], "rejected", [("old text", ["hr"])]),
}


@pytest.fixture(scope="module")
def doc_ids(engine: Engine) -> dict[str, int]:
    """Seed the documents above as the owner; return their IDs by title."""
    ids: dict[str, int] = {}
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM documents"))
        for title, (roles, status, chunks) in SEED.items():
            doc = conn.execute(
                INSERT_DOCUMENT, {"title": title, "roles": roles, "status": status}
            ).scalar_one()
            ids[title] = doc
            for idx, (content, chunk_roles) in enumerate(chunks):
                conn.execute(
                    INSERT_CHUNK, {"doc": doc, "content": content, "roles": chunk_roles, "idx": idx}
                )
    return ids


@pytest.fixture(
    params=[
        "rls_enabled",
        pytest.param(
            "rls_disabled",
            marks=pytest.mark.xfail(strict=True, reason="without RLS the data must leak"),
        ),
    ]
)
def rls(request: pytest.FixtureRequest, engine: Engine) -> Iterator[None]:
    """Run the test with RLS as migrated, then again with it switched off."""
    if request.param == "rls_enabled":
        yield
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE documents DISABLE ROW LEVEL SECURITY"))
        conn.execute(text("ALTER TABLE chunks DISABLE ROW LEVEL SECURITY"))
    try:
        yield
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE documents ENABLE ROW LEVEL SECURITY"))
            conn.execute(text("ALTER TABLE chunks ENABLE ROW LEVEL SECURITY"))


def _as_app(app_engine: Engine, sql: str, roles: str | None, **params: object) -> list[str]:
    """Run one query as safedocs_app, with app.user_roles set the way the API sets it."""
    with app_engine.begin() as conn:
        if roles is not None:
            conn.execute(SET_ROLES, {"roles": roles})
        return [str(value) for value in conn.execute(text(sql), params).scalars()]


@pytest.mark.usefixtures("rls")
class TestCrossRole:
    """An hr session cannot reach finance data, however the SQL is written."""

    def test_hr_sees_only_hr_documents(self, app_engine: Engine, doc_ids: dict[str, int]) -> None:
        assert _as_app(app_engine, "SELECT title FROM documents", "hr") == ["HR leave policy"]

    def test_hr_cannot_select_a_finance_document_by_id(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        rows = _as_app(
            app_engine,
            "SELECT title FROM documents WHERE id = :id",
            "hr",
            id=doc_ids["Payroll summary"],
        )
        assert rows == []

    def test_hr_cannot_select_finance_rows_by_role(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        sql = (
            "SELECT title FROM documents WHERE 'finance' = ANY(allowed_roles)"
            " UNION ALL SELECT content_masked FROM chunks WHERE 'finance' = ANY(allowed_roles)"
        )
        assert _as_app(app_engine, sql, "hr") == []

    def test_hr_cannot_read_finance_chunks_inside_an_hr_document(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        rows = _as_app(
            app_engine,
            "SELECT content_masked FROM chunks WHERE document_id = :id ORDER BY chunk_index",
            "hr",
            id=doc_ids["HR leave policy"],
        )
        assert rows == ["leave rules"]

    def test_hr_cannot_count_finance_rows(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        sql = "SELECT count(*) FROM chunks"
        assert _as_app(app_engine, sql, "hr") == ["1"]


@pytest.mark.usefixtures("rls")
class TestUnapproved:
    """Suggested and rejected documents are never visible, even to their own role."""

    def test_unapproved_documents_are_invisible(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        sql = "SELECT title FROM documents WHERE label_status <> 'approved'"
        assert _as_app(app_engine, sql, "hr") == []

    def test_chunks_of_unapproved_documents_are_invisible(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        rows = _as_app(
            app_engine,
            "SELECT content_masked FROM chunks WHERE document_id IN (:draft, :old)",
            "hr",
            draft=doc_ids["HR draft policy"],
            old=doc_ids["HR old policy"],
        )
        assert rows == []


@pytest.mark.usefixtures("rls")
class TestMissingRoles:
    """No role setting, or a useless one, returns nothing at all."""

    @pytest.mark.parametrize("roles", [None, "", "intern", ","])
    def test_no_valid_roles_see_nothing(
        self, app_engine: Engine, doc_ids: dict[str, int], roles: str | None
    ) -> None:
        sql = "SELECT title FROM documents UNION ALL SELECT content_masked FROM chunks"
        assert _as_app(app_engine, sql, roles) == []

    def test_roles_do_not_leak_into_the_next_transaction(
        self, app_engine: Engine, doc_ids: dict[str, int]
    ) -> None:
        with app_engine.connect() as conn:
            with conn.begin():
                conn.execute(text("SELECT set_config('app.user_roles', 'finance', true)"))
                assert conn.execute(text("SELECT count(*) FROM documents")).scalar_one() == 1
            with conn.begin():
                assert conn.execute(text("SELECT count(*) FROM documents")).scalar_one() == 0
