"""Grants for safedocs_app and row-level security on documents and chunks.

The roles themselves are created once by db/init/10-bootstrap.sh (that needs the
superuser); this migration runs as safedocs_owner. The SQL is written out in full,
not generated, so it can be reviewed line by line.

Per request the API sets the user's roles inside its transaction with
    SELECT set_config('app.user_roles', 'hr,staff', true)
and the policies compare them with allowed_roles. Unset or empty matches nothing.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UPGRADE = [
    # Least privilege for now: the API reads, and writes only audit rows. Write access
    # to documents and chunks arrives with ingestion and label review, with policies.
    "GRANT USAGE ON SCHEMA public TO safedocs_app",
    "GRANT SELECT ON users, documents, chunks, pii_vault TO safedocs_app",
    "GRANT INSERT ON audit_log TO safedocs_app",
    # FORCE makes RLS apply to the table owner as well.
    "ALTER TABLE documents ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE documents FORCE ROW LEVEL SECURITY",
    "ALTER TABLE chunks ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE chunks FORCE ROW LEVEL SECURITY",
    # The API sees approved documents whose roles overlap the user's roles.
    """
    CREATE POLICY documents_app_read ON documents
      FOR SELECT TO safedocs_app
      USING (
        label_status = 'approved'
        AND allowed_roles && string_to_array(current_setting('app.user_roles', true), ',')
      )
    """,
    # Chunks need matching roles AND an approved parent document.
    """
    CREATE POLICY chunks_app_read ON chunks
      FOR SELECT TO safedocs_app
      USING (
        allowed_roles && string_to_array(current_setting('app.user_roles', true), ',')
        AND EXISTS (
          SELECT 1 FROM documents d
          WHERE d.id = chunks.document_id AND d.label_status = 'approved'
        )
      )
    """,
    # The owner runs migrations and seeding; the API never connects as the owner.
    """
    CREATE POLICY documents_owner_all ON documents
      FOR ALL TO safedocs_owner USING (true) WITH CHECK (true)
    """,
    """
    CREATE POLICY chunks_owner_all ON chunks
      FOR ALL TO safedocs_owner USING (true) WITH CHECK (true)
    """,
]

DOWNGRADE = [
    "DROP POLICY chunks_owner_all ON chunks",
    "DROP POLICY documents_owner_all ON documents",
    "DROP POLICY chunks_app_read ON chunks",
    "DROP POLICY documents_app_read ON documents",
    "ALTER TABLE chunks NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE chunks DISABLE ROW LEVEL SECURITY",
    "ALTER TABLE documents NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE documents DISABLE ROW LEVEL SECURITY",
    "REVOKE INSERT ON audit_log FROM safedocs_app",
    "REVOKE SELECT ON users, documents, chunks, pii_vault FROM safedocs_app",
    "REVOKE USAGE ON SCHEMA public FROM safedocs_app",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
