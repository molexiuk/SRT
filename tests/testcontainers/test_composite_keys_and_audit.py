"""Testcontainers tests for composite tenant PKs/FKs and append-only partitioned audit chains."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import asyncpg
import pytest

from conftest import TENANT_A, TENANT_B, open_pg


async def test_composite_unique_coexistence_and_intra_tenant_collision(pg_info: dict) -> None:
    """Identical codes coexist across tenants, while duplicates inside one tenant still fail."""
    cc = await open_pg(pg_info, user="svc_catalog", pw="dev_catalog_pw", db="catalog_db")
    try:
        for tid, label in ((TENANT_A, "A Cal"), (TENANT_B, "B Cal")):
            async with cc.transaction():
                await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", tid)
                await cc.execute(
                    "INSERT INTO business_calendars (tenant_id, code, name, timezone) VALUES ($1, 'SHARED_CAL', $2, 'UTC')",
                    tid, label,
                )
        # Same tenant duplicate must fail
        with pytest.raises(asyncpg.UniqueViolationError):
            async with cc.transaction():
                await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                await cc.execute(
                    "INSERT INTO business_calendars (tenant_id, code, name, timezone) VALUES ($1, 'SHARED_CAL', 'Dup', 'UTC')",
                    TENANT_A,
                )
        # Composite FK must block Tenant B holiday pointing to Tenant A-only calendar
        async with cc.transaction():
            await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await cc.execute(
                "INSERT INTO business_calendars (tenant_id, code, name, timezone) VALUES ($1, 'ONLY_A_CAL', 'Only A', 'UTC')",
                TENANT_A,
            )
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with cc.transaction():
                await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                await cc.execute(
                    "INSERT INTO business_calendar_holidays (tenant_id, id, calendar_code, holiday_date, label) "
                    "VALUES ($1, $2, 'ONLY_A_CAL', '2026-12-25', 'Cross-tenant FK')",
                    TENANT_B, str(uuid.uuid4()),
                )
    finally:
        await cc.close()

    pc = await open_pg(pg_info, user="svc_product", pw="dev_product_pw", db="product_db")
    try:
        async with pc.transaction():
            await pc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await pc.execute("INSERT INTO asset_classes (tenant_id, code, name, division) VALUES ($1, 'ONLY_A_AC', 'Only A', 'CIB')", TENANT_A)
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with pc.transaction():
                await pc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                await pc.execute(
                    "INSERT INTO products (tenant_id, id, product_code, name, asset_class_code) VALUES ($1, $2, 'BAD_P', 'Bad', 'ONLY_A_AC')",
                    TENANT_B, str(uuid.uuid4()),
                )
    finally:
        await pc.close()


async def test_audit_per_tenant_chain_and_append_only_triggers(pg_info: dict) -> None:
    """Tenant A & B share (partition_month, sequence_no=1) independently, and UPDATE/DELETE/TRUNCATE are blocked."""
    ac = await open_pg(pg_info, user="svc_audit", pw="dev_audit_pw", db="audit_db")
    try:
        now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
        id_a, id_b = str(uuid.uuid4()), str(uuid.uuid4())
        for tid, row_id in ((TENANT_A, id_a), (TENANT_B, id_b)):
            async with ac.transaction():
                await ac.execute("SELECT set_config('app.current_tenant_id', $1, true)", tid)
                await ac.execute(
                    """
                    INSERT INTO audit_events (
                        tenant_id, id, partition_month, sequence_no, event_id, event_type, source_service,
                        actor_user_id, resource_type, outcome, correlation_id, occurred_at, prev_entry_hash, entry_hash
                    ) VALUES ($1, $2, '2026-12', 1, $3, 'request.case.created.v1', 'tc-test', $4, 'REQUEST', 'SUCCESS', $5, $6, $7, $8)
                    """,
                    tid, row_id, str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()), now, "0" * 64, "a" * 64,
                )

        # Each tenant sees strictly its own row
        async with ac.transaction():
            await ac.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            assert await ac.fetchval("SELECT COUNT(*) FROM audit_events") == 1
            assert str(await ac.fetchval("SELECT id FROM audit_events")) == id_a

        # Append-only trigger blocks UPDATE, DELETE, and TRUNCATE even for svc_audit
        with pytest.raises((asyncpg.RaiseError, asyncpg.InsufficientPrivilegeError)):
            async with ac.transaction():
                await ac.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                await ac.execute("UPDATE audit_events SET outcome = 'DENY' WHERE id = $1", id_a)

        with pytest.raises((asyncpg.RaiseError, asyncpg.InsufficientPrivilegeError)):
            async with ac.transaction():
                await ac.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                await ac.execute("DELETE FROM audit_events WHERE id = $1", id_a)

        with pytest.raises((asyncpg.RaiseError, asyncpg.InsufficientPrivilegeError)):
            async with ac.transaction():
                await ac.execute("TRUNCATE audit_events")

        # Cross-tenant INSERT blocked by RLS WITH CHECK
        with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
            async with ac.transaction():
                await ac.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                await ac.execute(
                    """
                    INSERT INTO audit_events (
                        tenant_id, id, partition_month, sequence_no, event_id, event_type, source_service,
                        actor_user_id, resource_type, outcome, correlation_id, occurred_at, prev_entry_hash, entry_hash
                    ) VALUES ($1, $2, '2026-12', 2, $3, 'request.case.created.v1', 'tc-test', $4, 'REQUEST', 'SUCCESS', $5, $6, $7, $8)
                    """,
                    TENANT_A, str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()), now, "0" * 64, "b" * 64,
                )
    finally:
        await ac.close()


async def test_entitlement_and_customer_composite_tenant_fks(pg_info: dict) -> None:
    """Composite (tenant_id, ...) FKs reject cross-tenant team_memberships and customer_accounts rows."""
    ec = await open_pg(pg_info, user="svc_entitlement", pw="dev_entitlement_pw", db="entitlement_db")
    try:
        org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
        team_a = str(uuid.uuid4())
        user_id = str(uuid.uuid4())
        async with ec.transaction():
            await ec.execute(
                "INSERT INTO tenants (id, code, name, status) VALUES ($1, $2, 'FK Tenant A', 'ACTIVE') ON CONFLICT (id) DO NOTHING",
                TENANT_A, f"FK_A_{uuid.uuid4().hex[:6]}",
            )
            await ec.execute(
                "INSERT INTO tenants (id, code, name, status) VALUES ($1, $2, 'FK Tenant B', 'ACTIVE') ON CONFLICT (id) DO NOTHING",
                TENANT_B, f"FK_B_{uuid.uuid4().hex[:6]}",
            )
            await ec.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await ec.execute(
                "INSERT INTO org_units (tenant_id, id, code, name, node_type, legal_entity_id) "
                "VALUES ($1, $2, $3, 'Org A', 'LEGAL_ENTITY', $2)",
                TENANT_A, org_a, f"ORG_A_{uuid.uuid4().hex[:6]}",
            )
            await ec.execute(
                "INSERT INTO teams (tenant_id, id, code, name, org_unit_id) VALUES ($1, $2, $3, 'Team A', $4)",
                TENANT_A, team_a, f"TM_A_{uuid.uuid4().hex[:6]}", org_a,
            )
            await ec.execute(
                "INSERT INTO users (id, external_subject, employee_id, email, display_name, primary_org_unit_id, policy_epoch, active) "
                "VALUES ($1, $2, $3, $4, 'FK User', $5, 1, TRUE)",
                user_id, f"fk_ext_{uuid.uuid4().hex[:8]}", f"FK-{uuid.uuid4().hex[:6]}",
                f"fk-{uuid.uuid4().hex[:6]}@internal.srt", org_a,
            )

        async with ec.transaction():
            await ec.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
            await ec.execute(
                "INSERT INTO org_units (tenant_id, id, code, name, node_type, legal_entity_id) "
                "VALUES ($1, $2, $3, 'Org B', 'LEGAL_ENTITY', $2)",
                TENANT_B, org_b, f"ORG_B_{uuid.uuid4().hex[:6]}",
            )
            await ec.execute(
                "INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active) "
                "VALUES ($1, $2, $3, 1, TRUE)",
                TENANT_B, user_id, org_b,
            )

        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with ec.transaction():
                await ec.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                await ec.execute(
                    "INSERT INTO team_memberships (tenant_id, team_id, user_id, member_role) VALUES ($1, $2, $3, 'MEMBER')",
                    TENANT_B, team_a, user_id,
                )
    finally:
        await ec.close()

    cc = await open_pg(pg_info, user="svc_customer", pw="dev_customer_pw", db="customer_db")
    try:
        cust_a = str(uuid.uuid4())
        async with cc.transaction():
            await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await cc.execute(
                "INSERT INTO customers (tenant_id, id, customer_code, customer_kind, display_name) "
                "VALUES ($1, $2, $3, 'INSTITUTION', 'FK Only A Corp')",
                TENANT_A, cust_a, f"FK_CUST_{uuid.uuid4().hex[:6]}",
            )
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            async with cc.transaction():
                await cc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                await cc.execute(
                    "INSERT INTO customer_accounts (tenant_id, id, account_code, customer_id, account_name, account_type) "
                    "VALUES ($1, $2, $3, $4, 'Cross-tenant Acct', 'CUSTODY')",
                    TENANT_B, str(uuid.uuid4()), f"FK_ACCT_{uuid.uuid4().hex[:6]}", cust_a,
                )
    finally:
        await cc.close()
