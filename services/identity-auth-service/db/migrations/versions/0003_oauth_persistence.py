"""Create persistent OAuth authorization-code and refresh-token tables.

Revision ID: 0003_oauth_persistence
Revises: 0002_add_multi_tenancy
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0003_oauth_persistence"
down_revision = "0002_add_multi_tenancy"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS oauth_auth_codes (
    code_hash       CHAR(64) PRIMARY KEY,
    persona_id      VARCHAR(64) NOT NULL,
    client_id       VARCHAR(128) NOT NULL,
    redirect_uri    TEXT NOT NULL,
    code_challenge  TEXT NOT NULL,
    nonce           TEXT,
    expires_at      TIMESTAMPTZ NOT NULL,
    used_at         TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_oauth_auth_codes_exp ON oauth_auth_codes (expires_at);

CREATE TABLE IF NOT EXISTS oauth_refresh_tokens (
    token_hash        CHAR(64) PRIMARY KEY,
    family_id         UUID NOT NULL,
    persona_id        VARCHAR(64) NOT NULL,
    client_id         VARCHAR(128) NOT NULL,
    expires_at        TIMESTAMPTZ NOT NULL,
    revoked_at        TIMESTAMPTZ,
    replaced_by_hash  CHAR(64),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_oauth_refresh_family ON oauth_refresh_tokens (family_id);
CREATE INDEX IF NOT EXISTS idx_oauth_refresh_exp ON oauth_refresh_tokens (expires_at);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS oauth_refresh_tokens;
DROP TABLE IF EXISTS oauth_auth_codes;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
