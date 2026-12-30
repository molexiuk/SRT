"""Convert single-column keys to tenant-scoped composite keys for product-service (ADR 0009 Phase C).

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
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_asset_class_code_fkey;
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_product_code_key;

ALTER TABLE asset_classes DROP CONSTRAINT IF EXISTS asset_classes_pkey;
ALTER TABLE asset_classes ADD CONSTRAINT asset_classes_pkey PRIMARY KEY (tenant_id, code);

ALTER TABLE products
    ADD CONSTRAINT products_tenant_asset_class_fkey
    FOREIGN KEY (tenant_id, asset_class_code) REFERENCES asset_classes(tenant_id, code);
ALTER TABLE products ADD CONSTRAINT products_tenant_product_code_key UNIQUE (tenant_id, product_code);
"""

DOWNGRADE_SQL = """
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_tenant_product_code_key;
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_tenant_asset_class_fkey;

ALTER TABLE asset_classes DROP CONSTRAINT IF EXISTS asset_classes_pkey;
ALTER TABLE asset_classes ADD CONSTRAINT asset_classes_pkey PRIMARY KEY (code);

ALTER TABLE products
    ADD CONSTRAINT products_asset_class_code_fkey
    FOREIGN KEY (asset_class_code) REFERENCES asset_classes(code);
ALTER TABLE products ADD CONSTRAINT products_product_code_key UNIQUE (product_code);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
