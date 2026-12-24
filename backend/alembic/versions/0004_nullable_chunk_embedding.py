"""Allow chunks without an embedding yet.

Ingest stores masked chunks before any embedding provider exists; the embedding is
added later. NULL means "not embedded yet", which is clearer than a placeholder
vector that looks like a real one.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding DROP NOT NULL")


def downgrade() -> None:
    # Chunks without an embedding cannot satisfy NOT NULL again; remove them first.
    op.execute("DELETE FROM chunks WHERE embedding IS NULL")
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding SET NOT NULL")
