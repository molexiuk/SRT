"""Add tenant_id multi-tenancy columns and indexes for workflow-task-service (ADR 0009 Phase B).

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
ALTER TABLE outbox_events ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
CREATE INDEX IF NOT EXISTS idx_outbox_tenant_pending ON outbox_events (tenant_id, created_at) WHERE status = 'PENDING';

ALTER TABLE inbox_processed_events ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

ALTER TABLE workflow_instances ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE task_instances ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE task_dependencies ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE task_approvals ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE verified_doc_refs ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

CREATE INDEX IF NOT EXISTS idx_wf_instances_tenant_req ON workflow_instances (tenant_id, request_id);
CREATE INDEX IF NOT EXISTS idx_task_instances_tenant_queue ON task_instances (tenant_id, owner_queue_id, status);
CREATE INDEX IF NOT EXISTS idx_verified_docs_tenant_req ON verified_doc_refs (tenant_id, request_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_verified_docs_tenant_req;
DROP INDEX IF EXISTS idx_task_instances_tenant_queue;
DROP INDEX IF EXISTS idx_wf_instances_tenant_req;

ALTER TABLE verified_doc_refs DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE task_approvals DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE task_dependencies DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE task_instances DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE workflow_instances DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
