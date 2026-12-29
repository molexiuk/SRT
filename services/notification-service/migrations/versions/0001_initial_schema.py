"""Initial baseline schema for notification-service.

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

CREATE TABLE IF NOT EXISTS notifications (
    id UUID PRIMARY KEY,
    recipient_user_id UUID,
    event_id UUID NOT NULL,
    event_type VARCHAR(96) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    title VARCHAR(240) NOT NULL,
    body TEXT NOT NULL,
    resource_type VARCHAR(32),
    resource_id UUID,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notif_created ON notifications (created_at DESC);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS notifications CASCADE;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
