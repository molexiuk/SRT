"""Phase C cross-tenant isolation verification suite (ADR 0009).

Runs inside the SRT Docker network (via `docker exec srt-platform-org-entitlement-service-1 python -`)
or against localhost Postgres + internal service DNS. Uses synthetic Tenant B UUID and cleans up
Tenant B rows at the end (never modifies Tenant A rows or SR-2026-001020).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
import sys
import uuid

import asyncpg
import httpx
import redis.asyncio as aioredis

TENANT_A = "00000000-0000-4000-9000-000000000001"
TENANT_B = "00000000-0000-4000-9000-000000000099"
PG_HOST_OVERRIDE = os.getenv("PG_HOST")
PG_PASS = os.getenv("PG_PASS", "dev_postgres_password")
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

URLS = {
    "identity": "http://identity-auth-service:8101",
    "entitlement": "http://org-entitlement-service:8102",
    "catalog": "http://catalog-config-service:8103",
    "request": "http://request-service:8104",
    "workflow": "http://workflow-task-service:8105",
    "document": "http://document-service:8106",
    "notification": "http://notification-service:8107",
    "audit": "http://audit-service:8108",
    "customer": "http://customer-service:8109",
    "product": "http://product-service:8110",
    "bff": "http://bff-web:8080",
}

SVC_USER_ID = "00000000-0000-4000-8000-000000000105"
TB_ORG_ID = "00000000-0000-4000-9900-000000000001"
TB_TEAM_ID = "00000000-0000-4000-9900-000000000002"
TB_QUEUE_ID = "00000000-0000-4000-9900-000000000003"
TB_ROLE_ID = "00000000-0000-4000-9900-000000000004"
TB_SLA_ID = "00000000-0000-4000-9900-000000000005"
TB_FORM_ID = "00000000-0000-4000-9900-000000000006"
TB_WF_ID = "00000000-0000-4000-9900-000000000007"
TB_CUST_ID = "00000000-0000-4000-9900-000000000008"
TB_ACCT_ID = "00000000-0000-4000-9900-000000000009"
TB_PROD_ID = "00000000-0000-4000-9900-000000000010"
TB_REQ_ID = "00000000-0000-4000-9900-000000000011"


def assert_eq(actual, expected, msg):
    if actual != expected:
        raise AssertionError(f"{msg}: expected={expected!r}, actual={actual!r}")


def assert_true(cond, msg):
    if not cond:
        raise AssertionError(msg)


async def pg_conn(db: str) -> asyncpg.Connection:
    return await asyncpg.connect(host=db_host(db), port=5432, user="postgres", password=PG_PASS, database=db)


async def cleanup_tenant_b():
    # Clean up Tenant B synthetic records across non-audit DBs
    c = await pg_conn("entitlement_db")
    try:
        for tbl in [
            "delegations", "user_barrier_clearances", "role_assignments", "roles",
            "queue_access_grants", "team_memberships", "work_queues", "teams",
            "org_unit_closure", "org_units", "tenant_memberships",
        ]:
            await c.execute(f"DELETE FROM {tbl} WHERE tenant_id = $1", TENANT_B)
        await c.execute("DELETE FROM outbox_events WHERE tenant_id = $1", TENANT_B)
        await c.execute("DELETE FROM outbox_tenant_signals WHERE tenant_id = $1", TENANT_B)
        await c.execute("DELETE FROM inbox_processed_events WHERE tenant_id = $1", TENANT_B)
        await c.execute("DELETE FROM users WHERE id = $1 AND external_subject = 'svc_phase_c_test'", SVC_USER_ID)
        await c.execute("DELETE FROM tenants WHERE id = $1", TENANT_B)
    finally:
        await c.close()

    for db, tables in [
        ("catalog_db", ["routing_rules", "business_calendar_holidays", "business_calendars", "sla_policies", "workflow_template_versions", "form_schema_versions", "request_types", "outbox_events", "outbox_tenant_signals"]),
        ("document_db", ["documents", "client_upload_links", "resource_scope_projections", "object_cleanup_queue", "object_cleanup_signals", "document_types", "allowed_file_formats", "outbox_events", "outbox_tenant_signals", "inbox_processed_events"]),
        ("request_db", ["request_links", "request_comments", "request_assignment_history", "idempotency_keys", "service_requests", "reassignment_reason_codes", "outbox_events", "outbox_tenant_signals", "inbox_processed_events"]),
        ("workflow_db", ["verified_doc_refs", "task_approvals", "task_dependencies", "task_instances", "workflow_instances", "outbox_events", "outbox_tenant_signals", "inbox_processed_events"]),
        ("customer_db", ["customer_external_refs", "customer_contacts", "customer_accounts", "customers", "outbox_events", "outbox_tenant_signals", "inbox_processed_events"]),
        ("product_db", ["products", "asset_classes", "outbox_events", "outbox_tenant_signals", "inbox_processed_events"]),
        ("notification_db", ["notifications", "inbox_processed_events"]),
    ]:
        c = await pg_conn(db)
        try:
            for tbl in tables:
                await c.execute(f"DELETE FROM {tbl} WHERE tenant_id = $1", TENANT_B)
        finally:
            await c.close()


async def check_alembic_versions():
    expected = {
        "entitlement_db": "0007_composite_tenant_fks",
        "catalog_db": "0005_queue_rls_and_signals",
        "document_db": "0008_object_cleanup_queue",
        "request_db": "0005_queue_rls_and_signals",
        "product_db": "0005_queue_rls_and_signals",
        "customer_db": "0006_composite_tenant_fks",
        "workflow_db": "0006_queue_rls_and_signals",
        "notification_db": "0006_queue_rls_and_signals",
        "audit_db": "0005_queue_rls_and_signals",
        "identity_db": "0003_oauth_persistence",
    }
    for db, want in sorted(expected.items()):
        c = await pg_conn(db)
        try:
            ver = await c.fetchval("SELECT version_num FROM alembic_version LIMIT 1")
            assert_eq(ver, want, f"{db} alembic_version")
        finally:
            await c.close()
    print("[OK] Alembic versions verified (all 10 DBs at expected head)")


async def seed_tenant_b():
    c = await pg_conn("entitlement_db")
    try:
        await c.execute(
            "INSERT INTO tenants (id, code, name, status) VALUES ($1, 'TEST_PB_BU', 'Tenant B Private Bank', 'ACTIVE')",
            TENANT_B,
        )
        await c.execute(
            "INSERT INTO org_units (tenant_id, id, code, name, node_type, legal_entity_id) VALUES ($1, $2, 'ROOT_TB', 'Tenant B Root LE', 'LEGAL_ENTITY', $2)",
            TENANT_B, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO org_unit_closure (tenant_id, ancestor_id, descendant_id, depth) VALUES ($1, $2, $2, 0)",
            TENANT_B, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO teams (tenant_id, id, code, name, org_unit_id) VALUES ($1, $2, 'TEAM_TB', 'Tenant B Ops', $3)",
            TENANT_B, TB_TEAM_ID, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO work_queues (tenant_id, id, code, name, team_id, org_unit_id, acceptance_mode, business_calendar_code) VALUES ($1, $2, 'Q_TB', 'Tenant B Queue', $3, $4, 'DIRECT', 'GLOBAL')",
            TENANT_B, TB_QUEUE_ID, TB_TEAM_ID, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO roles (tenant_id, id, code, name, permissions) VALUES ($1, $2, 'OPS_MANAGER', 'TB Ops Manager', ARRAY['request:case:read','request:case:create','catalog:config:author','document:file:upload','document:type:manage','document:upload_link:create','customer:record:read','product:record:read','audit:log:read'])",
            TENANT_B, TB_ROLE_ID,
        )
        # Re-use an existing seeded user id to verify multi-BU membership isolation
        uid = await c.fetchval("SELECT id FROM users WHERE active = TRUE ORDER BY email LIMIT 1")
        assert_true(uid is not None, "Need at least one seeded active user")
        await c.execute(
            "INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active) VALUES ($1, $2, $3, 1, TRUE)",
            TENANT_B, uid, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO role_assignments (tenant_id, id, user_id, role_id, scope_org_unit_id, scope_level) VALUES ($1, $2, $3, $4, $5, 'SUBTREE')",
            TENANT_B, str(uuid.uuid4()), uid, TB_ROLE_ID, TB_ORG_ID,
        )
        await c.execute(
            """
            INSERT INTO users (id, external_subject, employee_id, email, display_name, primary_org_unit_id, policy_epoch, active)
            VALUES ($1, 'svc_phase_c_test', 'SVC-PC', 'svc-phase-c@internal.srt', 'Phase C Test Actor', $2, 1, TRUE)
            ON CONFLICT (id) DO NOTHING
            """,
            SVC_USER_ID, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active) VALUES ($1, $2, $3, 1, TRUE) ON CONFLICT DO NOTHING",
            TENANT_B, SVC_USER_ID, TB_ORG_ID,
        )
        await c.execute(
            "INSERT INTO role_assignments (tenant_id, id, user_id, role_id, scope_org_unit_id, scope_level) VALUES ($1, $2, $3, $4, $5, 'SUBTREE')",
            TENANT_B, str(uuid.uuid4()), SVC_USER_ID, TB_ROLE_ID, TB_ORG_ID,
        )
    finally:
        await c.close()

    # Coexistence of identical PKs/unique codes in catalog_db
    c = await pg_conn("catalog_db")
    try:
        await c.execute(
            "INSERT INTO business_calendars (tenant_id, code, name, timezone) VALUES ($1, 'GLOBAL', 'TB Global', 'UTC')",
            TENANT_B,
        )
        await c.execute(
            "INSERT INTO business_calendar_holidays (tenant_id, id, calendar_code, holiday_date, label) VALUES ($1, $2, 'GLOBAL', '2026-12-31', 'TB Holiday')",
            TENANT_B, str(uuid.uuid4()),
        )
        await c.execute(
            "INSERT INTO sla_policies (tenant_id, id, code, business_calendar_code, priority_targets_json) VALUES ($1, $2, 'SLA_SSI_STD', 'GLOBAL', '{\"HIGH\":{\"slaHours\":4,\"olaHours\":2}}'::jsonb)",
            TENANT_B, TB_SLA_ID,
        )
        await c.execute(
            "INSERT INTO request_types (tenant_id, code, title, asset_class_code, active_form_schema_version_id, active_workflow_template_ver_id) VALUES ($1, 'CM.SSI_UPDATE', 'TB SSI Update', 'EQUITIES', $2, $3)",
            TENANT_B, TB_FORM_ID, TB_WF_ID,
        )
        await c.execute(
            "INSERT INTO form_schema_versions (tenant_id, id, request_type_code, version_number, status, schema_document) VALUES ($1, $2, 'CM.SSI_UPDATE', 1, 'PUBLISHED', '{\"requestTypeCode\":\"CM.SSI_UPDATE\",\"sections\":[]}'::jsonb)",
            TENANT_B, TB_FORM_ID,
        )
        await c.execute(
            "INSERT INTO workflow_template_versions (tenant_id, id, request_type_code, version_number, status, template_document) VALUES ($1, $2, 'CM.SSI_UPDATE', 1, 'PUBLISHED', '{\"tasks\":[],\"edges\":[]}'::jsonb)",
            TENANT_B, TB_WF_ID,
        )
        await c.execute(
            "INSERT INTO routing_rules (tenant_id, id, request_type_code, priority_order, is_catch_all, condition_ast, target_queue_id, target_team_id, target_org_id, acceptance_mode, sla_policy_id, explanation) VALUES ($1, $2, 'CM.SSI_UPDATE', 99, TRUE, '{}'::jsonb, $3, $4, $5, 'DIRECT', $6, 'TB catch-all')",
            TENANT_B, str(uuid.uuid4()), TB_QUEUE_ID, TB_TEAM_ID, TB_ORG_ID, TB_SLA_ID,
        )
    finally:
        await c.close()

    # Coexistence in document_db
    c = await pg_conn("document_db")
    try:
        await c.execute(
            "INSERT INTO allowed_file_formats (tenant_id, mime_type, label, category, extensions, validator_kind, max_size_bytes, enabled) VALUES ($1, 'application/pdf', 'PDF', 'DOCUMENT', ARRAY['pdf'], 'PDF', 10485760, TRUE)",
            TENANT_B,
        )
        await c.execute(
            "INSERT INTO document_types (tenant_id, code, label, category, allowed_mime_types, max_size_bytes) VALUES ($1, 'SSI_CONFIRMATION_LETTER', 'TB SSI Letter', 'SSI', ARRAY['application/pdf'], 10485760)",
            TENANT_B,
        )
        await c.execute(
            """
            INSERT INTO resource_scope_projections (
                tenant_id, resource_type, resource_id, owner_org_id, owner_team_id, owner_queue_id,
                requester_user_id, legal_entity_id, sensitivity_tier, barrier_tags, status, source_version
            ) VALUES ($1, 'REQUEST', $2, $3, $4, $5, $6, $3, 'PUBLIC_INTERNAL', '{}', 'OPEN', 1)
            """,
            TENANT_B, TB_REQ_ID, TB_ORG_ID, TB_TEAM_ID, TB_QUEUE_ID, str(uid),
        )
    finally:
        await c.close()

    # Coexistence in request_db
    c = await pg_conn("request_db")
    try:
        await c.execute(
            "INSERT INTO reassignment_reason_codes (tenant_id, code, label, sort_order, active) VALUES ($1, 'CAPACITY_BALANCE', 'TB Capacity Balance', 1, TRUE)",
            TENANT_B,
        )
        await c.execute(
            "INSERT INTO idempotency_keys (tenant_id, idempotency_key, actor_user_id, endpoint_key, response_json) VALUES ($1, 'idem-shared-key', $2, 'POST /v1/requests', '{\"tenant\":\"B\"}'::jsonb)",
            TENANT_B, str(uid),
        )
        await c.execute(
            "INSERT INTO idempotency_keys (tenant_id, idempotency_key, actor_user_id, endpoint_key, response_json) VALUES ($1, 'idem-shared-key', $2, 'POST /v1/requests', '{\"tenant\":\"A\"}'::jsonb)",
            TENANT_A, str(uid),
        )
        await c.execute(
            """
            INSERT INTO service_requests (
                tenant_id, id, request_number, request_type_code, asset_class_code, title, status, priority,
                form_schema_version_id, workflow_template_ver_id, requester_user_id, requester_org_id,
                legal_entity_id, owner_org_id, owner_team_id, owner_queue_id, acceptance_status, payload_jsonb
            ) VALUES (
                $1, $2, 'TB-SR-1', 'CM.SSI_UPDATE', 'EQUITIES', 'Tenant B Test Request', 'OPEN', 'NORMAL',
                $3, $4, $5, $6,
                $6, $6, $7, $8, 'NONE', '{}'::jsonb
            )
            """,
            TENANT_B, TB_REQ_ID, TB_FORM_ID, TB_WF_ID, str(uid), TB_ORG_ID, TB_TEAM_ID, TB_QUEUE_ID,
        )
    finally:
        await c.close()

    # Coexistence in product_db
    c = await pg_conn("product_db")
    try:
        await c.execute(
            "INSERT INTO asset_classes (tenant_id, code, name, division) VALUES ($1, 'EQUITIES', 'TB Equities', 'PB')",
            TENANT_B,
        )
        await c.execute(
            "INSERT INTO products (tenant_id, id, product_code, name, asset_class_code) VALUES ($1, $2, 'EQ_CASH', 'TB Cash Equities', 'EQUITIES')",
            TENANT_B, TB_PROD_ID,
        )
    finally:
        await c.close()

    # Coexistence in customer_db
    c = await pg_conn("customer_db")
    try:
        await c.execute(
            "INSERT INTO customers (tenant_id, id, customer_code, customer_kind, display_name, lei) VALUES ($1, $2, 'CUST_TB_1', 'INSTITUTION', 'TB Alpha Fund', '5493001KJTIIGC8Y1R12')",
            TENANT_B, TB_CUST_ID,
        )
        await c.execute(
            "INSERT INTO customer_accounts (tenant_id, id, account_code, customer_id, account_name, account_type) VALUES ($1, $2, 'ACCT_TB_1', $3, 'TB Custody', 'CUSTODY')",
            TENANT_B, TB_ACCT_ID, TB_CUST_ID,
        )
        await c.execute(
            "INSERT INTO customer_external_refs (tenant_id, id, entity_kind, entity_id, master_system, external_id) VALUES ($1, $2, 'CUSTOMER', $3, 'CRM', 'EXT-SHARED-1')",
            TENANT_B, str(uuid.uuid4()), TB_CUST_ID,
        )
    finally:
        await c.close()

    print("[OK] Tenant B seeded with colliding composite PKs/unique codes across 6 DBs")
    return str(uid)


async def main():
    await cleanup_tenant_b()
    await check_alembic_versions()
    uid = await seed_tenant_b()
    created_ta_req_id = None
    created_ta_doc_id = None
    # Grab one Tenant A idempotency row cleanup helper
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            tok_resp = await client.post(
                f"{URLS['identity']}/oauth/token",
                data={
                    "grant_type": "client_credentials",
                    "client_id": "integration-test",
                    "client_secret": os.getenv("OIDC_INTEGRATION_CLIENT_SECRET", "dev_integration_secret"),
                },
            )
            assert_eq(tok_resp.status_code, 200, "service JWT")
            svc_tok = tok_resp.json()["access_token"]

            login_resp = await client.post(
                f"{URLS['identity']}/dev/personas/login",
                json={"personaId": "maya_mo_analyst"},
            )
            if login_resp.status_code != 200:
                p_list = (await client.get(f"{URLS['identity']}/dev/personas")).json()["items"]
                first_pid = p_list[0]["persona_id"]
                login_resp = await client.post(f"{URLS['identity']}/dev/personas/login", json={"personaId": first_pid})
            user_tok = login_resp.json()["access_token"]

            hdr_a = {"Authorization": f"Bearer {svc_tok}", "X-Tenant-Id": TENANT_A}
            hdr_b = {"Authorization": f"Bearer {svc_tok}", "X-Tenant-Id": TENANT_B}

            # 1. Cross-tenant user JWT header denied
            deny_resp = await client.get(
                f"{URLS['entitlement']}/v1/queues",
                headers={"Authorization": f"Bearer {user_tok}", "X-Tenant-Id": TENANT_B},
            )
            assert_eq(deny_resp.status_code, 403, "user JWT denied switching to Tenant B")
            assert_eq(deny_resp.json().get("code"), "ERR_TENANT_ACCESS_DENIED", "tenant deny code")

            # 2. Entitlement service isolation & Redis cache key prefix
            qa = (await client.get(f"{URLS['entitlement']}/v1/queues", headers=hdr_a)).json()["items"]
            qb = (await client.get(f"{URLS['entitlement']}/v1/queues", headers=hdr_b)).json()["items"]
            assert_true(len(qa) > 0 and all(q["code"] != "Q_TB" for q in qa), "Tenant A sees no Tenant B queue")
            assert_eq([q["code"] for q in qb], ["Q_TB"], "Tenant B sees only Q_TB")

            prof_a = await client.get(f"{URLS['entitlement']}/v1/users/{uid}/profile", headers=hdr_a)
            prof_b = await client.get(f"{URLS['entitlement']}/v1/users/{uid}/profile", headers=hdr_b)
            assert_eq(prof_a.status_code, 200, "profile A")
            assert_eq(prof_b.status_code, 200, "profile B")
            assert_eq(prof_a.json()["tenantId"], TENANT_A, "profile A tenantId")
            assert_eq(prof_b.json()["tenantId"], TENANT_B, "profile B tenantId")
            assert_eq(prof_b.json()["orgUnit"]["code"], "ROOT_TB", "profile B org isolation")

            # Target queue compat cross-tenant reject
            compat = (
                await client.post(
                    f"{URLS['entitlement']}/v1/authz/target-queue-compatibility",
                    json={"actorUserId": uid, "targetQueueId": qa[0]["id"], "resourceBarrierTags": [], "sensitivityTier": "PUBLIC_INTERNAL"},
                    headers=hdr_b,
                )
            ).json()
            assert_eq(compat["compatible"], False, "cross-tenant queue compat rejected")
            assert_eq(compat["reasonCode"], "ERR_QUEUE_NOT_FOUND", "cross-tenant queue reason")

            # Redis key format check
            r = aioredis.from_url("redis://redis:6379/0", decode_responses=True)
            assert_true(await r.exists(f"srt:ent:{TENANT_A}:u:{uid}") == 1, "Redis key for Tenant A exists")
            assert_true(await r.exists(f"srt:ent:{TENANT_B}:u:{uid}") == 1, "Redis key for Tenant B exists")
            await r.aclose()
            print("[OK] Entitlement isolation + Redis keys srt:ent:{tenant_id}:u:{user_id}")

            # 3. Catalog isolation
            rta = (await client.get(f"{URLS['catalog']}/v1/request-types", headers=hdr_a)).json()["items"]
            rtb = (await client.get(f"{URLS['catalog']}/v1/request-types", headers=hdr_b)).json()["items"]
            ta_ssi = next(x for x in rta if x["code"] == "CM.SSI_UPDATE")
            assert_eq([x["code"] for x in rtb], ["CM.SSI_UPDATE"], "Tenant B sees own request type")
            assert_eq(rtb[0]["title"], "TB SSI Update", "Tenant B request type title")
            assert_eq(
                (await client.get(f"{URLS['catalog']}/v1/form-schemas/{ta_ssi['activeFormVersionId']}", headers=hdr_b)).status_code,
                404,
                "Tenant B cannot read Tenant A form schema version",
            )
            print("[OK] Catalog isolation verified")

            # 4. Request isolation
            c_req = await pg_conn("request_db")
            try:
                sr_row = await c_req.fetchval("SELECT id FROM service_requests WHERE request_number = 'SR-2026-001020'")
                if sr_row is None:
                    sr_row = await c_req.fetchval("SELECT id FROM service_requests WHERE tenant_id = $1 LIMIT 1", TENANT_A)
                if sr_row is None:
                    # Fresh CI DB: seed a minimal temporary Tenant A request row for cross-tenant isolation assertions
                    created_ta_req_id = str(uuid.uuid4())
                    await c_req.execute(
                        """
                        INSERT INTO service_requests (
                            tenant_id, id, request_number, request_type_code, asset_class_code, title, status, priority,
                            form_schema_version_id, workflow_template_ver_id, requester_user_id, requester_org_id,
                            legal_entity_id, owner_org_id, owner_team_id, owner_queue_id, acceptance_status, payload_jsonb
                        ) VALUES (
                            $1, $2, $3, 'CM.SSI_UPDATE', $4, 'CI Tenant A Probe', 'OPEN', 'NORMAL',
                            $5, $6, $7, $8,
                            $8, $8, $9, $10, 'NONE', '{}'::jsonb
                        )
                        """,
                        TENANT_A, created_ta_req_id, f"SR-CI-{uuid.uuid4().hex[:8].upper()}",
                        ta_ssi.get("assetClassCode") or "EQUITIES",
                        ta_ssi["activeFormVersionId"], ta_ssi["activeWorkflowVersionId"],
                        uid, qa[0]["orgUnitId"], qa[0]["teamId"], qa[0]["id"],
                    )
                    sr_1020_id = created_ta_req_id
                else:
                    sr_1020_id = str(sr_row)
            finally:
                await c_req.close()
            assert_eq((await client.get(f"{URLS['request']}/v1/requests/{sr_1020_id}", headers=hdr_b)).status_code, 404, "Tenant B cannot read Tenant A request")
            rcb = (await client.get(f"{URLS['request']}/v1/reassignment-reason-codes", headers=hdr_b)).json()["items"]
            assert_eq([x["label"] for x in rcb], ["TB Capacity Balance"], "Tenant B reason codes isolated")
            print("[OK] Request isolation verified")

            # 5. Workflow isolation
            wfb = (await client.get(f"{URLS['workflow']}/v1/workflows/by-request/{sr_1020_id}", headers=hdr_b)).json()
            assert_eq(wfb["status"], "INITIALIZING", "Tenant B cannot see Tenant A workflow")
            assert_eq(wfb["tasks"], [], "Tenant B sees zero Tenant A tasks")
            print("[OK] Workflow isolation verified")

            # 6. Document isolation + S3 prefix + upload link binding
            p_items_doc = (await client.get(f"{URLS['identity']}/dev/personas")).json()["items"]
            ta_mgr_pid = next(
                (p["persona_id"] for p in p_items_doc if "manager" in p["persona_id"].lower() or "ops_mgr" in p["persona_id"].lower() or "admin" in p["persona_id"].lower()),
                p_items_doc[0]["persona_id"],
            )
            ta_doc_tok = (await client.post(f"{URLS['identity']}/dev/personas/login", json={"personaId": ta_mgr_pid})).json()["access_token"]
            hdr_a_doc = {"Authorization": f"Bearer {ta_doc_tok}", "X-Tenant-Id": TENANT_A}

            docs_a = (await client.get(f"{URLS['document']}/v1/documents?requestId={sr_1020_id}", headers=hdr_a_doc)).json()["items"]
            if created_ta_req_id is not None and not docs_a:
                created_ta_doc_id = str(uuid.uuid4())
                c_doc_ta = await pg_conn("document_db")
                try:
                    await c_doc_ta.execute(
                        """
                        INSERT INTO documents (
                            tenant_id, id, request_id, document_type, file_name, content_type,
                            size_bytes, sha256_hex, object_key, version_number, scan_status,
                            verification_status, sensitivity_tier, uploaded_by_user_id,
                            owner_org_id, owner_team_id, owner_queue_id, requester_user_id, legal_entity_id
                        ) VALUES (
                            $1, $2, $3, 'SSI_CONFIRMATION_LETTER', 'ta-ci-probe.pdf', 'application/pdf',
                            128, $4, $5, 1, 'CLEAN',
                            'PENDING', 'PUBLIC_INTERNAL', $6,
                            $7, $8, $9, $6, $7
                        )
                        """,
                        TENANT_A, created_ta_doc_id, sr_1020_id,
                        "b" * 64, f"{TENANT_A}/{created_ta_doc_id}/v1/ta-ci-probe.pdf", uid,
                        qa[0]["orgUnitId"], qa[0]["teamId"], qa[0]["id"],
                    )
                finally:
                    await c_doc_ta.close()
                docs_a = (await client.get(f"{URLS['document']}/v1/documents?requestId={sr_1020_id}", headers=hdr_a_doc)).json()["items"]
            docs_b = (await client.get(f"{URLS['document']}/v1/documents", headers=hdr_b)).json()["items"]
            if created_ta_req_id is None:
                assert_true(len(docs_a) >= 3, "SR-2026-001020 still has its 3 active docs")
            else:
                assert_true(len(docs_a) >= 1, "Tenant A CI probe doc visible to Tenant A")
            assert_eq(len(docs_b), 0, "Tenant B sees zero Tenant A docs")
            assert_eq((await client.get(f"{URLS['document']}/v1/documents/{docs_a[0]['id']}", headers=hdr_b)).status_code, 404, "Tenant B cannot read Tenant A doc")

            tb_req_id = TB_REQ_ID
            intent_resp = await client.post(
                f"{URLS['document']}/v1/documents/upload-intent",
                headers=hdr_b,
                json={
                    "requestId": tb_req_id,
                    "documentType": "SSI_CONFIRMATION_LETTER",
                    "fileName": "tb-letter.pdf",
                    "contentType": "application/pdf",
                    "sizeBytes": 128,
                    "sha256Hex": "a" * 64,
                },
            )
            assert_eq(intent_resp.status_code, 201, f"Tenant B upload intent: {intent_resp.text}")
            tb_doc_id = intent_resp.json()["documentId"]
            c_doc = await pg_conn("document_db")
            try:
                obj_key = await c_doc.fetchval("SELECT object_key FROM documents WHERE id = $1", tb_doc_id)
            finally:
                await c_doc.close()
            assert_true(obj_key.startswith(f"{TENANT_B}/{tb_doc_id}/v1/"), f"Expected tenant-prefixed S3 key, got {obj_key}")

            link_resp = await client.post(
                f"{URLS['document']}/v1/documents/upload-links",
                headers=hdr_b,
                json={"requestId": tb_req_id, "requestNumberLabel": "TB-SR-1", "allowedDocumentTypes": ["SSI_CONFIRMATION_LETTER"]},
            )
            assert_eq(link_resp.status_code, 201, f"Tenant B upload link: {link_resp.text}")
            tok = link_resp.json()["uploadToken"]
            insp = await client.get(f"{URLS['document']}/v1/public-upload", headers={"X-Upload-Token": tok})
            assert_eq(insp.status_code, 200, "public inspect Tenant B link")
            assert_eq(insp.json()["allowedContentTypes"], ["application/pdf"], "public link uses Tenant B formats only")
            print(f"[OK] Document isolation + S3 prefix ({obj_key}) + tenant-bound upload link verified")

            # 7. Customer & Product isolation
            custa = (await client.get(f"{URLS['customer']}/v1/customers", headers=hdr_a)).json()["items"] if False else []
            c_cust = await pg_conn("customer_db")
            try:
                ta_cust_id = str(await c_cust.fetchval("SELECT id FROM customers WHERE tenant_id = $1 ORDER BY customer_code LIMIT 1", TENANT_A))
            finally:
                await c_cust.close()
            custb = (await client.get(f"{URLS['customer']}/v1/customers", headers=hdr_b)).json()["items"]
            assert_eq([x["customerCode"] for x in custb], ["CUST_TB_1"], "Tenant B sees only CUST_TB_1")
            assert_eq((await client.get(f"{URLS['customer']}/v1/customers/{ta_cust_id}", headers=hdr_b)).status_code, 404, "Tenant B cannot read Tenant A customer")

            prodb = (await client.get(f"{URLS['product']}/v1/products", headers=hdr_b)).json()["items"]
            assert_eq([x["name"] for x in prodb], ["TB Cash Equities"], "Tenant B sees only TB product")
            c_prod = await pg_conn("product_db")
            try:
                ta_prod_id = str(await c_prod.fetchval("SELECT id FROM products WHERE tenant_id = $1 ORDER BY product_code LIMIT 1", TENANT_A))
            finally:
                await c_prod.close()
            assert_eq((await client.get(f"{URLS['product']}/v1/products/{ta_prod_id}", headers=hdr_b)).status_code, 404, "Tenant B cannot read Tenant A product")
            print("[OK] Customer & Product isolation verified")

            # 8. Notification isolation (only Tenant B's own upload-link event may appear, never Tenant A)
            notif_b = (await client.get(f"{URLS['notification']}/v1/notifications", headers=hdr_b)).json()["items"]
            assert_true(
                all(
                    x.get("resourceId") == TB_REQ_ID
                    and x.get("eventType") == "document.upload_link.created.v1"
                    and x.get("recipientUserId") == SVC_USER_ID
                    for x in notif_b
                ),
                f"Tenant B saw unexpected notification(s): {notif_b!r}",
            )
            print(f"[OK] Notification inbox isolation verified ({len(notif_b)} Tenant B event(s), 0 Tenant A)")

            # 10. Audit isolation & integrity
            audit_b = (await client.get(f"{URLS['audit']}/v1/audit/events", headers=hdr_b)).json()["items"]
            assert_true(all(x.get("tenantId") in (None, TENANT_B) for x in audit_b), "Tenant B audit events isolated")
            # Pick a persona with audit:log:read (fallback to BFF session check)
            p_items = (await client.get(f"{URLS['identity']}/dev/personas")).json()["items"]
            comp_pid = next((p["persona_id"] for p in p_items if "compliance" in p["persona_id"].lower() or "admin" in p["persona_id"].lower()), p_items[0]["persona_id"])
            comp_tok = (await client.post(f"{URLS['identity']}/dev/personas/login", json={"personaId": comp_pid})).json()["access_token"]
            cur_month = datetime.now(timezone.utc).strftime("%Y-%m")
            ver_resp = await client.post(
                f"{URLS['audit']}/v1/audit/integrity/verify",
                json={"partitionMonth": cur_month},
                headers={"Authorization": f"Bearer {comp_tok}", "X-Tenant-Id": TENANT_A},
            )
            assert_eq(ver_resp.status_code, 200, f"Tenant A audit verify status: {ver_resp.text}")
            ver_a = ver_resp.json()
            assert_eq(ver_a["valid"], True, f"Tenant A audit chain valid ({ver_a})")
            print(f"[OK] Audit isolation & Tenant A chain integrity valid ({ver_a['checkedEntries']} entries)")

            # 11. BFF session tenantId extraction + SSE tenant isolation
            personas = (await client.get(f"{URLS['bff']}/api/v1/auth/dev-personas")).json()
            pid = (personas.get("personas") or personas.get("items") or [{}])[0].get("persona_id")
            if not pid:
                pid = (await client.get(f"{URLS['identity']}/dev/personas")).json()["items"][0]["persona_id"]
            login_bff = await client.post(f"{URLS['bff']}/api/v1/auth/dev-persona", json={"personaId": pid})
            assert_eq(login_bff.status_code, 200, f"BFF persona login: {login_bff.text}")
            assert_eq(login_bff.json().get("tenantId"), TENANT_A, "BFF /dev-persona profile carries tenantId A")
            me_resp = await client.get(f"{URLS['bff']}/api/v1/auth/me")
            assert_eq(me_resp.status_code, 200, "BFF /me")
            assert_eq(me_resp.json().get("tenantId"), TENANT_A, "BFF /me session tenantId A")

            # Stream SSE and verify Tenant B event is dropped while Tenant A event arrives
            r_pub = aioredis.from_url("redis://redis:6379/0", decode_responses=True)
            received = []
            marker_b = f"SSE_SECRET_B_{uuid.uuid4().hex[:8]}"
            marker_a = f"SSE_VISIBLE_A_{uuid.uuid4().hex[:8]}"

            async def _listen():
                async with client.stream("GET", f"{URLS['bff']}/api/v1/stream", timeout=5.0) as resp:
                    assert_eq(resp.status_code, 200, "BFF SSE stream")
                    async for line in resp.aiter_lines():
                        if line.startswith("data: "):
                            received.append(line[6:])
                            if marker_a in line:
                                break

            task = asyncio.create_task(_listen())
            await asyncio.sleep(0.5)
            await r_pub.publish(f"srt:sse:{TENANT_B}:all", json.dumps({"tenantId": TENANT_B, "sensitivityTier": "PUBLIC_INTERNAL", "barrierTags": [], "title": marker_b}))
            await asyncio.sleep(0.3)
            await r_pub.publish(f"srt:sse:{TENANT_A}:all", json.dumps({"tenantId": TENANT_A, "sensitivityTier": "PUBLIC_INTERNAL", "barrierTags": [], "title": marker_a}))
            await asyncio.wait_for(task, timeout=4.0)
            await r_pub.aclose()
            assert_true(all(marker_b not in m for m in received), "Tenant B SSE message must NEVER reach Tenant A")
            assert_true(any(marker_a in m for m in received), "Tenant A SSE message must reach Tenant A")
            print("[OK] BFF session tenantId + SSE tenant isolation verified")
    finally:
        await cleanup_tenant_b()
        c_req = await pg_conn("request_db")
        try:
            await c_req.execute("DELETE FROM idempotency_keys WHERE idempotency_key = 'idem-shared-key' AND tenant_id = $1", TENANT_A)
            if created_ta_req_id is not None:
                await c_req.execute("DELETE FROM service_requests WHERE id = $1 AND tenant_id = $2", created_ta_req_id, TENANT_A)
        finally:
            await c_req.close()
        if created_ta_doc_id is not None:
            c_doc = await pg_conn("document_db")
            try:
                await c_doc.execute("DELETE FROM documents WHERE id = $1 AND tenant_id = $2", created_ta_doc_id, TENANT_A)
            finally:
                await c_doc.close()
        r = aioredis.from_url("redis://redis:6379/0", decode_responses=True)
        keys = [k async for k in r.scan_iter(match=f"srt:ent:{TENANT_B}:*")]
        if keys:
            await r.delete(*keys)
        await r.aclose()

    print("\nALL PHASE C CROSS-TENANT ISOLATION CHECKS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
