"""Initial baseline schema for org-entitlement-service.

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

CREATE TABLE IF NOT EXISTS org_units (
    id UUID PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(200) NOT NULL,
    node_type VARCHAR(32) NOT NULL, parent_id UUID, legal_entity_id UUID,
    region_code VARCHAR(16), timezone VARCHAR(64) NOT NULL DEFAULT 'UTC',
    default_barrier_tags TEXT[] NOT NULL DEFAULT '{}', active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS org_unit_closure (
    ancestor_id UUID NOT NULL, descendant_id UUID NOT NULL, depth INTEGER NOT NULL,
    PRIMARY KEY (ancestor_id, descendant_id)
);
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY, external_subject VARCHAR(200) NOT NULL UNIQUE, employee_id VARCHAR(64),
    email VARCHAR(255) NOT NULL UNIQUE, display_name VARCHAR(200) NOT NULL,
    primary_org_unit_id UUID NOT NULL, policy_epoch BIGINT NOT NULL DEFAULT 1,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS teams (
    id UUID PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(200) NOT NULL,
    org_unit_id UUID NOT NULL, manager_user_id UUID, active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS work_queues (
    id UUID PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(200) NOT NULL,
    team_id UUID NOT NULL, org_unit_id UUID NOT NULL, region_code VARCHAR(16),
    legal_entity_id UUID, acceptance_mode VARCHAR(24) NOT NULL DEFAULT 'DIRECT',
    assignment_mode VARCHAR(24) NOT NULL DEFAULT 'PULL',
    cleared_barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    max_sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'CONFIDENTIAL',
    business_calendar_code VARCHAR(32) NOT NULL DEFAULT 'GLOBAL', active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS team_memberships (
    user_id UUID NOT NULL, team_id UUID NOT NULL, is_primary BOOLEAN DEFAULT FALSE,
    member_role VARCHAR(24) NOT NULL, PRIMARY KEY (user_id, team_id)
);
CREATE TABLE IF NOT EXISTS queue_access_grants (
    id UUID PRIMARY KEY, queue_id UUID NOT NULL, principal_type VARCHAR(16) NOT NULL,
    principal_id UUID NOT NULL, queue_role VARCHAR(24) NOT NULL,
    UNIQUE (queue_id, principal_type, principal_id, queue_role)
);
CREATE TABLE IF NOT EXISTS roles (
    id UUID PRIMARY KEY, code VARCHAR(64) NOT NULL UNIQUE, name VARCHAR(160) NOT NULL,
    permissions TEXT[] NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS role_assignments (
    id UUID PRIMARY KEY, user_id UUID NOT NULL, role_id UUID NOT NULL,
    scope_org_unit_id UUID, scope_level VARCHAR(16) NOT NULL DEFAULT 'SELF',
    allowed_legal_entities UUID[] NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS user_barrier_clearances (
    id UUID PRIMARY KEY, user_id UUID NOT NULL, barrier_code VARCHAR(64) NOT NULL,
    justification TEXT NOT NULL, valid_until TIMESTAMPTZ, revoked_at TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS delegations (
    id UUID PRIMARY KEY,
    delegator_user_id UUID NOT NULL REFERENCES users(id),
    delegate_user_id UUID NOT NULL REFERENCES users(id),
    scope_type VARCHAR(24) NOT NULL DEFAULT 'ALL' CHECK (scope_type IN ('ALL','QUEUE','APPROVALS')),
    reason TEXT,
    valid_from TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_until TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_by_user_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (delegator_user_id <> delegate_user_id),
    CHECK (valid_until > valid_from)
);
CREATE INDEX IF NOT EXISTS idx_delegations_active ON delegations (delegator_user_id, valid_until) WHERE revoked_at IS NULL;
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS delegations CASCADE;
DROP TABLE IF EXISTS user_barrier_clearances CASCADE;
DROP TABLE IF EXISTS role_assignments CASCADE;
DROP TABLE IF EXISTS roles CASCADE;
DROP TABLE IF EXISTS queue_access_grants CASCADE;
DROP TABLE IF EXISTS team_memberships CASCADE;
DROP TABLE IF EXISTS work_queues CASCADE;
DROP TABLE IF EXISTS teams CASCADE;
DROP TABLE IF EXISTS users CASCADE;
DROP TABLE IF EXISTS org_unit_closure CASCADE;
DROP TABLE IF EXISTS org_units CASCADE;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
