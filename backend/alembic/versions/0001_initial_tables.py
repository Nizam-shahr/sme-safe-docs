"""Initial tables: users, documents, chunks, pii_vault, audit_log.

Revision ID: 0001
Revises:
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Literal values copied from app/db at the time of this migration, so later
# model changes cannot silently change what this migration creates.
EMBEDDING_DIM = 768
EMPTY_ARRAY = sa.text("'{}'")


def _id() -> sa.Column[int]:
    return sa.Column("id", sa.Integer(), sa.Identity(always=True), primary_key=True)


def _roles(name: str) -> sa.Column[list[str]]:
    return sa.Column(name, postgresql.ARRAY(sa.Text()), server_default=EMPTY_ARRAY, nullable=False)


def _created_at() -> sa.Column[object]:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "users",
        _id(),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        _roles("roles"),
    )
    op.create_table(
        "documents",
        _id(),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("doc_type", sa.Text(), nullable=False),
        _roles("allowed_roles"),
        sa.Column("sensitivity", sa.Text(), nullable=False),
        sa.Column("label_status", sa.Text(), server_default=sa.text("'suggested'"), nullable=False),
        sa.Column("suggested_by", sa.Text(), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "label_status IN ('suggested', 'approved', 'rejected')", name="label_status_valid"
        ),
    )
    op.create_table(
        "chunks",
        _id(),
        sa.Column(
            "document_id",
            sa.Integer(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("content_masked", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(EMBEDDING_DIM), nullable=False),
        _roles("allowed_roles"),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.UniqueConstraint("document_id", "chunk_index"),
    )
    op.create_table(
        "pii_vault",
        _id(),
        sa.Column(
            "chunk_id", sa.Integer(), sa.ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("placeholder", sa.Text(), nullable=False),
        sa.Column("original_value_encrypted", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("chunk_id", "placeholder"),
    )
    op.create_table(
        "audit_log",
        _id(),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("task_type", sa.Text(), nullable=False),
        sa.Column("question_masked", sa.Text(), nullable=False),
        sa.Column(
            "retrieved_chunk_ids",
            postgresql.ARRAY(sa.Integer()),
            server_default=EMPTY_ARRAY,
            nullable=False,
        ),
        sa.Column("template_id", sa.Integer(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("est_cost_gbp", sa.Numeric(precision=10, scale=6), nullable=True),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        _created_at(),
        sa.CheckConstraint(
            "task_type IN ('ask', 'draft_email', 'summarise', 'rewrite', 'proposal', 'memo')",
            name="task_type_valid",
        ),
    )


def downgrade() -> None:
    for table in ("audit_log", "pii_vault", "chunks", "documents", "users"):
        op.drop_table(table)
    # The vector extension stays: db/init/10-bootstrap.sh created it as superuser,
    # and safedocs_owner may not drop it.
