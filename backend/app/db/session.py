"""Database sessions for request handlers, connecting as safedocs_app (DATABASE_URL)."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import Settings, get_settings


@lru_cache
def _engine(database_url: str) -> Engine:
    return create_engine(database_url, pool_pre_ping=True)


def get_session(settings: Annotated[Settings, Depends(get_settings)]) -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards."""
    with Session(_engine(settings.database_url)) as session:
        yield session
