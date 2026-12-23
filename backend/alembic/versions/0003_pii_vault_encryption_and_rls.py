"""PII vault: nonce and key version columns, and row-level security.

Each original is encrypted with AES-256-GCM; the random nonce is stored next to the
ciphertext and key_version names the key it was encrypted with, so the key can be
rotated later. Nothing writes to pii_vault before this migration, so the new
NOT NULL nonce column needs no backfill.

The API sees a vault row only when it can see the row's chunk. The policy's
subquery on chunks is itself filtered by the chunks policy (RLS applies inside
policy expressions), so the vault inherits the chunk rules: matching roles and an
approved document. The API keeps SELECT only; the owner (ingest) writes.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = [
    "ALTER TABLE pii_vault ADD COLUMN nonce bytea NOT NULL",
    "ALTER TABLE pii_vault ADD COLUMN key_version integer NOT NULL DEFAULT 1",
    "ALTER TABLE pii_vault ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE pii_vault FORCE ROW LEVEL SECURITY",
    """
    CREATE POLICY pii_vault_app_read ON pii_vault
      FOR SELECT TO safedocs_app
      USING (EXISTS (SELECT 1 FROM chunks c WHERE c.id = pii_vault.chunk_id))
    """,
    """
    CREATE POLICY pii_vault_owner_all ON pii_vault
      FOR ALL TO safedocs_owner USING (true) WITH CHECK (true)
    """,
]

DOWNGRADE = [
    "DROP POLICY pii_vault_owner_all ON pii_vault",
    "DROP POLICY pii_vault_app_read ON pii_vault",
    "ALTER TABLE pii_vault NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE pii_vault DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE pii_vault DROP COLUMN key_version",
    "ALTER TABLE pii_vault DROP COLUMN nonce",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
