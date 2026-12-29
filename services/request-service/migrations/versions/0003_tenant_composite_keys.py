"""Convert single-column keys to tenant-scoped composite keys for request-service (ADR 0009 Phase C).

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
ALTER TABLE service_requests DROP CONSTRAINT IF EXISTS service_requests_request_number_key;

ALTER TABLE reassignment_reason_codes DROP CONSTRAINT IF EXISTS reassignment_reason_codes_pkey;
ALTER TABLE reassignment_reason_codes ADD CONSTRAINT reassignment_reason_codes_pkey PRIMARY KEY (tenant_id, code);

ALTER TABLE idempotency_keys DROP CONSTRAINT IF EXISTS idempotency_keys_pkey;
ALTER TABLE idempotency_keys
    ADD CONSTRAINT idempotency_keys_pkey
    PRIMARY KEY (tenant_id, idempotency_key, actor_user_id, endpoint_key);
"""

DOWNGRADE_SQL = """
ALTER TABLE idempotency_keys DROP CONSTRAINT IF EXISTS idempotency_keys_pkey;
ALTER TABLE idempotency_keys
    ADD CONSTRAINT idempotency_keys_pkey
    PRIMARY KEY (idempotency_key, actor_user_id, endpoint_key);

ALTER TABLE reassignment_reason_codes DROP CONSTRAINT IF EXISTS reassignment_reason_codes_pkey;
ALTER TABLE reassignment_reason_codes ADD CONSTRAINT reassignment_reason_codes_pkey PRIMARY KEY (code);

ALTER TABLE service_requests ADD CONSTRAINT service_requests_request_number_key UNIQUE (request_number);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
