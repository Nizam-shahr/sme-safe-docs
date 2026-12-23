"""Role-aware unmasking: the vault follows chunk visibility, enforced by RLS.

Originals are stored encrypted as the owner (the ingest role). The API reads as
safedocs_app with app.user_roles set, the same way get_role_session does.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.privacy.masking import Replacement
from app.privacy.vault import KEY_BYTES, VaultCipher, VaultDecryptionError, store_originals, unmask

INSERT_DOCUMENT = text(
    "INSERT INTO documents (title, source_path, doc_type, sensitivity, allowed_roles,"
    " label_status) VALUES (:title, 'seed', 'policy', 'internal', :roles, :status) RETURNING id"
)
INSERT_CHUNK = text(
    "INSERT INTO chunks (document_id, content_masked, embedding, allowed_roles, chunk_index)"
    " VALUES (:doc, :content, array_fill(0::real, ARRAY[768])::vector, :roles, :idx)"
    " RETURNING id"
)
SET_ROLES = text("SELECT set_config('app.user_roles', :roles, true)")

MASKED = "<PERSON_1> (NI <UK_NI_NUMBER_1>) starts leave in May."
UNMASKED = "Sarah Thompson (NI AB 12 34 56 C) starts leave in May."
REPLACEMENTS = [
    Replacement("<PERSON_1>", "PERSON", "Sarah Thompson"),
    Replacement("<UK_NI_NUMBER_1>", "UK_NI_NUMBER", "AB 12 34 56 C"),
]

# name -> (document roles, label status, chunk roles)
SEED = {
    "hr": (["hr"], "approved", ["hr"]),
    "hr_finance_chunk": (["hr"], "approved", ["finance"]),
    "finance": (["finance"], "approved", ["finance"]),
    "hr_suggested": (["hr"], "suggested", ["hr"]),
    "hr_corrupted": (["hr"], "approved", ["hr"]),
}


@pytest.fixture(scope="module")
def cipher() -> VaultCipher:
    return VaultCipher(os.urandom(KEY_BYTES))


@pytest.fixture(scope="module")
def chunk_ids(engine: Engine, cipher: VaultCipher) -> dict[str, int]:
    """Seed one chunk per case as the owner and store its originals in the vault."""
    ids: dict[str, int] = {}
    with Session(engine) as session, session.begin():
        session.execute(text("DELETE FROM documents"))
        for name, (doc_roles, status, chunk_roles) in SEED.items():
            doc = session.execute(
                INSERT_DOCUMENT, {"title": name, "roles": doc_roles, "status": status}
            ).scalar_one()
            ids[name] = session.execute(
                INSERT_CHUNK, {"doc": doc, "content": MASKED, "roles": chunk_roles, "idx": 0}
            ).scalar_one()
            store_originals(session, cipher, ids[name], REPLACEMENTS)
        session.execute(
            text(
                "UPDATE pii_vault SET original_value_encrypted = '\\x00'::bytea"
                " || substring(original_value_encrypted from 2) WHERE chunk_id = :chunk"
            ),
            {"chunk": ids["hr_corrupted"]},
        )
    return ids


@pytest.fixture(
    params=[
        "rls_enabled",
        pytest.param(
            "rls_disabled",
            marks=pytest.mark.xfail(strict=True, reason="without RLS the originals must leak"),
        ),
    ]
)
def rls(request: pytest.FixtureRequest, engine: Engine) -> Iterator[None]:
    """Run the test with RLS on pii_vault as migrated, then with it switched off."""
    if request.param == "rls_enabled":
        yield
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE pii_vault DISABLE ROW LEVEL SECURITY"))
    try:
        yield
    finally:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE pii_vault ENABLE ROW LEVEL SECURITY"))


def _unmask_as(app_engine: Engine, cipher: VaultCipher, roles: str | None, chunk_id: int) -> str:
    """Unmask one chunk's text as safedocs_app with the given roles."""
    with Session(app_engine) as session, session.begin():
        if roles is not None:
            session.execute(SET_ROLES, {"roles": roles})
        return unmask(session, cipher, chunk_id, MASKED)


def test_allowed_role_sees_originals(
    app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
) -> None:
    assert _unmask_as(app_engine, cipher, "hr", chunk_ids["hr"]) == UNMASKED
    assert _unmask_as(app_engine, cipher, "finance", chunk_ids["finance"]) == UNMASKED


def test_user_with_several_roles_sees_originals(
    app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
) -> None:
    assert _unmask_as(app_engine, cipher, "staff,hr", chunk_ids["hr"]) == UNMASKED


def test_vault_rows_are_stored_encrypted(engine: Engine, chunk_ids: dict[str, int]) -> None:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT original_value_encrypted, nonce, key_version FROM pii_vault"
                " WHERE chunk_id = :chunk"
            ),
            {"chunk": chunk_ids["hr"]},
        ).all()
    assert len(rows) == len(REPLACEMENTS)
    for ciphertext, nonce, key_version in rows:
        assert all(r.original.encode() not in ciphertext for r in REPLACEMENTS)
        assert len(nonce) == 12
        assert key_version == 1


@pytest.mark.usefixtures("rls")
class TestOtherRolesSeePlaceholders:
    """Without access to the chunk, the vault returns nothing and placeholders stay."""

    def test_other_role_sees_placeholders(
        self, app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
    ) -> None:
        assert _unmask_as(app_engine, cipher, "finance", chunk_ids["hr"]) == MASKED

    def test_hr_cannot_unmask_a_finance_chunk_in_an_hr_document(
        self, app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
    ) -> None:
        assert _unmask_as(app_engine, cipher, "hr", chunk_ids["hr_finance_chunk"]) == MASKED

    def test_unapproved_document_stays_masked(
        self, app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
    ) -> None:
        assert _unmask_as(app_engine, cipher, "hr", chunk_ids["hr_suggested"]) == MASKED

    def test_no_roles_see_placeholders(
        self, app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
    ) -> None:
        assert _unmask_as(app_engine, cipher, None, chunk_ids["hr"]) == MASKED
        assert _unmask_as(app_engine, cipher, "", chunk_ids["hr"]) == MASKED

    def test_raw_select_returns_no_vault_rows_for_other_roles(
        self, app_engine: Engine, chunk_ids: dict[str, int]
    ) -> None:
        with app_engine.begin() as conn:
            conn.execute(SET_ROLES, {"roles": "finance"})
            count = conn.execute(
                text("SELECT count(*) FROM pii_vault WHERE chunk_id = :chunk"),
                {"chunk": chunk_ids["hr"]},
            ).scalar_one()
        assert count == 0


def test_corrupted_vault_row_raises_instead_of_falling_back(
    app_engine: Engine, cipher: VaultCipher, chunk_ids: dict[str, int]
) -> None:
    with pytest.raises(VaultDecryptionError):
        _unmask_as(app_engine, cipher, "hr", chunk_ids["hr_corrupted"])


def test_app_role_cannot_write_to_the_vault(app_engine: Engine, chunk_ids: dict[str, int]) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"), app_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO pii_vault (chunk_id, placeholder, original_value_encrypted, nonce)"
                " VALUES (:chunk, '<PERSON_9>', '\\x00', '\\x00')"
            ),
            {"chunk": chunk_ids["hr"]},
        )
