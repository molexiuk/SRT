"""Add tenant_id multi-tenancy columns and indexes for org-entitlement-service (ADR 0009 Phase B).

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

CREATE TABLE IF NOT EXISTS tenants (
    id UUID PRIMARY KEY,
    code VARCHAR(64) NOT NULL UNIQUE,
    name VARCHAR(200) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE','SUSPENDED','ARCHIVED')),
    idp_issuer TEXT,
    allowed_email_domains TEXT[] NOT NULL DEFAULT '{}',
    config_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
INSERT INTO tenants (id, code, name, status)
VALUES ('00000000-0000-4000-9000-000000000001', 'DEFAULT_CIB', 'Default CIB Operations', 'ACTIVE')
ON CONFLICT (id) DO NOTHING;

CREATE TABLE IF NOT EXISTS tenant_memberships (
    tenant_id UUID NOT NULL REFERENCES tenants(id),
    user_id UUID NOT NULL REFERENCES users(id),
    primary_org_unit_id UUID NOT NULL,
    policy_epoch BIGINT NOT NULL DEFAULT 1,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, user_id)
);
INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active)
SELECT '00000000-0000-4000-9000-000000000001', id, primary_org_unit_id, policy_epoch, active FROM users
ON CONFLICT (tenant_id, user_id) DO NOTHING;

ALTER TABLE org_units ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE org_unit_closure ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE teams ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE work_queues ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE team_memberships ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE queue_access_grants ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE roles ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE role_assignments ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE user_barrier_clearances ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';
ALTER TABLE delegations ADD COLUMN IF NOT EXISTS tenant_id UUID NOT NULL DEFAULT '00000000-0000-4000-9000-000000000001';

ALTER TABLE org_units DROP CONSTRAINT IF EXISTS org_units_code_key;
ALTER TABLE teams DROP CONSTRAINT IF EXISTS teams_code_key;
ALTER TABLE work_queues DROP CONSTRAINT IF EXISTS work_queues_code_key;
ALTER TABLE roles DROP CONSTRAINT IF EXISTS roles_code_key;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'org_units_tenant_code_key') THEN
        ALTER TABLE org_units ADD CONSTRAINT org_units_tenant_code_key UNIQUE (tenant_id, code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'teams_tenant_code_key') THEN
        ALTER TABLE teams ADD CONSTRAINT teams_tenant_code_key UNIQUE (tenant_id, code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'work_queues_tenant_code_key') THEN
        ALTER TABLE work_queues ADD CONSTRAINT work_queues_tenant_code_key UNIQUE (tenant_id, code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'roles_tenant_code_key') THEN
        ALTER TABLE roles ADD CONSTRAINT roles_tenant_code_key UNIQUE (tenant_id, code);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_org_units_tenant ON org_units (tenant_id);
CREATE INDEX IF NOT EXISTS idx_teams_tenant ON teams (tenant_id);
CREATE INDEX IF NOT EXISTS idx_work_queues_tenant ON work_queues (tenant_id);
CREATE INDEX IF NOT EXISTS idx_roles_tenant ON roles (tenant_id);
CREATE INDEX IF NOT EXISTS idx_role_assignments_tenant_user ON role_assignments (tenant_id, user_id);
CREATE INDEX IF NOT EXISTS idx_barrier_clearances_tenant_user ON user_barrier_clearances (tenant_id, user_id);
CREATE INDEX IF NOT EXISTS idx_delegations_tenant ON delegations (tenant_id, delegator_user_id);
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS idx_delegations_tenant;
DROP INDEX IF EXISTS idx_barrier_clearances_tenant_user;
DROP INDEX IF EXISTS idx_role_assignments_tenant_user;
DROP INDEX IF EXISTS idx_roles_tenant;
DROP INDEX IF EXISTS idx_work_queues_tenant;
DROP INDEX IF EXISTS idx_teams_tenant;
DROP INDEX IF EXISTS idx_org_units_tenant;

ALTER TABLE roles DROP CONSTRAINT IF EXISTS roles_tenant_code_key;
ALTER TABLE work_queues DROP CONSTRAINT IF EXISTS work_queues_tenant_code_key;
ALTER TABLE teams DROP CONSTRAINT IF EXISTS teams_tenant_code_key;
ALTER TABLE org_units DROP CONSTRAINT IF EXISTS org_units_tenant_code_key;

DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'org_units_code_key') THEN
        ALTER TABLE org_units ADD CONSTRAINT org_units_code_key UNIQUE (code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'teams_code_key') THEN
        ALTER TABLE teams ADD CONSTRAINT teams_code_key UNIQUE (code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'work_queues_code_key') THEN
        ALTER TABLE work_queues ADD CONSTRAINT work_queues_code_key UNIQUE (code);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'roles_code_key') THEN
        ALTER TABLE roles ADD CONSTRAINT roles_code_key UNIQUE (code);
    END IF;
END $$;

ALTER TABLE delegations DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE user_barrier_clearances DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE role_assignments DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE roles DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE queue_access_grants DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE team_memberships DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE work_queues DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE teams DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE org_unit_closure DROP COLUMN IF EXISTS tenant_id;
ALTER TABLE org_units DROP COLUMN IF EXISTS tenant_id;
DROP TABLE IF EXISTS tenant_memberships;
DROP TABLE IF EXISTS tenants;

ALTER TABLE inbox_processed_events DROP COLUMN IF EXISTS tenant_id;

DROP INDEX IF EXISTS idx_outbox_tenant_pending;
ALTER TABLE outbox_events DROP COLUMN IF EXISTS tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
