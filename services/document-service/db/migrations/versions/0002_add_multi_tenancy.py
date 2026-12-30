"""Add tenant_id multi-tenancy columns and indexes for document-service (ADR 0009 Phase B).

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

ALTER TABLE documents ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE allowed_file_formats ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE document_types ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE client_upload_links ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

CREATE INDEX IF NOT EXISTS idx_documents_tenant_req ON documents (tenant_id, request_id, created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_file_formats_tenant ON allowed_file_formats (tenant_id);
CREATE INDEX IF NOT EXISTS idx_doc_types_tenant ON document_types (tenant_id);
CREATE INDEX IF NOT EXISTS idx_upload_links_tenant_req ON client_upload_links (tenant_id, request_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_upload_links_tenant_req;
DROP INDEX IF EXISTS idx_doc_types_tenant;
DROP INDEX IF EXISTS idx_file_formats_tenant;
DROP INDEX IF EXISTS idx_documents_tenant_req;

ALTER TABLE client_upload_links DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE document_types DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE allowed_file_formats DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE documents DROP COLUMN IF EXISTS tenant_id;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
