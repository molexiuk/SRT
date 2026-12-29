"""Initial baseline schema for document-service.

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

CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY,
    request_id UUID NOT NULL,
    task_id UUID,
    source_channel VARCHAR(32) NOT NULL DEFAULT 'INTERNAL_UI',
    upload_link_id UUID,
    document_type VARCHAR(64) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    content_type VARCHAR(128) NOT NULL,
    size_bytes BIGINT NOT NULL,
    sha256_hex CHAR(64) NOT NULL,
    object_key VARCHAR(512) NOT NULL UNIQUE,
    version_number INTEGER NOT NULL DEFAULT 1,
    supersedes_document_id UUID,
    scan_status VARCHAR(24) NOT NULL,
    verification_status VARCHAR(24) NOT NULL DEFAULT 'PENDING',
    verification_checklist JSONB,
    verified_by_user_id UUID,
    verified_at TIMESTAMPTZ,
    rejection_reason TEXT,
    quarantine_reason VARCHAR(64),
    deleted_at TIMESTAMPTZ,
    sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags TEXT[] NOT NULL DEFAULT '{}',
    legal_hold BOOLEAN NOT NULL DEFAULT FALSE,
    retention_until DATE,
    uploaded_by_user_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS quarantine_reason VARCHAR(64);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_documents_request_id ON documents (request_id, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_req_type_ver ON documents (request_id, document_type, version_number DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_scan_status ON documents (scan_status) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_documents_supersedes ON documents (supersedes_document_id) WHERE supersedes_document_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS allowed_file_formats (
    mime_type VARCHAR(128) PRIMARY KEY,
    label VARCHAR(32) NOT NULL,
    category VARCHAR(32) NOT NULL DEFAULT 'OFFICE',
    extensions TEXT[] NOT NULL DEFAULT '{}',
    validator_kind VARCHAR(24) NOT NULL,
    max_size_bytes BIGINT NOT NULL DEFAULT 52428800,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS document_types (
    code VARCHAR(64) PRIMARY KEY,
    label VARCHAR(160) NOT NULL,
    description TEXT,
    category VARCHAR(48) NOT NULL DEFAULT 'GENERAL',
    allowed_mime_types TEXT[] NOT NULL DEFAULT '{}',
    max_size_bytes BIGINT NOT NULL DEFAULT 52428800,
    default_retention_days INTEGER NOT NULL DEFAULT 2555,
    default_sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'CONFIDENTIAL',
    verification_checklist_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS client_upload_links (
    id UUID PRIMARY KEY,
    token_hash CHAR(64) NOT NULL UNIQUE,
    request_id UUID NOT NULL,
    request_number_label VARCHAR(32) NOT NULL,
    task_id UUID,
    allowed_document_types TEXT[] NOT NULL,
    max_files INTEGER NOT NULL DEFAULT 1 CHECK (max_files BETWEEN 1 AND 5),
    used_count INTEGER NOT NULL DEFAULT 0,
    recipient_hint VARCHAR(160),
    created_by_user_id UUID NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (used_count <= max_files)
);
CREATE INDEX IF NOT EXISTS idx_upload_links_request_id ON client_upload_links (request_id, created_at DESC);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS client_upload_links CASCADE;
DROP TABLE IF EXISTS document_types CASCADE;
DROP TABLE IF EXISTS allowed_file_formats CASCADE;
DROP TABLE IF EXISTS documents CASCADE;
DROP TABLE IF EXISTS inbox_processed_events CASCADE;
DROP TABLE IF EXISTS outbox_events CASCADE;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
