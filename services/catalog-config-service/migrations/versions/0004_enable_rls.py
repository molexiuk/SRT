"""Enable fail-closed PostgreSQL Row-Level Security (RLS) for catalog-config-service.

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
    "request_types",
    "form_schema_versions",
    "workflow_template_versions",
    "sla_policies",
    "routing_rules",
    "business_calendars",
    "business_calendar_holidays",
)


def _upgrade_sql() -> str:
    return "\n".join(
        f"""
ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {t} FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON {t};
CREATE POLICY tenant_isolation ON {t}
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
"""
        for t in RLS_TABLES
    )


def _downgrade_sql() -> str:
    return "\n".join(
        f"""
DROP POLICY IF EXISTS tenant_isolation ON {t};
ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY;
ALTER TABLE {t} DISABLE ROW LEVEL SECURITY;
"""
        for t in RLS_TABLES
    )


def upgrade() -> None:
    exec_script(op.get_bind(), _upgrade_sql())


def downgrade() -> None:
    exec_script(op.get_bind(), _downgrade_sql())
