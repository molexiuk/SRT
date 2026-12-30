"""Enable FORCE RLS on outbox_events and inbox_processed_events plus outbox_tenant_signals.

Revision ID: 0006_queue_rls_and_signals
Revises: 0005_workflow_security_fields
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0006_queue_rls_and_signals"
down_revision = "0005_workflow_security_fields"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS outbox_tenant_signals (
    tenant_id    UUID PRIMARY KEY,
    signaled_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO outbox_tenant_signals (tenant_id)
SELECT DISTINCT tenant_id FROM outbox_events WHERE status = 'PENDING'
ON CONFLICT (tenant_id) DO NOTHING;

CREATE OR REPLACE FUNCTION fn_signal_outbox_tenant()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status = 'PENDING' THEN
        INSERT INTO outbox_tenant_signals (tenant_id, signaled_at)
        VALUES (NEW.tenant_id, NOW())
        ON CONFLICT (tenant_id) DO UPDATE SET signaled_at = NOW();
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_outbox_tenant_signal ON outbox_events;
CREATE TRIGGER trg_outbox_tenant_signal
    AFTER INSERT ON outbox_events
    FOR EACH ROW EXECUTE FUNCTION fn_signal_outbox_tenant();

ALTER TABLE outbox_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE outbox_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON outbox_events;
CREATE POLICY tenant_isolation ON outbox_events
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);

ALTER TABLE inbox_processed_events DROP CONSTRAINT IF EXISTS inbox_processed_events_pkey;
ALTER TABLE inbox_processed_events ADD PRIMARY KEY (tenant_id, consumer_name, event_id);
ALTER TABLE inbox_processed_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE inbox_processed_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON inbox_processed_events;
CREATE POLICY tenant_isolation ON inbox_processed_events
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
"""

DOWNGRADE_SQL = """
DROP POLICY IF EXISTS tenant_isolation ON inbox_processed_events;
ALTER TABLE inbox_processed_events NO FORCE ROW LEVEL SECURITY;
ALTER TABLE inbox_processed_events DISABLE ROW LEVEL SECURITY;
ALTER TABLE inbox_processed_events DROP CONSTRAINT IF EXISTS inbox_processed_events_pkey;
ALTER TABLE inbox_processed_events ADD PRIMARY KEY (event_id);
DROP POLICY IF EXISTS tenant_isolation ON outbox_events;
ALTER TABLE outbox_events NO FORCE ROW LEVEL SECURITY;
ALTER TABLE outbox_events DISABLE ROW LEVEL SECURITY;
DROP TRIGGER IF EXISTS trg_outbox_tenant_signal ON outbox_events;
DROP FUNCTION IF EXISTS fn_signal_outbox_tenant();
DROP TABLE IF EXISTS outbox_tenant_signals;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
