"""Convert single-column keys to tenant-scoped composite keys for catalog-config-service (ADR 0009 Phase C).

Revision ID: 0003_tenant_composite_keys
Revises: 0002_add_multi_tenancy
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0003_tenant_composite_keys"
down_revision = "0002_add_multi_tenancy"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE business_calendar_holidays DROP CONSTRAINT IF EXISTS business_calendar_holidays_calendar_code_fkey;
ALTER TABLE business_calendar_holidays DROP CONSTRAINT IF EXISTS business_calendar_holidays_calendar_code_holiday_date_key;
ALTER TABLE business_calendars DROP CONSTRAINT IF EXISTS business_calendars_pkey;
ALTER TABLE business_calendars ADD CONSTRAINT business_calendars_pkey PRIMARY KEY (tenant_id, code);
ALTER TABLE business_calendar_holidays
    ADD CONSTRAINT business_calendar_holidays_tenant_cal_fkey
    FOREIGN KEY (tenant_id, calendar_code) REFERENCES business_calendars(tenant_id, code) ON DELETE CASCADE;
ALTER TABLE business_calendar_holidays
    ADD CONSTRAINT business_calendar_holidays_tenant_cal_date_key
    UNIQUE (tenant_id, calendar_code, holiday_date);

ALTER TABLE request_types DROP CONSTRAINT IF EXISTS request_types_pkey;
ALTER TABLE request_types ADD CONSTRAINT request_types_pkey PRIMARY KEY (tenant_id, code);

ALTER TABLE form_schema_versions DROP CONSTRAINT IF EXISTS form_schema_versions_request_type_code_version_number_key;
ALTER TABLE form_schema_versions
    ADD CONSTRAINT form_schema_versions_tenant_rt_ver_key
    UNIQUE (tenant_id, request_type_code, version_number);

ALTER TABLE workflow_template_versions DROP CONSTRAINT IF EXISTS workflow_template_versions_request_type_code_version_number_key;
ALTER TABLE workflow_template_versions
    ADD CONSTRAINT workflow_template_versions_tenant_rt_ver_key
    UNIQUE (tenant_id, request_type_code, version_number);

ALTER TABLE sla_policies DROP CONSTRAINT IF EXISTS sla_policies_code_key;
ALTER TABLE sla_policies ADD CONSTRAINT sla_policies_tenant_code_key UNIQUE (tenant_id, code);

ALTER TABLE routing_rules DROP CONSTRAINT IF EXISTS routing_rules_request_type_code_priority_order_key;
ALTER TABLE routing_rules
    ADD CONSTRAINT routing_rules_tenant_rt_prio_key
    UNIQUE (tenant_id, request_type_code, priority_order);
"""

DOWNGRADE_SQL = """
ALTER TABLE routing_rules DROP CONSTRAINT IF EXISTS routing_rules_tenant_rt_prio_key;
ALTER TABLE routing_rules
    ADD CONSTRAINT routing_rules_request_type_code_priority_order_key
    UNIQUE (request_type_code, priority_order);

ALTER TABLE sla_policies DROP CONSTRAINT IF EXISTS sla_policies_tenant_code_key;
ALTER TABLE sla_policies ADD CONSTRAINT sla_policies_code_key UNIQUE (code);

ALTER TABLE workflow_template_versions DROP CONSTRAINT IF EXISTS workflow_template_versions_tenant_rt_ver_key;
ALTER TABLE workflow_template_versions
    ADD CONSTRAINT workflow_template_versions_request_type_code_version_number_key
    UNIQUE (request_type_code, version_number);

ALTER TABLE form_schema_versions DROP CONSTRAINT IF EXISTS form_schema_versions_tenant_rt_ver_key;
ALTER TABLE form_schema_versions
    ADD CONSTRAINT form_schema_versions_request_type_code_version_number_key
    UNIQUE (request_type_code, version_number);

ALTER TABLE request_types DROP CONSTRAINT IF EXISTS request_types_pkey;
ALTER TABLE request_types ADD CONSTRAINT request_types_pkey PRIMARY KEY (code);

ALTER TABLE business_calendar_holidays DROP CONSTRAINT IF EXISTS business_calendar_holidays_tenant_cal_date_key;
ALTER TABLE business_calendar_holidays DROP CONSTRAINT IF EXISTS business_calendar_holidays_tenant_cal_fkey;
ALTER TABLE business_calendars DROP CONSTRAINT IF EXISTS business_calendars_pkey;
ALTER TABLE business_calendars ADD CONSTRAINT business_calendars_pkey PRIMARY KEY (code);
ALTER TABLE business_calendar_holidays
    ADD CONSTRAINT business_calendar_holidays_calendar_code_fkey
    FOREIGN KEY (calendar_code) REFERENCES business_calendars(code) ON DELETE CASCADE;
ALTER TABLE business_calendar_holidays
    ADD CONSTRAINT business_calendar_holidays_calendar_code_holiday_date_key
    UNIQUE (calendar_code, holiday_date);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
