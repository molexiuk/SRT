"""Add tenant_id multi-tenancy columns and indexes for audit-service (ADR 0009 Phase B).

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

-- Metadata-only column add on PostgreSQL 11+: does not fire append-only row UPDATE triggers
-- and leaves all existing entry_hash / prev_entry_hash values untouched.
ALTER TABLE audit_events ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE audit_events DROP CONSTRAINT IF EXISTS audit_events_partition_month_sequence_no_key;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'audit_events_tenant_month_seq_key') THEN
        ALTER TABLE audit_events ADD CONSTRAINT audit_events_tenant_month_seq_key UNIQUE (tenant_id, partition_month, sequence_no);
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_audit_tenant_res ON audit_events (tenant_id, resource_id, occurred_at DESC);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_audit_tenant_res;
ALTER TABLE audit_events DROP CONSTRAINT IF EXISTS audit_events_tenant_month_seq_key;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'audit_events_partition_month_sequence_no_key') THEN
        ALTER TABLE audit_events ADD CONSTRAINT audit_events_partition_month_sequence_no_key UNIQUE (partition_month, sequence_no);
    END IF;
END $$;
ALTER TABLE audit_events DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
