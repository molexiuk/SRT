"""Add tenant_id multi-tenancy columns and indexes for request-service (ADR 0009 Phase B).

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

ALTER TABLE service_requests ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE request_assignment_history ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE request_comments ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE request_links ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE reassignment_reason_codes ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE idempotency_keys ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

CREATE INDEX IF NOT EXISTS idx_sr_tenant_queue_status ON service_requests (tenant_id, owner_queue_id, status, sla_due_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_sr_tenant_request_number ON service_requests (tenant_id, request_number);
CREATE INDEX IF NOT EXISTS idx_req_hist_tenant_req ON request_assignment_history (tenant_id, request_id);
CREATE INDEX IF NOT EXISTS idx_req_comments_tenant_req ON request_comments (tenant_id, request_id);
CREATE INDEX IF NOT EXISTS idx_req_links_tenant_req ON request_links (tenant_id, request_id);
CREATE INDEX IF NOT EXISTS idx_reason_codes_tenant ON reassignment_reason_codes (tenant_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_reason_codes_tenant;
DROP INDEX IF EXISTS idx_req_links_tenant_req;
DROP INDEX IF EXISTS idx_req_comments_tenant_req;
DROP INDEX IF EXISTS idx_req_hist_tenant_req;
DROP INDEX IF EXISTS idx_sr_tenant_request_number;
DROP INDEX IF EXISTS idx_sr_tenant_queue_status;

ALTER TABLE idempotency_keys DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE reassignment_reason_codes DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE request_links DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE request_comments DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE request_assignment_history DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE service_requests DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
