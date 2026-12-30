"""Enable fail-closed PostgreSQL Row-Level Security (RLS) for document-service.

Revision ID: 0004_enable_rls
Revises: 0003_tenant_composite_keys
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0004_enable_rls"
down_revision = "0003_tenant_composite_keys"
branch_labels = None
depends_on = None

RLS_TABLES = (
    "documents",
    "allowed_file_formats",
    "document_types",
    "client_upload_links",
)


def _upgrade_sql() -> str:
    stmts = [
        f"""
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON {t};
CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
"""
        for t in RLS_TABLES
    ]
    # Narrow read-only policy enabling unauthenticated capability-token lookup by exact SHA-256 hash
    stmts.append("""
DROP POLICY IF EXISTS upload_link_token_lookup ON client_upload_links;
CREATE POLICY upload_link_token_lookup ON client_upload_links
    FOR SELECT
    USING (token_hash = NULLIF(current_setting('app.upload_token_hash', true), ''));
""")
    return "\n".join(stmts)


def _downgrade_sql() -> str:
    stmts = ["DROP POLICY IF EXISTS upload_link_token_lookup ON client_upload_links;"]
    for t in RLS_TABLES:
        stmts.append(f"""
DROP POLICY IF EXISTS tenant_isolation ON {t};
ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {t} DISABLE ROW LEVEL SECURITY;
""")
    return "\n".join(stmts)


def upgrade() -> None:
    exec_script(op.get_bind(), _upgrade_sql())


def downgrade() -> None:
    exec_script(op.get_bind(), _downgrade_sql())
