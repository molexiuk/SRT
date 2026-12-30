"""Initial baseline schema for audit-service.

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
CREATE TABLE IF NOT EXISTS inbox_processed_events (
    event_id       UUID PRIMARY KEY,
    routing_key    VARCHAR(128) NOT NULL,
    consumer_name  VARCHAR(100) NOT NULL,
    processed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id UUID PRIMARY KEY,
    partition_month CHAR(7) NOT NULL,
    sequence_no BIGINT NOT NULL,
    event_id UUID NOT NULL,
    event_type VARCHAR(96) NOT NULL,
    source_service VARCHAR(64) NOT NULL,
    actor_user_id UUID NOT NULL,
    on_behalf_of_user_id UUID,
    resource_type VARCHAR(48) NOT NULL,
    resource_id VARCHAR(128),
    outcome VARCHAR(16) NOT NULL,
    sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    diff_summary JSONB,
    correlation_id UUID NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL,
    prev_entry_hash CHAR(64) NOT NULL,
    entry_hash CHAR(64) NOT NULL,
    UNIQUE (partition_month, sequence_no)
);
CREATE INDEX IF NOT EXISTS idx_audit_res ON audit_events (resource_id, occurred_at DESC);
REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM PUBLIC;
CREATE OR REPLACE FUNCTION prevent_audit_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_events is append-only (operation % blocked)', TG_OP;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_audit_no_update_delete ON audit_events;
CREATE TRIGGER trg_audit_no_update_delete
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_mutation();
DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_events;
CREATE TRIGGER trg_audit_no_truncate
    BEFORE TRUNCATE ON audit_events
    FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_mutation();
"""

DOWNGRADE_SQL = """
DROP TRIGGER IF EXISTS trg_audit_no_update_delete ON audit_events;
DROP TRIGGER IF EXISTS trg_audit_no_truncate ON audit_events;
DROP TABLE IF EXISTS audit_events CASCADE;
DROP FUNCTION IF EXISTS prevent_audit_mutation();
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
