"""Add tenant_id multi-tenancy columns and indexes for catalog-config-service (ADR 0009 Phase B).

Revision ID: 0002_add_multi_tenancy
Revises: 0001_initial_schema
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0002_add_multi_tenancy"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
CREATE INDEX IF NOT EXISTS idx_outbox_tenant_pending ON outbox_events (tenant_id, created_at) WHERE status = 'PENDING';

ALTER TABLE request_types ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE form_schema_versions ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE workflow_template_versions ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE sla_policies ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE routing_rules ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE business_calendars ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE business_calendar_holidays ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

CREATE INDEX IF NOT EXISTS idx_request_types_tenant ON request_types (tenant_id);
CREATE INDEX IF NOT EXISTS idx_form_schemas_tenant_rt ON form_schema_versions (tenant_id, request_type_code);
CREATE INDEX IF NOT EXISTS idx_wf_templates_tenant_rt ON workflow_template_versions (tenant_id, request_type_code);
CREATE INDEX IF NOT EXISTS idx_sla_policies_tenant ON sla_policies (tenant_id);
CREATE INDEX IF NOT EXISTS idx_routing_rules_tenant_rt ON routing_rules (tenant_id, request_type_code, priority_order);
CREATE INDEX IF NOT EXISTS idx_business_calendars_tenant ON business_calendars (tenant_id);
CREATE INDEX IF NOT EXISTS idx_calendar_holidays_tenant_cal ON business_calendar_holidays (tenant_id, calendar_code);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_calendar_holidays_tenant_cal;
DROP INDEX IF EXISTS idx_business_calendars_tenant;
DROP INDEX IF EXISTS idx_routing_rules_tenant_rt;
DROP INDEX IF EXISTS idx_sla_policies_tenant;
DROP INDEX IF EXISTS idx_wf_templates_tenant_rt;
DROP INDEX IF EXISTS idx_form_schemas_tenant_rt;
DROP INDEX IF EXISTS idx_request_types_tenant;

ALTER TABLE business_calendar_holidays DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE business_calendars DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE routing_rules DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE sla_policies DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE workflow_template_versions DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE form_schema_versions DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE request_types DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
