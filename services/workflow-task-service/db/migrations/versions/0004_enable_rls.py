"""Enable fail-closed PostgreSQL Row-Level Security (RLS) for workflow-task-service.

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
    "workflow_instances",
    "task_instances",
    "task_dependencies",
    "task_approvals",
    "verified_doc_refs",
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
    # Narrow read-only policy enabling Temporal activities to resolve tenant_id by exact request_id
    stmts.append("""
DROP POLICY IF EXISTS wf_request_tenant_lookup ON workflow_instances;
CREATE POLICY wf_request_tenant_lookup ON workflow_instances
    FOR SELECT
    USING (request_id = NULLIF(current_setting('app.lookup_request_id', true), '')::uuid);
""")
    return "\n".join(stmts)


def _downgrade_sql() -> str:
    stmts = ["DROP POLICY IF EXISTS wf_request_tenant_lookup ON workflow_instances;"]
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
