"""Enforce composite (tenant_id, ...) foreign keys across customer_db.

Revision ID: 0006_composite_tenant_fks
Revises: 0005_queue_rls_and_signals
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0006_composite_tenant_fks"
down_revision = "0005_queue_rls_and_signals"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_customers_tenant_id') THEN
        ALTER TABLE customers ADD CONSTRAINT uq_customers_tenant_id UNIQUE (tenant_id, id);
    END IF;
    ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_parent_customer_id_fkey;
    ALTER TABLE customer_accounts DROP CONSTRAINT IF EXISTS customer_accounts_customer_id_fkey;
    ALTER TABLE customer_contacts DROP CONSTRAINT IF EXISTS customer_contacts_customer_id_fkey;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_customers_parent_tenant') THEN
        ALTER TABLE customers
            ADD CONSTRAINT fk_customers_parent_tenant FOREIGN KEY (tenant_id, parent_customer_id)
            REFERENCES customers (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_cust_accts_customer_tenant') THEN
        ALTER TABLE customer_accounts
            ADD CONSTRAINT fk_cust_accts_customer_tenant FOREIGN KEY (tenant_id, customer_id)
            REFERENCES customers (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_cust_contacts_cust_tenant') THEN
        ALTER TABLE customer_contacts
            ADD CONSTRAINT fk_cust_contacts_cust_tenant FOREIGN KEY (tenant_id, customer_id)
            REFERENCES customers (tenant_id, id) ON DELETE CASCADE;
    END IF;
END $$;
"""

DOWNGRADE_SQL = """
ALTER TABLE customer_contacts DROP CONSTRAINT IF EXISTS fk_cust_contacts_cust_tenant;
ALTER TABLE customer_accounts DROP CONSTRAINT IF EXISTS fk_cust_accts_customer_tenant;
ALTER TABLE customers DROP CONSTRAINT IF EXISTS fk_customers_parent_tenant;
ALTER TABLE customer_contacts
    ADD CONSTRAINT customer_contacts_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE;
ALTER TABLE customer_accounts
    ADD CONSTRAINT customer_accounts_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE;
ALTER TABLE customers
    ADD CONSTRAINT customers_parent_customer_id_fkey FOREIGN KEY (parent_customer_id) REFERENCES customers(id);
ALTER TABLE customers DROP CONSTRAINT IF EXISTS uq_customers_tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
