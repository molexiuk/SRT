"""Enable fail-closed PostgreSQL Row-Level Security (RLS) for org-entitlement-service.

Revision ID: 0004_enable_rls
Revises: 0002_add_multi_tenancy
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0004_enable_rls"
down_revision = "0002_add_multi_tenancy"
branch_labels = None
depends_on = None

RLS_TABLES = (
    "tenant_memberships",
    "org_units",
    "org_unit_closure",
    "teams",
    "work_queues",
    "team_memberships",
    "queue_access_grants",
    "roles",
    "role_assignments",
    "user_barrier_clearances",
    "delegations",
)


def _upgrade_sql() -> str:
    stmts = []
    for t in RLS_TABLES:
        stmts.append(f"""
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON {t};
CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
""")
    return "\n".join(stmts)


def _downgrade_sql() -> str:
    stmts = []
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
