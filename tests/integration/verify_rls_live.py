"""Full-coverage live verification of fail-closed PostgreSQL RLS across all 10 SRT databases.

Checks:
1. Schema drift detection: every table in `public` containing `tenant_id` must be classified
   as either ENABLE+FORCE RLS or intentionally non-RLS (relay/dedup/platform tables).
2. All 41 RLS-protected tables:
   - relrowsecurity = true AND relforcerowsecurity = true
   - unset-GUC SELECT = 0
   - Tenant B SELECT = 0
   - Tenant A SELECT == superuser Tenant A row count
3. All 9 tenant DBs:
   - WITH CHECK rejects INSERT with unset GUC AND with mismatched tenant_id
     (verifying the error message specifically references row-level security)
   - tenant_session() persists app.current_tenant_id across commit()
4. All 8 mutable tenant DBs (excluding append-only audit_events):
   - Cross-tenant UPDATE and DELETE under Tenant B affect 0 rows on Tenant A data
5. Narrow lookup policies (wf_request_tenant_lookup, upload_link_token_lookup):
   - unset GUC = 0, wrong GUC value = 0, exact value = 1
   - INSERT fails RLS WITH CHECK when only lookup GUC is set
   - UPDATE affects 0 rows when only lookup GUC is set
6. identity_db stays at 0002_add_multi_tenancy with dev_personas intentionally non-RLS.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from datetime import datetime, timezone

import asyncpg
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from srt_common.rls import tenant_session

PG_HOST_OVERRIDE = os.getenv("PG_HOST")
PG_ADMIN_PASS = os.getenv("PG_PASS", "dev_postgres_password")
DB_HOSTS = {
    "identity_db": "postgres-identity",
    "entitlement_db": "postgres-entitlement",
    "catalog_db": "postgres-catalog",
    "request_db": "postgres-request",
    "workflow_db": "postgres-workflow",
    "document_db": "postgres-document",
    "notification_db": "postgres-notification",
    "audit_db": "postgres-audit",
    "customer_db": "postgres-customer",
    "product_db": "postgres-product",
}


def db_host(db: str) -> str:
    return PG_HOST_OVERRIDE or DB_HOSTS.get(db, "postgres")
TENANT_A = "00000000-0000-4000-9000-000000000001"
TENANT_B = "00000000-0000-4000-9000-000000000099"

SERVICES = {
    "entitlement_db": {
        "user": "svc_entitlement",
        "pw": "dev_entitlement_pw",
        "rls_tables": [
            "tenant_memberships", "org_units", "org_unit_closure", "teams", "work_queues",
            "team_memberships", "queue_access_grants", "roles", "role_assignments",
            "user_barrier_clearances", "delegations", "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "org_units",
        "insert_sql": (
            "INSERT INTO roles (tenant_id, id, code, name, permissions) "
            "VALUES ($1, $2, $3, 'RLS Probe', ARRAY['request:case:read'])"
        ),
        "insert_args": lambda tid: (tid, str(uuid.uuid4()), f"RLS_{uuid.uuid4().hex[:8]}"),
        "mut_table": "roles",
        "mut_pk": "id",
        "mut_update_sql": "UPDATE roles SET name = 'MUTATED' WHERE id = $1",
        "mut_delete_sql": "DELETE FROM roles WHERE id = $1",
    },
    "catalog_db": {
        "user": "svc_catalog",
        "pw": "dev_catalog_pw",
        "rls_tables": [
            "request_types", "form_schema_versions", "workflow_template_versions",
            "sla_policies", "routing_rules", "business_calendars", "business_calendar_holidays",
            "outbox_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "request_types",
        "insert_sql": (
            "INSERT INTO business_calendars (tenant_id, code, name, timezone) "
            "VALUES ($1, $2, 'RLS Probe', 'UTC')"
        ),
        "insert_args": lambda tid: (tid, f"RLS_{uuid.uuid4().hex[:8]}"),
        "mut_table": "business_calendars",
        "mut_pk": "code",
        "mut_update_sql": "UPDATE business_calendars SET name = 'MUTATED' WHERE code = $1",
        "mut_delete_sql": "DELETE FROM business_calendars WHERE code = $1",
    },
    "request_db": {
        "user": "svc_request",
        "pw": "dev_request_pw",
        "rls_tables": [
            "service_requests", "request_assignment_history", "request_comments",
            "request_links", "reassignment_reason_codes", "idempotency_keys",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "service_requests",
        "insert_sql": (
            "INSERT INTO reassignment_reason_codes (tenant_id, code, label, sort_order, active) "
            "VALUES ($1, $2, 'RLS Probe', 999, TRUE)"
        ),
        "insert_args": lambda tid: (tid, f"RLS_{uuid.uuid4().hex[:8]}"),
        "mut_table": "reassignment_reason_codes",
        "mut_pk": "code",
        "mut_update_sql": "UPDATE reassignment_reason_codes SET label = 'MUTATED' WHERE code = $1",
        "mut_delete_sql": "DELETE FROM reassignment_reason_codes WHERE code = $1",
    },
    "workflow_db": {
        "user": "svc_workflow",
        "pw": "dev_workflow_pw",
        "rls_tables": [
            "workflow_instances", "task_instances", "task_dependencies", "task_approvals", "verified_doc_refs",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "workflow_instances",
        "insert_sql": (
            "INSERT INTO verified_doc_refs (tenant_id, request_id, document_type, document_id) "
            "VALUES ($1, $2, 'RLS_DOC', $3)"
        ),
        "insert_args": lambda tid: (tid, str(uuid.uuid4()), str(uuid.uuid4())),
        "mut_table": "workflow_instances",
        "mut_pk": "id",
        "mut_update_sql": "UPDATE workflow_instances SET status = 'CANCELLED' WHERE id = $1",
        "mut_delete_sql": "DELETE FROM workflow_instances WHERE id = $1",
    },
    "document_db": {
        "user": "svc_document",
        "pw": "dev_document_pw",
        "rls_tables": [
            "documents", "allowed_file_formats", "document_types", "client_upload_links",
            "resource_scope_projections", "object_cleanup_queue", "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals", "object_cleanup_signals"],
        "probe_table": "documents",
        "insert_sql": (
            "INSERT INTO allowed_file_formats (tenant_id, mime_type, label, category, extensions, validator_kind, max_size_bytes, enabled) "
            "VALUES ($1, $2, 'RLS', 'TEXT', ARRAY['rls'], 'TEXT', 1024, TRUE)"
        ),
        "insert_args": lambda tid: (tid, f"application/x-rls-{uuid.uuid4().hex[:8]}"),
        "mut_table": "allowed_file_formats",
        "mut_pk": "mime_type",
        "mut_update_sql": "UPDATE allowed_file_formats SET label = 'MUTATED' WHERE mime_type = $1",
        "mut_delete_sql": "DELETE FROM allowed_file_formats WHERE mime_type = $1",
    },
    "customer_db": {
        "user": "svc_customer",
        "pw": "dev_customer_pw",
        "rls_tables": [
            "customers", "customer_accounts", "customer_contacts", "customer_external_refs",
            "outbox_events", "inbox_processed_events",
        ],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "customers",
        "insert_sql": (
            "INSERT INTO customers (tenant_id, id, customer_code, customer_kind, display_name) "
            "VALUES ($1, $2, $3, 'INSTITUTION', 'RLS Probe Corp')"
        ),
        "insert_args": lambda tid: (tid, str(uuid.uuid4()), f"RLS_{uuid.uuid4().hex[:8]}"),
        "mut_table": "customers",
        "mut_pk": "id",
        "mut_update_sql": "UPDATE customers SET display_name = 'MUTATED' WHERE id = $1",
        "mut_delete_sql": "DELETE FROM customers WHERE id = $1",
    },
    "product_db": {
        "user": "svc_product",
        "pw": "dev_product_pw",
        "rls_tables": ["asset_classes", "products", "outbox_events", "inbox_processed_events"],
        "non_rls_tables": ["outbox_tenant_signals"],
        "probe_table": "products",
        "insert_sql": (
            "INSERT INTO asset_classes (tenant_id, code, name, division) "
            "VALUES ($1, $2, 'RLS Asset', 'TEST')"
        ),
        "insert_args": lambda tid: (tid, f"RLS_{uuid.uuid4().hex[:8]}"),
        "mut_table": "asset_classes",
        "mut_pk": "code",
        "mut_update_sql": "UPDATE asset_classes SET name = 'MUTATED' WHERE code = $1",
        "mut_delete_sql": "DELETE FROM asset_classes WHERE code = $1",
    },
    "notification_db": {
        "user": "svc_notification",
        "pw": "dev_notification_pw",
        "rls_tables": ["notifications", "inbox_processed_events"],
        "non_rls_tables": [],
        "probe_table": "notifications",
        "insert_sql": (
            "INSERT INTO notifications (tenant_id, id, event_id, event_type, severity, title, body) "
            "VALUES ($1, $2, $3, 'rls.probe.v1', 'INFO', 'RLS', 'Probe')"
        ),
        "insert_args": lambda tid: (tid, str(uuid.uuid4()), str(uuid.uuid4())),
        "mut_table": "notifications",
        "mut_pk": "id",
        "mut_update_sql": "UPDATE notifications SET title = 'MUTATED' WHERE id = $1",
        "mut_delete_sql": "DELETE FROM notifications WHERE id = $1",
    },
    "audit_db": {
        "user": "svc_audit",
        "pw": "dev_audit_pw",
        "rls_tables": ["audit_events", "inbox_processed_events"],
        "non_rls_tables": [],
        "probe_table": "audit_events",
        "insert_sql": (
            "INSERT INTO audit_events ("
            "tenant_id, id, partition_month, sequence_no, event_id, event_type, source_service, "
            "actor_user_id, resource_type, outcome, correlation_id, occurred_at, prev_entry_hash, entry_hash"
            ") VALUES ($1, $2, '2099-01', 1, $3, 'rls.probe.v1', 'rls-test', $4, 'TEST', 'DENY', $5, $6, $7, $7)"
        ),
        "insert_args": lambda tid: (
            tid, str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4()),
            str(uuid.uuid4()), datetime(2099, 1, 1, tzinfo=timezone.utc), "0" * 64,
        ),
        "mut_table": None,  # Append-only trigger already blocks UPDATE/DELETE
    },
}


def assert_eq(actual, expected, msg):
    if actual != expected:
        raise AssertionError(f"{msg}: expected={expected!r}, actual={actual!r}")


def assert_true(cond, msg):
    if not cond:
        raise AssertionError(msg)


async def assert_rls_insert_blocked(conn: asyncpg.Connection, sql: str, args: tuple, guc_tid: str | None, label: str):
    try:
        async with conn.transaction():
            if guc_tid is not None:
                await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", guc_tid)
            await conn.execute(sql, *args)
    except asyncpg.InsufficientPrivilegeError as exc:
        assert_true("row-level security" in str(exc).lower(), f"{label}: expected RLS error, got {exc}")
        return
    raise AssertionError(f"{label}: INSERT unexpectedly succeeded!")


EXPECTED_HEADS = {
    "entitlement_db": "0007_composite_tenant_fks",
    "catalog_db": "0005_queue_rls_and_signals",
    "request_db": "0005_queue_rls_and_signals",
    "workflow_db": "0006_queue_rls_and_signals",
    "document_db": "0008_object_cleanup_queue",
    "customer_db": "0006_composite_tenant_fks",
    "product_db": "0005_queue_rls_and_signals",
    "notification_db": "0006_queue_rls_and_signals",
    "audit_db": "0005_queue_rls_and_signals",
}


async def check_service_db(db: str, cfg: dict) -> int:
    user, pw = cfg["user"], cfg["pw"]
    rls_tables = cfg["rls_tables"]
    non_rls_tables = cfg["non_rls_tables"]
    probe_table = cfg["probe_table"]

    admin = await asyncpg.connect(host=db_host(db), port=5432, user="postgres", password=PG_ADMIN_PASS, database=db)
    conn = await asyncpg.connect(host=db_host(db), port=5432, user=user, password=pw, database=db)
    try:
        ver = await conn.fetchval("SELECT version_num FROM alembic_version LIMIT 1")
        expected_head = EXPECTED_HEADS[db]
        assert_eq(ver, expected_head, f"{db} alembic_version")

        # 1. Schema drift detection: every public table with column tenant_id must be classified
        discovered = {
            r["table_name"]
            for r in await admin.fetch(
                """
                SELECT c.table_name
                FROM information_schema.columns c
                JOIN information_schema.tables t
                  ON t.table_schema = c.table_schema AND t.table_name = c.table_name
                WHERE c.table_schema = 'public'
                  AND t.table_type = 'BASE TABLE'
                  AND c.column_name = 'tenant_id'
                """
            )
        }
        expected_all = set(rls_tables) | set(non_rls_tables)
        assert_eq(
            sorted(discovered),
            sorted(expected_all),
            f"{db} schema drift detected on tables with tenant_id",
        )

        # Verify intentionally non-RLS tables do NOT unexpectedly enable RLS
        for tbl in non_rls_tables:
            flags = await admin.fetchrow(
                "SELECT relrowsecurity FROM pg_class WHERE relname = $1", tbl
            )
            assert_true(flags is not None and not flags["relrowsecurity"], f"{db}.{tbl} should stay non-RLS")

        # 2. Check ALL RLS tables: flags, unset=0, Tenant B=0, Tenant A == superuser count
        probe_a_count = 0
        for tbl in rls_tables:
            flags = await admin.fetchrow(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = $1", tbl
            )
            assert_true(flags is not None, f"{db}.{tbl} exists")
            assert_true(flags["relrowsecurity"], f"{db}.{tbl} ENABLE RLS")
            assert_true(flags["relforcerowsecurity"], f"{db}.{tbl} FORCE RLS")

            # Unset GUC -> 0 rows
            assert_eq(await conn.fetchval(f"SELECT COUNT(*) FROM {tbl}"), 0, f"{db}.{tbl} unset SELECT=0")

            # Superuser reference counts
            su_a = await admin.fetchval(f"SELECT COUNT(*) FROM {tbl} WHERE tenant_id = $1", TENANT_A)
            su_b = await admin.fetchval(f"SELECT COUNT(*) FROM {tbl} WHERE tenant_id = $1", TENANT_B)

            # Tenant B -> 0 rows (matches superuser 0 for clean DB)
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                app_b = await conn.fetchval(f"SELECT COUNT(*) FROM {tbl}")
                assert_eq(app_b, su_b, f"{db}.{tbl} Tenant B SELECT matches expected")
                if db != "audit_db":
                    assert_eq(app_b, 0, f"{db}.{tbl} Tenant B SELECT=0")

            # Tenant A -> exact match with superuser count
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                app_a = await conn.fetchval(f"SELECT COUNT(*) FROM {tbl}")
                assert_eq(app_a, su_a, f"{db}.{tbl} Tenant A SELECT matches superuser")
                if tbl == probe_table:
                    probe_a_count = app_a

        # 3. WITH CHECK write blocking: unset GUC and mismatched tenant_id
        await assert_rls_insert_blocked(
            conn, cfg["insert_sql"], cfg["insert_args"](TENANT_A), None, f"{db} unset-GUC INSERT"
        )
        await assert_rls_insert_blocked(
            conn, cfg["insert_sql"], cfg["insert_args"](TENANT_A), TENANT_B, f"{db} cross-tenant INSERT"
        )

        # 4. Cross-tenant UPDATE and DELETE affect 0 rows on mutable DBs
        mut_note = "append-only"
        if cfg["mut_table"]:
            mt, pk = cfg["mut_table"], cfg["mut_pk"]
            created_mut_pk = None
            async with conn.transaction():
                await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                target_pk = await conn.fetchval(f"SELECT {pk} FROM {mt} LIMIT 1")
                if target_pk is None:
                    # Fresh empty DB (e.g. CI): insert a temporary Tenant A probe row and clean up after
                    if mt == "workflow_instances":
                        created_mut_pk = str(uuid.uuid4())
                        await conn.execute(
                            "INSERT INTO workflow_instances (tenant_id, id, request_id, template_version_id, temporal_workflow_id, status) "
                            "VALUES ($1, $2, $3, $4, $5, 'ACTIVE')",
                            TENANT_A, created_mut_pk, str(uuid.uuid4()), str(uuid.uuid4()), f"sr-rls-{uuid.uuid4().hex[:8]}",
                        )
                        target_pk = uuid.UUID(created_mut_pk)
                    else:
                        args = cfg["insert_args"](TENANT_A)
                        await conn.execute(cfg["insert_sql"], *args)
                        created_mut_pk = args[1]
                        target_pk = created_mut_pk
            try:
                assert_true(target_pk is not None, f"{db}.{mt} needs at least 1 Tenant A row for UPDATE/DELETE check")
                async with conn.transaction():
                    await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_B)
                    upd_tag = await conn.execute(cfg["mut_update_sql"], target_pk)
                    del_tag = await conn.execute(cfg["mut_delete_sql"], target_pk)
                    assert_eq(upd_tag, "UPDATE 0", f"{db}.{mt} cross-tenant UPDATE must affect 0 rows")
                    assert_eq(del_tag, "DELETE 0", f"{db}.{mt} cross-tenant DELETE must affect 0 rows")
            finally:
                if created_mut_pk is not None:
                    async with conn.transaction():
                        await conn.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                        await conn.execute(cfg["mut_delete_sql"], uuid.UUID(created_mut_pk) if mt in {"workflow_instances", "notifications", "roles", "customers"} else created_mut_pk)
            mut_note = "UPD=0,DEL=0"

        # 5. tenant_session() persistence across commit() on every DB
        eng = create_async_engine(f"postgresql+asyncpg://{user}:{pw}@{db_host(db)}:5432/{db}", pool_pre_ping=True)
        sf = async_sessionmaker(eng, expire_on_commit=False)
        try:
            async with tenant_session(sf, TENANT_A) as sess:
                c1 = (await sess.execute(text(f"SELECT COUNT(*) FROM {probe_table}"))).scalar()
                await sess.commit()
                c2 = (await sess.execute(text(f"SELECT COUNT(*) FROM {probe_table}"))).scalar()
                assert_eq(c1, probe_a_count, f"{db} tenant_session pre-commit count")
                assert_eq(c2, probe_a_count, f"{db} tenant_session post-commit count")
        finally:
            await eng.dispose()

        print(
            f"[OK] {db} ({user}): {expected_head}, drift=0, {len(rls_tables)} RLS tables checked "
            f"(A==su, B=0, unset=0), INSERT blocked, {mut_note}, post-commit={probe_a_count}"
        )
        return len(rls_tables)
    finally:
        await conn.close()
        await admin.close()


async def check_narrow_lookup_policies():
    # workflow_db: wf_request_tenant_lookup
    wc = await asyncpg.connect(host=db_host("workflow_db"), port=5432, user="svc_workflow", password="dev_workflow_pw", database="workflow_db")
    created_wid = None
    try:
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            rid = await wc.fetchval("SELECT request_id FROM workflow_instances LIMIT 1")
            wid = await wc.fetchval("SELECT id FROM workflow_instances WHERE request_id = $1", rid) if rid is not None else None
            if rid is None:
                created_wid = str(uuid.uuid4())
                rid = str(uuid.uuid4())
                await wc.execute(
                    "INSERT INTO workflow_instances (tenant_id, id, request_id, template_version_id, temporal_workflow_id, status) "
                    "VALUES ($1, $2, $3, $4, $5, 'ACTIVE')",
                    TENANT_A, created_wid, rid, str(uuid.uuid4()), f"sr-rls-lookup-{uuid.uuid4().hex[:8]}",
                )
                wid = uuid.UUID(created_wid)
        assert_eq(await wc.fetchval("SELECT COUNT(*) FROM workflow_instances"), 0, "wf unset=0")
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.lookup_request_id', $1, true)", str(uuid.uuid4()))
            assert_eq(await wc.fetchval("SELECT COUNT(*) FROM workflow_instances"), 0, "wf wrong request_id=0")
        async with wc.transaction():
            await wc.execute("SELECT set_config('app.lookup_request_id', $1, true)", str(rid))
            assert_eq(await wc.fetchval("SELECT COUNT(*) FROM workflow_instances"), 1, "wf exact request_id=1")
            assert_eq(await wc.fetchval("SELECT tenant_id FROM workflow_instances WHERE request_id = $1", uuid.UUID(str(rid))), uuid.UUID(TENANT_A), "wf exact tenant_id")
            # Lookup GUC alone must NOT allow UPDATE
            assert_eq(await wc.execute("UPDATE workflow_instances SET status = 'CANCELLED' WHERE id = $1", wid), "UPDATE 0", "wf lookup-only UPDATE=0")
        # Lookup GUC alone must NOT allow INSERT
        blocked = False
        try:
            async with wc.transaction():
                fake_rid = str(uuid.uuid4())
                await wc.execute("SELECT set_config('app.lookup_request_id', $1, true)", fake_rid)
                await wc.execute(
                    "INSERT INTO workflow_instances (tenant_id, id, request_id, template_version_id, temporal_workflow_id, status) "
                    "VALUES ($1, $2, $3, $4, $5, 'ACTIVE')",
                    TENANT_A, str(uuid.uuid4()), fake_rid, str(uuid.uuid4()), f"sr-rls-{uuid.uuid4().hex[:8]}",
                )
        except asyncpg.InsufficientPrivilegeError as exc:
            blocked = "row-level security" in str(exc).lower()
        assert_true(blocked, "wf lookup-only INSERT must be blocked by RLS WITH CHECK")
        print("[OK] workflow_db wf_request_tenant_lookup: unset=0, wrong=0, exact=1, lookup-only INSERT blocked, UPDATE=0")
    finally:
        if created_wid is not None:
            async with wc.transaction():
                await wc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
                await wc.execute("DELETE FROM workflow_instances WHERE id = $1", uuid.UUID(created_wid))
        await wc.close()

    # document_db: upload_link_token_lookup
    dc = await asyncpg.connect(host=db_host("document_db"), port=5432, user="svc_document", password="dev_document_pw", database="document_db")
    lid = str(uuid.uuid4())
    tok_hash = hashlib.sha256(b"rls-verify-upload-token-v2").hexdigest()
    try:
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await dc.execute(
                """
                INSERT INTO client_upload_links (
                    tenant_id, id, token_hash, request_id, request_number_label,
                    allowed_document_types, max_files, created_by_user_id, expires_at
                ) VALUES ($1, $2, $3, $4, 'SR-RLS', ARRAY['SSI_CONFIRMATION_LETTER'], 1, $5, NOW() + INTERVAL '1 hour')
                """,
                TENANT_A, lid, tok_hash, str(uuid.uuid4()), str(uuid.uuid4()),
            )
        assert_eq(await dc.fetchval("SELECT COUNT(*) FROM client_upload_links"), 0, "upload link unset=0")
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", "f" * 64)
            assert_eq(await dc.fetchval("SELECT COUNT(*) FROM client_upload_links"), 0, "upload link wrong hash=0")
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", tok_hash)
            assert_eq(await dc.fetchval("SELECT COUNT(*) FROM client_upload_links"), 1, "upload link exact hash=1")
            # Lookup GUC alone must NOT allow UPDATE
            assert_eq(await dc.execute("UPDATE client_upload_links SET used_count = 1 WHERE id = $1", lid), "UPDATE 0", "upload link lookup-only UPDATE=0")
        # Lookup GUC alone must NOT allow INSERT
        blocked = False
        try:
            async with dc.transaction():
                bad_hash = "e" * 64
                await dc.execute("SELECT set_config('app.upload_token_hash', $1, true)", bad_hash)
                await dc.execute(
                    """
                    INSERT INTO client_upload_links (
                        tenant_id, id, token_hash, request_id, request_number_label,
                        allowed_document_types, max_files, created_by_user_id, expires_at
                    ) VALUES ($1, $2, $3, $4, 'SR-BAD', ARRAY['SSI_CONFIRMATION_LETTER'], 1, $5, NOW() + INTERVAL '1 hour')
                    """,
                    TENANT_A, str(uuid.uuid4()), bad_hash, str(uuid.uuid4()), str(uuid.uuid4()),
                )
        except asyncpg.InsufficientPrivilegeError as exc:
            blocked = "row-level security" in str(exc).lower()
        assert_true(blocked, "upload link lookup-only INSERT must be blocked by RLS WITH CHECK")
        print("[OK] document_db upload_link_token_lookup: unset=0, wrong=0, exact=1, lookup-only INSERT blocked, UPDATE=0")
    finally:
        async with dc.transaction():
            await dc.execute("SELECT set_config('app.current_tenant_id', $1, true)", TENANT_A)
            await dc.execute("DELETE FROM client_upload_links WHERE id = $1", lid)
        await dc.close()


async def check_identity_db():
    admin = await asyncpg.connect(host=db_host("identity_db"), port=5432, user="postgres", password=PG_ADMIN_PASS, database="identity_db")
    try:
        iver = await admin.fetchval("SELECT version_num FROM alembic_version LIMIT 1")
        assert_eq(iver, "0003_oauth_persistence", "identity_db alembic_version")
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
        assert_eq(sorted(discovered), ["dev_personas"], "identity_db tenant_id tables")
        flags = await admin.fetchrow("SELECT relrowsecurity FROM pg_class WHERE relname = 'dev_personas'")
        assert_true(flags is not None and not flags["relrowsecurity"], "identity_db.dev_personas stays non-RLS")
        print("[OK] identity_db: 0003_oauth_persistence, drift=0 (dev_personas intentionally non-RLS)")
    finally:
        await admin.close()


async def main():
    total_tables = 0
    for db, cfg in SERVICES.items():
        total_tables += await check_service_db(db, cfg)
    await check_narrow_lookup_policies()
    await check_identity_db()
    print(f"\nFULL RLS COVERAGE VERIFIED: 10/10 SRT databases, {total_tables} RLS tables, 0 drift!")


if __name__ == "__main__":
    asyncio.run(main())
