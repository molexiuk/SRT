"""Initial baseline schema for product-service.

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

CREATE TABLE IF NOT EXISTS asset_classes (
    code VARCHAR(48) PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    division VARCHAR(64) NOT NULL,
    description TEXT,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS products (
    id UUID PRIMARY KEY,
    product_code VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    asset_class_code VARCHAR(48) NOT NULL REFERENCES asset_classes(code),
    settlement_cycle VARCHAR(16) NOT NULL DEFAULT 'T+2',
    default_settlement_venue VARCHAR(32),
    default_ccp_venue VARCHAR(32),
    default_calendar_code VARCHAR(32) NOT NULL DEFAULT 'GLOBAL',
    supported_request_types TEXT[] NOT NULL DEFAULT '{}',
    default_sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    default_barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    active BOOLEAN NOT NULL DEFAULT TRUE,
    row_version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_products_asset_class ON products (asset_class_code);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS products CASCADE;
DROP TABLE IF EXISTS asset_classes CASCADE;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
