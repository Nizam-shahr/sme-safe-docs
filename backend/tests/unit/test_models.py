from pgvector.sqlalchemy import VECTOR
from sqlalchemy import CheckConstraint, DefaultClause, Table
from sqlalchemy.dialects.postgresql import ARRAY

from app.db.base import EMBEDDING_DIM, Base
from app.db.models import Chunk, Document

DOCUMENTS = Base.metadata.tables[Document.__tablename__]
CHUNKS = Base.metadata.tables[Chunk.__tablename__]


def _check_sql(table: Table) -> list[str]:
    return [str(c.sqltext) for c in table.constraints if isinstance(c, CheckConstraint)]


def test_metadata_defines_the_five_day_6_tables() -> None:
    assert set(Base.metadata.tables) == {"users", "documents", "chunks", "pii_vault", "audit_log"}


def test_new_documents_start_as_suggested_never_approved() -> None:
    column = DOCUMENTS.c.label_status
    assert isinstance(column.server_default, DefaultClause)
    assert "suggested" in str(column.server_default.arg)
    assert not column.nullable


def test_label_status_is_limited_to_the_three_states() -> None:
    checks = _check_sql(DOCUMENTS)
    assert any(
        "label_status" in c and all(s in c for s in ("suggested", "approved", "rejected"))
        for c in checks
    )


def test_documents_and_chunks_carry_non_null_allowed_roles() -> None:
    for table in (DOCUMENTS, CHUNKS):
        column = table.c.allowed_roles
        assert isinstance(column.type, ARRAY)
        assert not column.nullable


def test_chunk_embedding_has_the_configured_dimension() -> None:
    embedding_type = CHUNKS.c.embedding.type
    assert isinstance(embedding_type, VECTOR)
    assert embedding_type.dim == EMBEDDING_DIM


def test_chunks_store_only_masked_content() -> None:
    columns = set(CHUNKS.c.keys())
    assert "content_masked" in columns
    assert "content" not in columns
