"""Convert single-column keys to tenant-scoped composite keys for customer-service (ADR 0009 Phase C).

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
ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_customer_code_key;
ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_lei_key;
ALTER TABLE customers ADD CONSTRAINT customers_tenant_customer_code_key UNIQUE (tenant_id, customer_code);
ALTER TABLE customers ADD CONSTRAINT customers_tenant_lei_key UNIQUE (tenant_id, lei);

ALTER TABLE customer_accounts DROP CONSTRAINT IF EXISTS customer_accounts_account_code_key;
ALTER TABLE customer_accounts ADD CONSTRAINT customer_accounts_tenant_account_code_key UNIQUE (tenant_id, account_code);

ALTER TABLE customer_external_refs DROP CONSTRAINT IF EXISTS customer_external_refs_master_system_external_id_key;
ALTER TABLE customer_external_refs
    ADD CONSTRAINT customer_external_refs_tenant_sys_ext_key
    UNIQUE (tenant_id, master_system, external_id);
"""

DOWNGRADE_SQL = """
ALTER TABLE customer_external_refs DROP CONSTRAINT IF EXISTS customer_external_refs_tenant_sys_ext_key;
ALTER TABLE customer_external_refs
    ADD CONSTRAINT customer_external_refs_master_system_external_id_key
    UNIQUE (master_system, external_id);

ALTER TABLE customer_accounts DROP CONSTRAINT IF EXISTS customer_accounts_tenant_account_code_key;
ALTER TABLE customer_accounts ADD CONSTRAINT customer_accounts_account_code_key UNIQUE (account_code);

ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_tenant_lei_key;
ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_tenant_customer_code_key;
ALTER TABLE customers ADD CONSTRAINT customers_lei_key UNIQUE (lei);
ALTER TABLE customers ADD CONSTRAINT customers_customer_code_key UNIQUE (customer_code);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
