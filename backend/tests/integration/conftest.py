"""Fixtures for tests that need a real Postgres + pgvector database.

TEST_DATABASE_URL connects as safedocs_owner to a throwaway database (the tests
drop and recreate every table in it). TEST_APP_DATABASE_URL connects to the same
database as safedocs_app. Tests that need a URL are skipped when it is unset.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"


def _url(name: str) -> str:
    url = os.environ.get(name)
    if not url:
        pytest.skip(f"{name} not set")
    return url


@pytest.fixture(scope="module")
def alembic_config() -> Iterator[Config]:
    """Migrate the test database to head, and back to base afterwards."""
    url = _url("TEST_DATABASE_URL")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("MIGRATIONS_DATABASE_URL", url)
        config = Config(str(ALEMBIC_INI))
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        yield config
        command.downgrade(config, "base")


@pytest.fixture(scope="module")
def engine(alembic_config: Config) -> Iterator[Engine]:
    """Connection as safedocs_owner, the migration role."""
    engine = create_engine(_url("TEST_DATABASE_URL"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def app_engine(alembic_config: Config) -> Iterator[Engine]:
    """Connection as safedocs_app, the role the API uses."""
    engine = create_engine(_url("TEST_APP_DATABASE_URL"))
    yield engine
    engine.dispose()
