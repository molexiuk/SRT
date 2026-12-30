"""Add security classification and ownership metadata columns to workflow/task tables.

Revision ID: 0005_workflow_security_fields
Revises: 0004_enable_rls
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0005_workflow_security_fields"
down_revision = "0004_enable_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    exec_script(
        op.get_bind(),
        """
ALTER TABLE workflow_instances
    ADD COLUMN IF NOT EXISTS requester_user_id UUID,
    ADD COLUMN IF NOT EXISTS legal_entity_id UUID,
    ADD COLUMN IF NOT EXISTS sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    ADD COLUMN IF NOT EXISTS barrier_tags TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE task_instances
    ADD COLUMN IF NOT EXISTS sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL';
""",
    )


def downgrade() -> None:
    exec_script(
        op.get_bind(),
        """
ALTER TABLE task_instances
    DROP COLUMN IF EXISTS sensitivity_tier;

ALTER TABLE workflow_instances
    DROP COLUMN IF EXISTS barrier_tags,
    DROP COLUMN IF EXISTS sensitivity_tier,
    DROP COLUMN IF EXISTS legal_entity_id,
    DROP COLUMN IF EXISTS requester_user_id;
""",
    )
