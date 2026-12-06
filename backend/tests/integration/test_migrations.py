"""Run the Alembic migrations against a real Postgres + pgvector database.

Skipped unless TEST_DATABASE_URL points at a throwaway database: the tests drop
and recreate every table in it.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
TABLES = {"users", "documents", "chunks", "pii_vault", "audit_log"}

pytestmark = pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture(scope="module")
def alembic_config() -> Iterator[Config]:
    assert TEST_DATABASE_URL is not None
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("MIGRATIONS_DATABASE_URL", TEST_DATABASE_URL)
        config = Config(str(ALEMBIC_INI))
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        yield config
        command.downgrade(config, "base")


@pytest.fixture(scope="module")
def engine(alembic_config: Config) -> Iterator[Engine]:
    assert TEST_DATABASE_URL is not None
    engine = create_engine(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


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
