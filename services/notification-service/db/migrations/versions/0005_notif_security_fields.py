"""Add sensitivity_tier, barrier_tags, and recipient lookup indexes to notifications.

Revision ID: 0005_notif_security_fields
Revises: 0004_enable_rls
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0005_notif_security_fields"
down_revision = "0004_enable_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    exec_script(
        op.get_bind(),
        """
ALTER TABLE notifications
    ADD COLUMN IF NOT EXISTS sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    ADD COLUMN IF NOT EXISTS barrier_tags TEXT[] NOT NULL DEFAULT '{}';

CREATE INDEX IF NOT EXISTS idx_notifications_tenant_recipient_created
    ON notifications (tenant_id, recipient_user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_notifications_tenant_recipient_unread
    ON notifications (tenant_id, recipient_user_id)
    WHERE is_read = FALSE;
""",
    )


def downgrade() -> None:
    exec_script(
        op.get_bind(),
        """
DROP INDEX IF EXISTS idx_notifications_tenant_recipient_unread;
DROP INDEX IF EXISTS idx_notifications_tenant_recipient_created;
ALTER TABLE notifications
    DROP COLUMN IF EXISTS barrier_tags,
    DROP COLUMN IF EXISTS sensitivity_tier;
""",
    )
