"""Enable FORCE RLS and tenant-composite PK on inbox_processed_events.

Revision ID: 0006_queue_rls_and_signals
Revises: 0005_notif_security_fields
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0006_queue_rls_and_signals"
down_revision = "0005_notif_security_fields"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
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
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
