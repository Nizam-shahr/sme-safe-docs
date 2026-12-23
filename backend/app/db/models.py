"""SQLAlchemy models for the SafeDocs tables (see CLAUDE.md, data model)."""

from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    LargeBinary,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import EMBEDDING_DIM, Base

LABEL_STATUSES = ("suggested", "approved", "rejected")
TASK_TYPES = ("ask", "draft_email", "summarise", "rewrite", "proposal", "memo")


def _in_list(column: str, values: tuple[str, ...]) -> str:
    """SQL check that `column` holds one of `values` (fixed literals, never user input)."""
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _id() -> Mapped[int]:
    return mapped_column(Integer, Identity(always=True), primary_key=True)


def _roles() -> Mapped[list[str]]:
    # Empty by default: a row nobody may see until roles are set.
    return mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"))


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class User(Base):
    """A person who can sign in; `roles` drives every access decision."""

    __tablename__ = "users"

    id: Mapped[int] = _id()
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    roles: Mapped[list[str]] = _roles()


class Document(Base):
    """An uploaded document; only `approved` documents are ever retrievable."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_in_list("label_status", LABEL_STATUSES), name="label_status_valid"),
    )

    id: Mapped[int] = _id()
    title: Mapped[str] = mapped_column(Text, nullable=False)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    doc_type: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_roles: Mapped[list[str]] = _roles()
    sensitivity: Mapped[str] = mapped_column(Text, nullable=False)
    label_status: Mapped[str] = mapped_column(
        Text, nullable=False, server_default=text("'suggested'")
    )
    suggested_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()


class Chunk(Base):
    """A searchable piece of a document; holds masked text only."""

    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index"),)

    id: Mapped[int] = _id()
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    content_masked: Mapped[str] = mapped_column(Text, nullable=False)
    # NULL until the document is embedded; retrieval skips such chunks.
    embedding: Mapped[list[float] | None] = mapped_column(VECTOR(EMBEDDING_DIM))
    allowed_roles: Mapped[list[str]] = _roles()
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)


class PiiVault(Base):
    """Encrypted original value behind a PII placeholder in a chunk."""

    __tablename__ = "pii_vault"
    __table_args__ = (UniqueConstraint("chunk_id", "placeholder"),)

    id: Mapped[int] = _id()
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False
    )
    placeholder: Mapped[str] = mapped_column(Text, nullable=False)
    original_value_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))


class AuditLog(Base):
    """One row per request: masked text and chunk IDs only, never raw PII."""

    __tablename__ = "audit_log"
    __table_args__ = (CheckConstraint(_in_list("task_type", TASK_TYPES), name="task_type_valid"),)

    id: Mapped[int] = _id()
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    task_type: Mapped[str] = mapped_column(Text, nullable=False)
    question_masked: Mapped[str] = mapped_column(Text, nullable=False)
    retrieved_chunk_ids: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), nullable=False, server_default=text("'{}'")
    )
    # No foreign key yet: the templates table arrives with the workspace tasks.
    template_id: Mapped[int | None] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    est_cost_gbp: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created_at()
