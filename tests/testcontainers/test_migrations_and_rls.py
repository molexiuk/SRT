"""Testcontainers tests for Alembic upgrades/downgrades, DB isolation, and fail-closed RLS."""

from __future__ import annotations

import asyncio
import hashlib
import uuid

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from srt_common.rls import tenant_session

from conftest import SERVICE_DBS, TENANT_A, TENANT_B, make_sa_url, open_pg, run_alembic


@pytest.mark.parametrize("svc_name,meta", sorted(SERVICE_DBS.items()))
async def test_alembic_reversible_round_trip(pg_info: dict, svc_name: str, meta: dict) -> None:
    """Every service migrates cleanly from empty -> head -> 0001_initial_schema -> head on an isolated DB."""
    tmp_db = f"rt_{meta['db']}"
    admin = await open_pg(pg_info, user=pg_info["admin_user"], pw=pg_info["admin_pw"], db="postgres")
    try:
        await admin.execute(f"DROP DATABASE IF EXISTS {tmp_db} WITH (FORCE)")
        await admin.execute(f"CREATE DATABASE {tmp_db} OWNER {meta['user']}")
        url = make_sa_url(pg_info, user=meta["user"], pw=meta["pw"], db=tmp_db)

        await asyncio.to_thread(run_alembic, svc_name, url, "upgrade", "head")
        conn = await open_pg(pg_info, user=meta["user"], pw=meta["pw"], db=tmp_db)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version LIMIT 1") == meta["head"]
        finally:
            await conn.close()

        await asyncio.to_thread(run_alembic, svc_name, url, "downgrade", "0001_initial_schema")
        conn = await open_pg(pg_info, user=meta["user"], pw=meta["pw"], db=tmp_db)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version LIMIT 1") == "0001_initial_schema"
        finally:
            await conn.close()

        await asyncio.to_thread(run_alembic, svc_name, url, "upgrade", "head")
        conn = await open_pg(pg_info, user=meta["user"], pw=meta["pw"], db=tmp_db)
        try:
            assert await conn.fetchval("SELECT version_num FROM alembic_version LIMIT 1") == meta["head"]
        finally:
            await conn.close()
    finally:
        await admin.execute(f"DROP DATABASE IF EXISTS {tmp_db} WITH (FORCE)")
        await admin.close()


async def test_cross_database_connection_revoked(pg_info: dict) -> None:
    """Service roles cannot connect to sibling microservice databases."""
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await open_pg(pg_info, user="svc_request", pw="dev_request_pw", db="entitlement_db")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await open_pg(pg_info, user="svc_document", pw="dev_document_pw", db="audit_db")


@pytest.mark.parametrize(
    "svc_name,meta",
    [(k, v) for k, v in sorted(SERVICE_DBS.items()) if v["rls_tables"]],
)
async def test_schema_drift_and_rls_flags(pg_info: dict, svc_name: str, meta: dict) -> None:
    """Every public base table with tenant_id is explicitly classified, and all RLS tables use ENABLE+FORCE."""
    admin = await open_pg(pg_info, user=pg_info["admin_user"], pw=pg_info["admin_pw"], db=meta["db"])
    try:
        discovered = {
            r["table_name"]
            for r in await admin.fetch(
                """
                SELECT c.table_name
                FROM information_schema.columns c
                JOIN information_schema.tables t
                  ON t.table_schema = c.table_schema AND t.table_name = c.table_name
                WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE' AND c.column_name = 'tenant_id'
                """
            )
        }
        assert sorted(discovered) == sorted(set(meta["rls_tables"]) | set(meta["non_rls_tables"]))

        for tbl in meta["rls_tables"]:
            flags = await admin.fetchrow(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = $1", tbl
            )
            assert flags is not None
            assert flags["relrowsecurity"] is True, f"{meta['db']}.{tbl} missing ENABLE RLS"
            assert flags["relforcerowsecurity"] is True, f"{meta['db']}.{tbl} missing FORCE RLS"

        for tbl in meta["non_rls_tables"]:
            flags = await admin.fetchrow("SELECT relrowsecurity FROM pg_class WHERE relname = $1", tbl)
            assert flags is not None and flags["relrowsecurity"] is False
    finally:
        await admin.close()


