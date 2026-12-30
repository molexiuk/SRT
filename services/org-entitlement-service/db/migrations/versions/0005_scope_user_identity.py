"""Scope users.external_subject uniqueness by idp_issuer and remove global email uniqueness.

Revision ID: 0005_scope_user_identity
Revises: 0004_enable_rls
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0005_scope_user_identity"
down_revision = "0004_enable_rls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    exec_script(
        op.get_bind(),
        """
ALTER TABLE users
    ADD COLUMN IF NOT EXISTS idp_issuer VARCHAR(255) NOT NULL DEFAULT 'urn:srt:local';

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_external_subject_key;
ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_key;

ALTER TABLE users
    DROP CONSTRAINT IF EXISTS uq_users_issuer_subject;
ALTER TABLE users
    ADD CONSTRAINT uq_users_issuer_subject UNIQUE (idp_issuer, external_subject);

CREATE INDEX IF NOT EXISTS idx_users_email_lower ON users (lower(email));
""",
    )


def downgrade() -> None:
    exec_script(
        op.get_bind(),
        """
DROP INDEX IF EXISTS idx_users_email_lower;
ALTER TABLE users DROP CONSTRAINT IF EXISTS uq_users_issuer_subject;
ALTER TABLE users ADD CONSTRAINT users_external_subject_key UNIQUE (external_subject);
ALTER TABLE users ADD CONSTRAINT users_email_key UNIQUE (email);
ALTER TABLE users DROP COLUMN IF EXISTS idp_issuer;
""",
    )
