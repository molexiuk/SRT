"""Add denormalized request ownership snapshot columns and security CHECK constraints.

Revision ID: 0005_doc_security_checks
Revises: 0004_enable_rls
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0005_doc_security_checks"
down_revision = "0004_enable_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    exec_script(
        op.get_bind(),
        """
ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS owner_org_id UUID,
    ADD COLUMN IF NOT EXISTS owner_team_id UUID,
    ADD COLUMN IF NOT EXISTS owner_queue_id UUID,
    ADD COLUMN IF NOT EXISTS requester_user_id UUID,
    ADD COLUMN IF NOT EXISTS legal_entity_id UUID,
    ADD COLUMN IF NOT EXISTS slot_consumed BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE client_upload_links
    ADD COLUMN IF NOT EXISTS owner_org_id UUID,
    ADD COLUMN IF NOT EXISTS owner_team_id UUID,
    ADD COLUMN IF NOT EXISTS owner_queue_id UUID,
    ADD COLUMN IF NOT EXISTS requester_user_id UUID,
    ADD COLUMN IF NOT EXISTS legal_entity_id UUID,
    ADD COLUMN IF NOT EXISTS sensitivity_tier VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    ADD COLUMN IF NOT EXISTS barrier_tags TEXT[] NOT NULL DEFAULT '{}';

ALTER TABLE documents DROP CONSTRAINT IF EXISTS chk_documents_size_positive;
ALTER TABLE documents ADD CONSTRAINT chk_documents_size_positive CHECK (size_bytes > 0);

ALTER TABLE documents DROP CONSTRAINT IF EXISTS chk_documents_sod_verifier;
ALTER TABLE documents
    ADD CONSTRAINT chk_documents_sod_verifier
    CHECK (
        verified_by_user_id IS NULL
        OR uploaded_by_user_id IS NULL
        OR verified_by_user_id <> uploaded_by_user_id
    ) NOT VALID;

CREATE INDEX IF NOT EXISTS idx_documents_owner_queue
    ON documents (tenant_id, owner_queue_id) WHERE deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_documents_pending_intent
    ON documents (tenant_id, upload_link_id)
    WHERE scan_status = 'UPLOAD_INTENT' AND deleted_at IS NULL;
""",
    )


def downgrade() -> None:
    exec_script(
        op.get_bind(),
        """
DROP INDEX IF EXISTS idx_documents_pending_intent;
DROP INDEX IF EXISTS idx_documents_owner_queue;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS chk_documents_sod_verifier;
ALTER TABLE documents DROP CONSTRAINT IF EXISTS chk_documents_size_positive;

ALTER TABLE client_upload_links
    DROP COLUMN IF EXISTS barrier_tags,
    DROP COLUMN IF EXISTS sensitivity_tier,
    DROP COLUMN IF EXISTS legal_entity_id,
    DROP COLUMN IF EXISTS requester_user_id,
    DROP COLUMN IF EXISTS owner_queue_id,
    DROP COLUMN IF EXISTS owner_team_id,
    DROP COLUMN IF EXISTS owner_org_id;

ALTER TABLE documents
    DROP COLUMN IF EXISTS slot_consumed,
    DROP COLUMN IF EXISTS legal_entity_id,
    DROP COLUMN IF EXISTS requester_user_id,
    DROP COLUMN IF EXISTS owner_queue_id,
    DROP COLUMN IF EXISTS owner_team_id,
    DROP COLUMN IF EXISTS owner_org_id;
""",
    )
