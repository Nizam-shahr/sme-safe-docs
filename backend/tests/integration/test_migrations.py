"""Run the Alembic migrations against a real Postgres + pgvector database."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

TABLES = {"users", "documents", "chunks", "pii_vault", "audit_log"}

INSERT_DOCUMENT = text(
    "INSERT INTO documents (title, source_path, doc_type, sensitivity)"
    " VALUES ('Leave policy', 'hr/leave.md', 'policy', 'internal') RETURNING id, label_status"
)


def test_upgrade_creates_all_tables(engine: Engine) -> None:
    assert set(inspect(engine).get_table_names()) >= TABLES


def test_upgrade_enables_pgvector(engine: Engine) -> None:
    with engine.connect() as conn:
        assert conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()


def test_migration_matches_the_models(alembic_config: Config) -> None:
    command.check(alembic_config)


def test_new_documents_default_to_suggested(engine: Engine) -> None:
    with engine.begin() as conn:
        assert conn.execute(INSERT_DOCUMENT).one().label_status == "suggested"


def test_unknown_label_status_is_rejected(engine: Engine) -> None:
    with pytest.raises(IntegrityError), engine.begin() as conn:
        doc_id = conn.execute(INSERT_DOCUMENT).one().id
        conn.execute(
            text("UPDATE documents SET label_status = :status WHERE id = :id"),
            {"status": "public", "id": doc_id},
        )


def test_downgrade_removes_all_tables(alembic_config: Config, engine: Engine) -> None:
    command.downgrade(alembic_config, "base")
    try:
        assert not TABLES & set(inspect(engine).get_table_names())
    finally:
        command.upgrade(alembic_config, "head")
