"""Add tenant_id multi-tenancy columns and indexes for customer-service (ADR 0009 Phase B).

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

ALTER TABLE customers ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE customer_accounts ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE customer_contacts ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE customer_external_refs ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

CREATE INDEX IF NOT EXISTS idx_customers_tenant_kind ON customers (tenant_id, customer_kind, display_name);
CREATE INDEX IF NOT EXISTS idx_cust_accounts_tenant_cust ON customer_accounts (tenant_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_cust_contacts_tenant_cust ON customer_contacts (tenant_id, customer_id);
CREATE INDEX IF NOT EXISTS idx_cust_ext_refs_tenant_entity ON customer_external_refs (tenant_id, entity_kind, entity_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_cust_ext_refs_tenant_entity;
DROP INDEX IF EXISTS idx_cust_contacts_tenant_cust;
DROP INDEX IF EXISTS idx_cust_accounts_tenant_cust;
DROP INDEX IF EXISTS idx_customers_tenant_kind;

ALTER TABLE customer_external_refs DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE customer_contacts DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE customer_accounts DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE customers DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
