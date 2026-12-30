"""Add tenant_id multi-tenancy columns and indexes for notification-service (ADR 0009 Phase B).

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
ALTER TABLE inbox_processed_events ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

ALTER TABLE notifications ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
CREATE INDEX IF NOT EXISTS idx_notif_tenant_created ON notifications (tenant_id, created_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_notif_tenant_created;
ALTER TABLE notifications DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
