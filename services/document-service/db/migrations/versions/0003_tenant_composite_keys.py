"""Convert single-column keys to tenant-scoped composite keys for document-service (ADR 0009 Phase C).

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
ALTER TABLE allowed_file_formats DROP CONSTRAINT IF EXISTS allowed_file_formats_pkey;
ALTER TABLE allowed_file_formats ADD CONSTRAINT allowed_file_formats_pkey PRIMARY KEY (tenant_id, mime_type);

ALTER TABLE document_types DROP CONSTRAINT IF EXISTS document_types_pkey;
ALTER TABLE document_types ADD CONSTRAINT document_types_pkey PRIMARY KEY (tenant_id, code);
"""

DOWNGRADE_SQL = """
ALTER TABLE document_types DROP CONSTRAINT IF EXISTS document_types_pkey;
ALTER TABLE document_types ADD CONSTRAINT document_types_pkey PRIMARY KEY (code);

ALTER TABLE allowed_file_formats DROP CONSTRAINT IF EXISTS allowed_file_formats_pkey;
ALTER TABLE allowed_file_formats ADD CONSTRAINT allowed_file_formats_pkey PRIMARY KEY (mime_type);
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
