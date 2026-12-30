"""Add RLS-protected resource_scope_projections table for async case-scope sync.

Revision ID: 0006_resource_scope_proj
Revises: 0005_doc_security_checks
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0006_resource_scope_proj"
down_revision = "0005_doc_security_checks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    exec_script(
        op.get_bind(),
        """
CREATE TABLE IF NOT EXISTS resource_scope_projections (
    tenant_id          UUID NOT NULL,
    resource_type      VARCHAR(32) NOT NULL DEFAULT 'REQUEST',
    resource_id        UUID NOT NULL,
    owner_org_id       UUID,
    owner_team_id      UUID,
    owner_queue_id     UUID,
    requester_user_id  UUID,
    watcher_user_ids   UUID[] NOT NULL DEFAULT '{}',
    legal_entity_id    UUID,
    sensitivity_tier   VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags       TEXT[] NOT NULL DEFAULT '{}',
    status             VARCHAR(32) NOT NULL DEFAULT 'OPEN',
    source_version     INTEGER NOT NULL DEFAULT 1,
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, resource_type, resource_id)
);

CREATE INDEX IF NOT EXISTS idx_resource_scope_proj_owner_queue
    ON resource_scope_projections (tenant_id, owner_queue_id);

ALTER TABLE resource_scope_projections ENABLE ROW LEVEL SECURITY;
ALTER TABLE resource_scope_projections FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON resource_scope_projections;
CREATE POLICY tenant_isolation ON resource_scope_projections
    USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
    WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
""",
    )


def downgrade() -> None:
    exec_script(
        op.get_bind(),
        """
DROP POLICY IF EXISTS tenant_isolation ON resource_scope_projections;
ALTER TABLE resource_scope_projections NO FORCE ROW LEVEL SECURITY;
ALTER TABLE resource_scope_projections DISABLE ROW LEVEL SECURITY;
DROP INDEX IF EXISTS idx_resource_scope_proj_owner_queue;
DROP TABLE IF EXISTS resource_scope_projections;
""",
    )
