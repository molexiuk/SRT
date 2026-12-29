"""Convert task_number unique key to tenant-scoped composite key for workflow-task-service (ADR 0009 Phase C).

Revision ID: 0003_tenant_composite_keys
Revises: 0002_add_multi_tenancy
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0003_tenant_composite_keys"
down_revision = "0002_add_multi_tenancy"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE task_instances DROP CONSTRAINT IF EXISTS task_instances_task_number_key;
ALTER TABLE task_instances ADD CONSTRAINT task_instances_tenant_task_number_key UNIQUE (tenant_id, task_number);
"""

DOWNGRADE_SQL = """
ALTER TABLE task_instances DROP CONSTRAINT IF EXISTS task_instances_tenant_task_number_key;
ALTER TABLE task_instances ADD CONSTRAINT task_instances_task_number_key UNIQUE (task_number);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
