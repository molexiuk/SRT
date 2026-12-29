"""Initial baseline schema for customer-service.

Idempotent (IF NOT EXISTS / CREATE OR REPLACE) so existing Phase 1
databases and fresh empty databases both migrate cleanly to head.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS outbox_events (
    id                 UUID PRIMARY KEY,
    event_id           UUID NOT NULL UNIQUE,
    routing_key        VARCHAR(128) NOT NULL,
    aggregate_type     VARCHAR(64) NOT NULL,
    aggregate_id       UUID NOT NULL,
    aggregate_version  INTEGER NOT NULL,
    envelope_json      JSONB NOT NULL,
    status             VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts           INTEGER NOT NULL DEFAULT 0,
    last_error         TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events (created_at) WHERE status = 'PENDING';

CREATE TABLE IF NOT EXISTS inbox_processed_events (
    event_id       UUID PRIMARY KEY,
    routing_key    VARCHAR(128) NOT NULL,
    consumer_name  VARCHAR(100) NOT NULL,
    processed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS customers (
    id UUID PRIMARY KEY,
    customer_code VARCHAR(64) NOT NULL UNIQUE,
    customer_kind VARCHAR(24) NOT NULL CHECK (customer_kind IN ('INSTITUTION','INDIVIDUAL')),
    display_name VARCHAR(240) NOT NULL,
    short_name VARCHAR(120),
    client_type VARCHAR(32) NOT NULL DEFAULT 'ASSET_MANAGER',
    tier VARCHAR(24) NOT NULL DEFAULT 'TIER_1',
    lei VARCHAR(20) UNIQUE,
    kyc_status VARCHAR(24) NOT NULL DEFAULT 'APPROVED',
    jurisdiction VARCHAR(8),
    primary_legal_entity_id UUID,
    rm_owner_name VARCHAR(160),
    primary_email VARCHAR(255),
    parent_customer_id UUID REFERENCES customers(id),
    sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_customers_kind_name ON customers (customer_kind, display_name);
CREATE TABLE IF NOT EXISTS customer_accounts (
    id UUID PRIMARY KEY,
    account_code VARCHAR(64) NOT NULL UNIQUE,
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    account_name VARCHAR(200) NOT NULL,
    account_type VARCHAR(32) NOT NULL CHECK (account_type IN ('CUSTODY','CASH','SETTLEMENT','TRADING','CLEARING','MARGIN')),
    currency CHAR(3),
    legal_entity_id UUID,
    custodian_bic VARCHAR(16),
    masked_account_number VARCHAR(64),
    status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','FROZEN','PENDING_OPEN','CLOSED')),
    sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_cust_accounts_customer ON customer_accounts (customer_id);
CREATE TABLE IF NOT EXISTS customer_contacts (
    id UUID PRIMARY KEY,
    customer_id UUID NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(255) NOT NULL,
    role_label VARCHAR(64) NOT NULL,
    authorized_signatory BOOLEAN NOT NULL DEFAULT FALSE,
    callback_verified BOOLEAN NOT NULL DEFAULT FALSE,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS customer_external_refs (
    id UUID PRIMARY KEY,
    entity_kind VARCHAR(16) NOT NULL CHECK (entity_kind IN ('CUSTOMER','ACCOUNT')),
    entity_id UUID NOT NULL,
    master_system VARCHAR(64) NOT NULL,
    external_id VARCHAR(160) NOT NULL,
    sync_status VARCHAR(24) NOT NULL DEFAULT 'LINKED' CHECK (sync_status IN ('LINKED','STALE','PENDING_SYNC','ERROR')),
    master_deep_link VARCHAR(512),
    last_synced_at TIMESTAMPTZ DEFAULT NOW(),
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (master_system, external_id)
);
CREATE INDEX IF NOT EXISTS idx_cust_ext_entity ON customer_external_refs (entity_kind, entity_id);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS customer_external_refs CASCADE;
DROP TABLE IF EXISTS customer_contacts CASCADE;
DROP TABLE IF EXISTS customer_accounts CASCADE;
DROP TABLE IF EXISTS customers CASCADE;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