async def test_rls_blocks_unset_and_cross_tenant_access_and_persists_across_commit(pg_info: dict) -> None:
    """Fail-closed RLS blocks unset-GUC / mismatched reads & writes and survives commit() via tenant_session()."""
    url = make_sa_url(pg_info, user="svc_request", pw="dev_request_pw", db="request_db")
    eng = create_async_engine(url, pool_pre_ping=True)
    sf = async_sessionmaker(eng, expire_on_commit=False)
    code_a = f"TC_RC_{uuid.uuid4().hex[:6]}"
    try:
        # Insert under Tenant A and confirm post-commit visibility
        async with tenant_session(sf, TENANT_A) as sess:
            await sess.execute(
                text(
                    "INSERT INTO reassignment_reason_codes (tenant_id, code, label, sort_order, active) "
                    "VALUES (CAST(:tid AS UUID), :c, 'TC Reason', 10, TRUE)"
                ),
                {"tid": TENANT_A, "c": code_a},
            )
            await sess.commit()
            count_after_commit = (
                await sess.execute(text("SELECT COUNT(*) FROM reassignment_reason_codes WHERE code = :c"), {"c": code_a})
            ).scalar()
            assert count_after_commit == 1

        raw = await open_pg(pg_info, user="svc_request", pw="dev_request_pw", db="request_db")
        try:
            # Unset GUC sees 0 rows
            assert await raw.fetchval("SELECT COUNT(*) FROM reassignment_reason_codes") == 0

            # Tenant B sees 0 Tenant A rows and cannot UPDATE/DELETE Tenant A's row
            async with raw.transaction():
                await raw.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                assert await raw.fetchval("SELECT COUNT(*) FROM reassignment_reason_codes WHERE code = $1", code_a) == 0
                assert await raw.execute("UPDATE reassignment_reason_codes SET label = 'HACK' WHERE code = $1", code_a) == "UPDATE 0"
                assert await raw.execute("DELETE FROM reassignment_reason_codes WHERE code = $1", code_a) == "DELETE 0"

            # Unset GUC INSERT blocked by WITH CHECK
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
                async with raw.transaction():
                    await raw.execute(
                        "INSERT INTO reassignment_reason_codes (tenant_id, code, label, sort_order, active) VALUES ($1, 'BAD1', 'Bad', 1, TRUE)",
                        TENANT_A,
                    )

            # Mismatched tenant_id INSERT blocked by WITH CHECK
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
                async with raw.transaction():
                    await raw.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                    await raw.execute(
                        "INSERT INTO reassignment_reason_codes (tenant_id, code, label, sort_order, active) VALUES ($1, 'BAD2', 'Bad', 1, TRUE)",
                        TENANT_A,
                    )
        finally:
            await raw.close()
    finally:
        await eng.dispose()


async def test_narrow_lookup_policies_read_only_exact_match(pg_info: dict) -> None:
    """Lookup GUCs allow reading ONLY the exact matching row and never allow writes."""
    dc = await open_pg(pg_info, user="svc_document", pw="dev_document_pw", db="document_db")
    lid = str(uuid.uuid4())
    tok_hash = hashlib.sha256(b"tc-upload-link-token").hexdigest()
    try:
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await dc.execute(
                """
                INSERT INTO client_upload_links (
                    tenant_id, id, token_hash, request_id, request_number_label,
                    allowed_document_types, max_files, created_by_user_id, expires_at
                ) VALUES ($1, $2, $3, $4, 'SR-TC-1', ARRAY['SSI_CONFIRMATION_LETTER'], 1, $5, NOW() + INTERVAL '1 hour')
                """,
                TENANT_A, lid, tok_hash, str(uuid.uuid4()), str(uuid.uuid4()),
            )
        assert await dc.fetchval("SELECT COUNT(*) FROM client_upload_links") == 0
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", "f" * 64)
            assert await dc.fetchval("SELECT COUNT(*) FROM client_upload_links") == 0
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", tok_hash)
            assert await dc.fetchval("SELECT COUNT(*) FROM client_upload_links") == 1
            assert await dc.execute("UPDATE client_upload_links SET used_count = 1 WHERE id = $1", lid) == "UPDATE 0"
        with pytest.raises(asyncpg.InsufficientPrivilegeError, match="row-level security"):
            async with dc.transaction():
                bad = "a" * 64
                await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", bad)
                await dc.execute(
                    """
                    INSERT INTO client_upload_links (
                        tenant_id, id, token_hash, request_id, request_number_label,
                        allowed_document_types, max_files, created_by_user_id, expires_at
                    ) VALUES ($1, $2, $3, $4, 'SR-BAD', ARRAY['SSI_CONFIRMATION_LETTER'], 1, $5, NOW() + INTERVAL '1 hour')
                    """,
                    TENANT_A, str(uuid.uuid4()), bad, str(uuid.uuid4()), str(uuid.uuid4()),
                )
    finally:
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await dc.execute("DELETE FROM client_upload_links WHERE id = $1", lid)
        await dc.close()

    wc = await open_pg(pg_info, user="svc_workflow", pw="dev_workflow_pw", db="workflow_db")
    wid, rid = str(uuid.uuid4()), str(uuid.uuid4())
    try:
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await wc.execute(
                "INSERT INTO workflow_instances (tenant_id, id, request_id, template_version_id, temporal_workflow_id, status) "
                "VALUES ($1, $2, $3, $4, $5, 'ACTIVE')",
                TENANT_A, wid, rid, str(uuid.uuid4()), f"sr-{TENANT_A}-{rid}",
            )
        assert await wc.fetchval("SELECT COUNT(*) FROM workflow_instances") == 0
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.lookup_request_id', $1, true)", str(uuid.uuid4()))
            assert await wc.fetchval("SELECT COUNT(*) FROM workflow_instances") == 0
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.lookup_request_id', $1, true)", rid)
            assert await wc.fetchval("SELECT COUNT(*) FROM workflow_instances") == 1
            assert await wc.execute("UPDATE workflow_instances SET status = 'CANCELLED' WHERE id = $1", wid) == "UPDATE 0"
    finally:
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await wc.execute("DELETE FROM workflow_instances WHERE id = $1", wid)
        await wc.close()
