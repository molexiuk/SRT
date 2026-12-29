"""Initial baseline schema for request-service.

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

CREATE TABLE IF NOT EXISTS inbox_processed_events (
    event_id       UUID PRIMARY KEY,
    routing_key    VARCHAR(128) NOT NULL,
    consumer_name  VARCHAR(100) NOT NULL,
    processed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE SEQUENCE IF NOT EXISTS sr_number_seq START 1001;

CREATE TABLE IF NOT EXISTS service_requests (
    id UUID PRIMARY KEY,
    request_number VARCHAR(32) NOT NULL UNIQUE,
    request_type_code VARCHAR(64) NOT NULL,
    asset_class_code VARCHAR(48) NOT NULL,
    form_schema_version_id UUID NOT NULL,
    workflow_template_ver_id UUID,
    title VARCHAR(240) NOT NULL,
    status VARCHAR(32) NOT NULL,
    acceptance_status VARCHAR(24) NOT NULL DEFAULT 'NONE',
    priority VARCHAR(16) NOT NULL,
    requester_user_id UUID NOT NULL,
    requester_org_id UUID NOT NULL,
    owner_org_id UUID NOT NULL,
    owner_team_id UUID NOT NULL,
    owner_queue_id UUID NOT NULL,
    assignee_user_id UUID,
    previous_owner_team_ids UUID[] NOT NULL DEFAULT '{}',
    visited_queue_ids UUID[] NOT NULL DEFAULT '{}',
    matched_routing_rule_id UUID,
    matched_rule_explanation TEXT,
    legal_entity_id UUID NOT NULL,
    region_code VARCHAR(16),
    counterparty_id VARCHAR(128),
    account_code VARCHAR(64),
    trade_id VARCHAR(128),
    isin VARCHAR(32),
    settlement_date DATE,
    currency CHAR(3),
    notional_amount NUMERIC(24,6),
    settlement_venue VARCHAR(32),
    ccp_venue VARCHAR(32),
    payload_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    reassignment_count INTEGER NOT NULL DEFAULT 0,
    ping_pong_alert BOOLEAN NOT NULL DEFAULT FALSE,
    escalated BOOLEAN NOT NULL DEFAULT FALSE,
    sla_due_at TIMESTAMPTZ,
    ola_due_at TIMESTAMPTZ,
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sr_queue_status ON service_requests (owner_queue_id, status, sla_due_at);
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS account_code VARCHAR(64);
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS sla_warning_pct INTEGER NOT NULL DEFAULT 0;
ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS sla_breached_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_sr_account_code ON service_requests (account_code);
CREATE TABLE IF NOT EXISTS request_assignment_history (
    id UUID PRIMARY KEY, request_id UUID NOT NULL,
    event_kind VARCHAR(24) NOT NULL,
    from_queue_id UUID, from_team_id UUID, from_assignee_id UUID,
    to_queue_id UUID NOT NULL, to_team_id UUID NOT NULL, to_assignee_id UUID,
    reason_code VARCHAR(48), handoff_note TEXT, task_cascade_policy VARCHAR(32),
    actor_user_id UUID NOT NULL, on_behalf_of_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS request_comments (
    id UUID PRIMARY KEY, request_id UUID NOT NULL,
    author_user_id UUID NOT NULL, author_name VARCHAR(200),
    visibility VARCHAR(20) NOT NULL CHECK (visibility IN ('PUBLIC','INTERNAL_OPS')),
    body TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS request_links (
    id UUID PRIMARY KEY, request_id UUID NOT NULL,
    link_type VARCHAR(24) NOT NULL, target_request_id UUID,
    external_system VARCHAR(64), external_ref_id VARCHAR(128),
    created_by_user_id UUID NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS reassignment_reason_codes (
    code VARCHAR(64) PRIMARY KEY,
    label VARCHAR(160) NOT NULL,
    description TEXT,
    sort_order INTEGER NOT NULL DEFAULT 100,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    idempotency_key VARCHAR(128) NOT NULL, actor_user_id UUID NOT NULL,
    endpoint_key VARCHAR(160) NOT NULL, response_json JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (idempotency_key, actor_user_id, endpoint_key)
);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS idempotency_keys CASCADE;
DROP TABLE IF EXISTS reassignment_reason_codes CASCADE;
DROP TABLE IF EXISTS request_links CASCADE;
DROP TABLE IF EXISTS request_comments CASCADE;
DROP TABLE IF EXISTS request_assignment_history CASCADE;
DROP TABLE IF EXISTS service_requests CASCADE;
DROP SEQUENCE IF EXISTS sr_number_seq;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
