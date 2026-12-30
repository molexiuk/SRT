"""Enforce composite (tenant_id, ...) foreign keys across entitlement_db.

Revision ID: 0007_composite_tenant_fks
Revises: 0006_queue_rls_and_signals
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op
from srt_common.migrations import exec_script

revision = "0007_composite_tenant_fks"
down_revision = "0006_queue_rls_and_signals"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_org_units_tenant_id') THEN
        ALTER TABLE org_units ADD CONSTRAINT uq_org_units_tenant_id UNIQUE (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_teams_tenant_id') THEN
        ALTER TABLE teams ADD CONSTRAINT uq_teams_tenant_id UNIQUE (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_work_queues_tenant_id') THEN
        ALTER TABLE work_queues ADD CONSTRAINT uq_work_queues_tenant_id UNIQUE (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_roles_tenant_id') THEN
        ALTER TABLE roles ADD CONSTRAINT uq_roles_tenant_id UNIQUE (tenant_id, id);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_org_closure_anc_tenant') THEN
        ALTER TABLE org_unit_closure
            ADD CONSTRAINT fk_org_closure_anc_tenant FOREIGN KEY (tenant_id, ancestor_id)
            REFERENCES org_units (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_org_closure_desc_tenant') THEN
        ALTER TABLE org_unit_closure
            ADD CONSTRAINT fk_org_closure_desc_tenant FOREIGN KEY (tenant_id, descendant_id)
            REFERENCES org_units (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_teams_org_tenant') THEN
        ALTER TABLE teams
            ADD CONSTRAINT fk_teams_org_tenant FOREIGN KEY (tenant_id, org_unit_id)
            REFERENCES org_units (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_queues_team_tenant') THEN
        ALTER TABLE work_queues
            ADD CONSTRAINT fk_queues_team_tenant FOREIGN KEY (tenant_id, team_id)
            REFERENCES teams (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_queues_org_tenant') THEN
        ALTER TABLE work_queues
            ADD CONSTRAINT fk_queues_org_tenant FOREIGN KEY (tenant_id, org_unit_id)
            REFERENCES org_units (tenant_id, id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_team_mem_team_tenant') THEN
        ALTER TABLE team_memberships
            ADD CONSTRAINT fk_team_mem_team_tenant FOREIGN KEY (tenant_id, team_id)
            REFERENCES teams (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_team_mem_user_tenant') THEN
        ALTER TABLE team_memberships
            ADD CONSTRAINT fk_team_mem_user_tenant FOREIGN KEY (tenant_id, user_id)
            REFERENCES tenant_memberships (tenant_id, user_id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_queue_grants_q_tenant') THEN
        ALTER TABLE queue_access_grants
            ADD CONSTRAINT fk_queue_grants_q_tenant FOREIGN KEY (tenant_id, queue_id)
            REFERENCES work_queues (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_role_assign_user_tenant') THEN
        ALTER TABLE role_assignments
            ADD CONSTRAINT fk_role_assign_user_tenant FOREIGN KEY (tenant_id, user_id)
            REFERENCES tenant_memberships (tenant_id, user_id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_role_assign_role_tenant') THEN
        ALTER TABLE role_assignments
            ADD CONSTRAINT fk_role_assign_role_tenant FOREIGN KEY (tenant_id, role_id)
            REFERENCES roles (tenant_id, id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_barrier_user_tenant') THEN
        ALTER TABLE user_barrier_clearances
            ADD CONSTRAINT fk_barrier_user_tenant FOREIGN KEY (tenant_id, user_id)
            REFERENCES tenant_memberships (tenant_id, user_id) ON DELETE CASCADE;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_deleg_delegator_tenant') THEN
        ALTER TABLE delegations
            ADD CONSTRAINT fk_deleg_delegator_tenant FOREIGN KEY (tenant_id, delegator_user_id)
            REFERENCES tenant_memberships (tenant_id, user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_deleg_delegate_tenant') THEN
        ALTER TABLE delegations
            ADD CONSTRAINT fk_deleg_delegate_tenant FOREIGN KEY (tenant_id, delegate_user_id)
            REFERENCES tenant_memberships (tenant_id, user_id);
    END IF;
END $$;
"""

DOWNGRADE_SQL = """
ALTER TABLE delegations DROP CONSTRAINT IF EXISTS fk_deleg_delegate_tenant;
ALTER TABLE delegations DROP CONSTRAINT IF EXISTS fk_deleg_delegator_tenant;
ALTER TABLE user_barrier_clearances DROP CONSTRAINT IF EXISTS fk_barrier_user_tenant;
ALTER TABLE role_assignments DROP CONSTRAINT IF EXISTS fk_role_assign_role_tenant;
ALTER TABLE role_assignments DROP CONSTRAINT IF EXISTS fk_role_assign_user_tenant;
ALTER TABLE queue_access_grants DROP CONSTRAINT IF EXISTS fk_queue_grants_q_tenant;
ALTER TABLE team_memberships DROP CONSTRAINT IF EXISTS fk_team_mem_user_tenant;
ALTER TABLE team_memberships DROP CONSTRAINT IF EXISTS fk_team_mem_team_tenant;
ALTER TABLE work_queues DROP CONSTRAINT IF EXISTS fk_queues_org_tenant;
ALTER TABLE work_queues DROP CONSTRAINT IF EXISTS fk_queues_team_tenant;
ALTER TABLE teams DROP CONSTRAINT IF EXISTS fk_teams_org_tenant;
ALTER TABLE org_unit_closure DROP CONSTRAINT IF EXISTS fk_org_closure_desc_tenant;
ALTER TABLE org_unit_closure DROP CONSTRAINT IF EXISTS fk_org_closure_anc_tenant;
ALTER TABLE roles DROP CONSTRAINT IF EXISTS uq_roles_tenant_id;
ALTER TABLE work_queues DROP CONSTRAINT IF EXISTS uq_work_queues_tenant_id;
ALTER TABLE teams DROP CONSTRAINT IF EXISTS uq_teams_tenant_id;
ALTER TABLE org_units DROP CONSTRAINT IF EXISTS uq_org_units_tenant_id;
"""


def upgrade() -> None:
    exec_script(op.get_bind(), UPGRADE_SQL)


def downgrade() -> None:
    exec_script(op.get_bind(), DOWNGRADE_SQL)
