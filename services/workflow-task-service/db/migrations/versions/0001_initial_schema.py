"""Initial baseline schema for workflow-task-service.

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

CREATE SEQUENCE IF NOT EXISTS task_number_seq START 5001;

CREATE TABLE IF NOT EXISTS workflow_instances (
    id UUID PRIMARY KEY,
    request_id UUID NOT NULL UNIQUE,
    template_version_id UUID NOT NULL,
    temporal_workflow_id VARCHAR(160) NOT NULL UNIQUE,
    temporal_run_id VARCHAR(160),
    status VARCHAR(24) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
ALTER TABLE workflow_instances ADD COLUMN IF NOT EXISTS sla_warning_pct INTEGER NOT NULL DEFAULT 0;
ALTER TABLE workflow_instances ADD COLUMN IF NOT EXISTS sla_breached_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS task_instances (
    id UUID PRIMARY KEY,
    task_number VARCHAR(32) NOT NULL UNIQUE,
    workflow_id UUID NOT NULL REFERENCES workflow_instances(id),
    request_id UUID NOT NULL,
    task_code VARCHAR(64) NOT NULL,
    title VARCHAR(240) NOT NULL,
    task_type VARCHAR(32) NOT NULL,
    status VARCHAR(24) NOT NULL,
    owner_org_id UUID NOT NULL,
    owner_team_id UUID NOT NULL,
    owner_queue_id UUID NOT NULL,
    assignee_user_id UUID,
    completed_by_user_id UUID,
    completed_on_behalf_of UUID,
    distinct_from_task_codes TEXT[] NOT NULL DEFAULT '{}',
    required_document_types TEXT[] NOT NULL DEFAULT '{}',
    on_reject_reopen_code VARCHAR(64),
    barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    external_confirmation_ref VARCHAR(128),
    output_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    attempt_number INTEGER NOT NULL DEFAULT 1,
    due_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    row_version INTEGER NOT NULL DEFAULT 1,
    UNIQUE (workflow_id, task_code)
);
CREATE TABLE IF NOT EXISTS task_dependencies (
    predecessor_task_id UUID NOT NULL REFERENCES task_instances(id),
    successor_task_id UUID NOT NULL REFERENCES task_instances(id),
    PRIMARY KEY (predecessor_task_id, successor_task_id)
);
CREATE TABLE IF NOT EXISTS task_approvals (
    id UUID PRIMARY KEY,
    task_id UUID NOT NULL REFERENCES task_instances(id),
    decision VARCHAR(16) NOT NULL CHECK (decision IN ('APPROVED','REJECTED')),
    maker_user_ids UUID[] NOT NULL DEFAULT '{}',
    checker_user_id UUID NOT NULL,
    checker_on_behalf_of UUID,
    reason_code VARCHAR(64),
    note TEXT,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (NOT (checker_user_id = ANY(maker_user_ids))),
    CHECK (checker_on_behalf_of IS NULL OR NOT (checker_on_behalf_of = ANY(maker_user_ids)))
);
CREATE TABLE IF NOT EXISTS verified_doc_refs (
    request_id UUID NOT NULL,
    document_type VARCHAR(64) NOT NULL,
    document_id UUID NOT NULL,
    verified_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (request_id, document_id)
);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS verified_doc_refs CASCADE;
DROP TABLE IF EXISTS task_approvals CASCADE;
DROP TABLE IF EXISTS task_dependencies CASCADE;
DROP TABLE IF EXISTS task_instances CASCADE;
DROP TABLE IF EXISTS workflow_instances CASCADE;
DROP SEQUENCE IF EXISTS task_number_seq;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
