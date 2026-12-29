"""Initial baseline schema for identity-auth-service.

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
CREATE TABLE IF NOT EXISTS dev_personas (
    persona_id   VARCHAR(64) PRIMARY KEY,
    subject      VARCHAR(200) NOT NULL UNIQUE,
    employee_id  VARCHAR(64) NOT NULL,
    email        VARCHAR(255) NOT NULL,
    display_name VARCHAR(200) NOT NULL,
    idp_groups   TEXT[] NOT NULL DEFAULT '{}',
    description  TEXT
);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS dev_personas;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
