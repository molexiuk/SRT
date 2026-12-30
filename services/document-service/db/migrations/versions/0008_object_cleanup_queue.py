"""Add legal-hold audit columns and RLS-protected object_cleanup_queue + sweeper signals.

Revision ID: 0008_object_cleanup_queue
Revises: 0007_queue_rls_and_signals
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0008_object_cleanup_queue"
down_revision = "0007_queue_rls_and_signals"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE documents ADD COLUMN IF NOT EXISTS legal_hold_reason TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS legal_hold_by_user_id UUID;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS legal_hold_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS object_cleanup_queue (
    id               UUID PRIMARY KEY,
    tenant_id        UUID NOT NULL,
    object_key       VARCHAR(512) NOT NULL,
    reason           VARCHAR(64) NOT NULL,
    attempts         INTEGER NOT NULL DEFAULT 0,
    last_error       TEXT,
    next_attempt_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_obj_cleanup_due ON object_cleanup_queue (tenant_id, next_attempt_at);

CREATE TABLE IF NOT EXISTS object_cleanup_signals (
    tenant_id    UUID PRIMARY KEY,
    signaled_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE OR REPLACE FUNCTION fn_signal_object_cleanup_tenant()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO object_cleanup_signals (tenant_id, signaled_at)
    VALUES (NEW.tenant_id, NOW())
    ON CONFLICT (tenant_id) DO UPDATE SET signaled_at = NOW();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_object_cleanup_signal ON object_cleanup_queue;
CREATE TRIGGER trg_object_cleanup_signal
    AFTER INSERT ON object_cleanup_queue
    FOR EACH ROW EXECUTE FUNCTION fn_signal_object_cleanup_tenant();

ALTER TABLE object_cleanup_queue ENABLE ROW LEVEL SECURITY;
ALTER TABLE object_cleanup_queue FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON object_cleanup_queue;
CREATE POLICY tenant_isolation ON object_cleanup_queue
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
"""

DOWNGRADE_SQL = """
DROP POLICY IF EXISTS tenant_isolation ON object_cleanup_queue;
ALTER TABLE object_cleanup_queue NO FORCE ROW LEVEL SECURITY;
ALTER TABLE object_cleanup_queue DISABLE ROW LEVEL SECURITY;
DROP TRIGGER IF EXISTS trg_object_cleanup_signal ON object_cleanup_queue;
DROP FUNCTION IF EXISTS fn_signal_object_cleanup_tenant();
DROP TABLE IF EXISTS object_cleanup_signals;
DROP INDEX IF EXISTS idx_obj_cleanup_due;
DROP TABLE IF EXISTS object_cleanup_queue;
ALTER TABLE documents DROP COLUMN IF EXISTS legal_hold_at;
ALTER TABLE documents DROP COLUMN IF EXISTS legal_hold_by_user_id;
ALTER TABLE documents DROP COLUMN IF EXISTS legal_hold_reason;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
