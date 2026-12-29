"""Initial baseline schema for catalog-config-service.

Idempotent (IF NOT EXISTS / CREATE OR REPLACE) so existing Phase 1
databases and fresh empty databases both migrate cleanly to head.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS outbox_events (
    id                 UUID PRIMARY KEY,
    event_id           UUID NOT NULL UNIQUE,
    routing_key        VARCHAR(128) NOT NULL,
    aggregate_type     VARCHAR(64) NOT NULL,
    aggregate_id       UUID NOT NULL,
    aggregate_version  INTEGER NOT NULL,
    envelope_json      JSONB NOT NULL,
    status             VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts           INTEGER NOT NULL DEFAULT 0,
    last_error         TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events (created_at) WHERE status = 'PENDING';

CREATE TABLE IF NOT EXISTS request_types (
    code VARCHAR(64) PRIMARY KEY, title VARCHAR(200) NOT NULL, description TEXT,
    asset_class_code VARCHAR(48) NOT NULL,
    default_sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    default_barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    active_form_schema_version_id UUID, active_workflow_template_ver_id UUID,
    default_sla_label VARCHAR(64), active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS form_schema_versions (
    id UUID PRIMARY KEY, request_type_code VARCHAR(64) NOT NULL,
    version_number INTEGER NOT NULL, status VARCHAR(20) NOT NULL,
    schema_document JSONB NOT NULL, checksum_sha256 CHAR(64),
    published_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (request_type_code, version_number)
);
CREATE TABLE IF NOT EXISTS workflow_template_versions (
    id UUID PRIMARY KEY, request_type_code VARCHAR(64) NOT NULL,
    version_number INTEGER NOT NULL, status VARCHAR(20) NOT NULL,
    template_document JSONB NOT NULL, checksum_sha256 CHAR(64),
    published_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (request_type_code, version_number)
);
CREATE TABLE IF NOT EXISTS sla_policies (
    id UUID PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE,
    business_calendar_code VARCHAR(32) NOT NULL,
    priority_targets_json JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS routing_rules (
    id UUID PRIMARY KEY, request_type_code VARCHAR(64) NOT NULL,
    priority_order INTEGER NOT NULL, is_catch_all BOOLEAN NOT NULL DEFAULT FALSE,
    condition_ast JSONB NOT NULL, target_queue_id UUID NOT NULL,
    target_team_id UUID NOT NULL, target_org_id UUID NOT NULL,
    acceptance_mode VARCHAR(24) NOT NULL DEFAULT 'DIRECT',
    sla_policy_id UUID NOT NULL, explanation VARCHAR(240) NOT NULL,
    UNIQUE (request_type_code, priority_order)
);
ALTER TABLE form_schema_versions ADD COLUMN IF NOT EXISTS change_summary TEXT;
ALTER TABLE form_schema_versions ADD COLUMN IF NOT EXISTS created_by_user_id UUID;
ALTER TABLE form_schema_versions ADD COLUMN IF NOT EXISTS published_by_user_id UUID;
ALTER TABLE workflow_template_versions ADD COLUMN IF NOT EXISTS change_summary TEXT;
ALTER TABLE workflow_template_versions ADD COLUMN IF NOT EXISTS created_by_user_id UUID;
ALTER TABLE workflow_template_versions ADD COLUMN IF NOT EXISTS published_by_user_id UUID;
CREATE TABLE IF NOT EXISTS business_calendars (
    code VARCHAR(32) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    timezone VARCHAR(64) NOT NULL DEFAULT 'UTC',
    work_days INTEGER[] NOT NULL DEFAULT '{1,2,3,4,5}',
    open_hour INTEGER NOT NULL DEFAULT 8 CHECK (open_hour >= 0 AND open_hour <= 23),
    close_hour INTEGER NOT NULL DEFAULT 18 CHECK (close_hour >= 1 AND close_hour <= 24),
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS business_calendar_holidays (
    id UUID PRIMARY KEY,
    calendar_code VARCHAR(32) NOT NULL REFERENCES business_calendars(code) ON DELETE CASCADE,
    holiday_date DATE NOT NULL,
    label VARCHAR(160) NOT NULL,
    UNIQUE (calendar_code, holiday_date)
);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS business_calendar_holidays CASCADE;
DROP TABLE IF EXISTS business_calendars CASCADE;
DROP TABLE IF EXISTS routing_rules CASCADE;
DROP TABLE IF EXISTS sla_policies CASCADE;
DROP TABLE IF EXISTS workflow_template_versions CASCADE;
DROP TABLE IF EXISTS form_schema_versions CASCADE;
DROP TABLE IF EXISTS request_types CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
