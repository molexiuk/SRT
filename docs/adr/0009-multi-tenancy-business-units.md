# 09 — Multi-Tenancy (Business Units) and Standalone Service Contracts

- **Status:** Partially Implemented — Phases A, B, C & Fail-Closed PostgreSQL RLS Live; Phase D Deferred
- **Date:** 2026-12-28 *(Updated: 2026-12-29)*

## Context
Every SRT microservice (`identity-auth-service`, `org-entitlement-service`, `catalog-config-service`, `request-service`, `workflow-task-service`, `document-service`, `notification-service`, `audit-service`, `customer-service`, `product-service`) is designed to operate **independently** and support multiple business lines or client applications — not just the single SRT web SPA.

Over time, `org-entitlement-service` will evolve from a single-organization directory into a **multi-tenant** authority where each business unit (tenant) owns its own org hierarchy, teams, queues, roles, barrier clearances, request types, forms, workflows, routing rules, business calendars, document types, file format policies, reassignment reason codes, customer/product integrations, and audit verification scope.

Today's contracts do not yet carry a first-class tenant identifier:
- `identity-auth-service` (`app/keys.py`) mints user JWTs without a tenant claim and service JWTs with `idp_groups: ["SRT_INTERNAL_SERVICE"]` (without explicit `token_use` / `client_id` claims).
- `srt_common.auth.AuthContext` has no `tenant_id` or `is_service_principal` fields.
- `contracts/events/event-envelope.schema.json` sets `"additionalProperties": false` and includes `srtorgid`, `srtactorid`, `srtonbehalfof`, `srtsensitivity`, and `srtbarriertags`, but no `srttenantid`.
- `bff-web` currently holds an edge-only `entitlement:org:manage` guard on `GET /api/v1/admin/org/users/:id/profile` and `POST /api/v1/admin/org/authz/check`, which other standalone callers bypassing `bff-web` would not receive.

## Decision

### 1. Tenant Model & Reserved Default Identifier
- A **tenant** represents an isolated business unit (e.g., `CIB_MARKETS`, `IB_ADVISORY`, `WEALTH_MGMT`, `ASSET_SERVICING`) registered in `org-entitlement-service`:
  - `tenants (id UUID PK, code VARCHAR(64) UNIQUE, name VARCHAR(200), status VARCHAR(24), idp_issuer TEXT, allowed_email_domains TEXT[], config_json JSONB, created_at TIMESTAMPTZ)`
- Reserve a single bootstrap tenant UUID for existing Phase 1 data (distinct from `SYSTEM_ACTOR_ID = 00000000-0000-0000-0000-000000000000`):
  - `DEFAULT_TENANT_ID = "00000000-0000-4000-9000-000000000001"` (`code = "DEFAULT_CIB"`).
- Optionally reserve `GLOBAL_TEMPLATE_TENANT_ID = "00000000-0000-4000-9000-000000000000"` strictly for **inheritable baseline registries** (see Section 4) — never for operational cases, documents, or audit records.

### 2. Identity, JWT & `AuthContext` Contract
Extend `identity-auth-service` and `services/_common/srt_common/auth.py` with backward-compatible claims:

| Claim / Field | User JWT | Service JWT (`client_credentials`) | Purpose |
| --- | --- | --- | --- |
| `srt_user_id` | User UUID | Service principal UUID | Existing actor identity |
| `srt_tenant_id` | Active/default tenant UUID | Optional target tenant UUID | Canonical tenant context for request |
| `srt_tenant_ids` | Array of allowed tenant UUIDs (optional) | Allowed tenants or `["*"]` | Enables cross-BU user switching |
| `token_use` | `"user"` | `"service"` | Cleanly separates end-user vs S2S callers |
| `client_id` | Client app ID (e.g. `srt-web-bff`) | Calling service ID (e.g. `workflow-task-service`) | Audit & S2S allowlist |
| `idp_groups` | Corporate IdP groups | `["SRT_INTERNAL_SERVICE"]` | Existing claim retained |

**`AuthContext` additions:**
```python
tenant_id: str = DEFAULT_TENANT_ID
is_service_principal: bool = False
client_id: str | None = None
```

**Tenant selection & enforcement rules:**
1. Active tenant resolves from the `X-Tenant-Id` header if supplied, otherwise from JWT `srt_tenant_id`, otherwise `DEFAULT_TENANT_ID` (during Phase 1 compatibility window only; required once strict mode is enabled).
2. If `X-Tenant-Id` differs from the caller's token `srt_tenant_id`, `org-entitlement-service` **must** verify that the user holds an active `tenant_memberships` record in that tenant (else `403 ERR_TENANT_ACCESS_DENIED`). Service principals (`token_use == "service"`) may impersonate a tenant strictly from `srttenantid` or explicit `X-Tenant-Id` when allowlisted.
3. **Standalone PDP enforcement:** `org-entitlement-service` stops relying on `bff-web` for endpoint guards. On `GET /v1/users/{user_id}/profile` and `POST /v1/authz/check`, `is_service_principal == True` bypasses the admin check (or checks S2S allowlist), while any end-user token **must** hold `entitlement:org:manage` within the active tenant (or be inspecting its own `user_id` on `/profile`).

### 3. CloudEvents v1.0 Envelope Contract
Update `contracts/events/event-envelope.schema.json` and `services/_common/srt_common/events.py` (`build_cloudevent`):
- Add `srttenantid` (`type: "string", format: "uuid"`).
- During migration, accept missing `srttenantid` as `DEFAULT_TENANT_ID` in consumers; once all producers emit it, add `"srttenantid"` to `required`.
- Consumers (`workflow-task-service`, `request-service`, `notification-service`, `audit-service`, `org-entitlement-service` invalidation) must scope every DB write, cache invalidation, and SSE broadcast using `envelope["srttenantid"]`.
- `outbox_events` and `inbox_processed_events` gain a nullable-then-NOT-NULL `tenant_id UUID` column for observability, DLQ replay, and per-tenant metrics.

### 4. Per-Service Data, Cache & Storage Isolation Matrix

Every service enforces `tenant_id` in SQL (`WHERE tenant_id = :tid`) **plus** optional PostgreSQL Row-Level Security (`SET LOCAL app.current_tenant_id = :tid`) as defense-in-depth before enabling multi-tenant traffic.

| Service / DB | Strictly Tenant-Isolated Tables | Optional Global Baseline + Tenant Override | Unique Keys / Extra Isolation |
| --- | --- | --- | --- |
| `org-entitlement-service` (`entitlement_db`) | `org_units`, `org_unit_closure`, `teams`, `work_queues`, `queue_access_grants`, `team_memberships`, `roles`, `role_assignments`, `user_barrier_clearances`, `delegations` | `tenants` (platform-level registry) | `users` stays globally identifiable by `(external_subject, email)` with `tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active)` so one employee can belong to multiple business units with distinct roles/epochs. Redis cache key: `srt:ent:{tenant_id}:u:{user_id}`. |
| `catalog-config-service` (`catalog_db`) | `request_types`, `form_schema_versions`, `workflow_template_versions`, `routing_rules`, `sla_policies` | `business_calendars`, `business_calendar_holidays` | `UNIQUE (tenant_id, code)` on request types, SLA policies, calendars; `UNIQUE (tenant_id, request_type_code, version_number)` on versions. |
| `request-service` (`request_db`) | `service_requests`, `request_assignment_history`, `request_comments`, `request_links`, `idempotency_keys` | `reassignment_reason_codes` | Per-tenant request numbering sequence prefix optional; `UNIQUE (tenant_id, request_number)`. `idempotency_keys` PK includes `tenant_id`. |
| `workflow-task-service` (`workflow_db`) | `workflow_instances`, `task_instances`, `task_dependencies`, `task_approvals`, `verified_doc_refs` | — | Temporal records `TenantId` search attribute + workflow ID `sr-{tenant_id}-{request_id}` for new runs (keeping existing `sr-{request_id}` readable). |
| `document-service` (`document_db` + S3) | `documents`, `document_versions`, `upload_links`, `document_holds` | `document_types`, `allowed_file_formats` | S3 object prefix `{tenant_id}/{document_id}/v{version}/{filename}`. Optional per-tenant KMS key / bucket & max size / AV policy. Public upload tokens remain globally unguessable SHA-256 hashes bound immutably to one `tenant_id`. |
| `customer-service` (`customer_db`) | `customers`, `accounts`, `authorized_contacts`, `external_refs` (or shared golden master with tenant entitlement visibility flag) | Master-system connector definitions | Per-tenant crosswalk IDs (`UNIQUE (tenant_id, system_code, external_id)`). |
| `product-service` (`product_db`) | — | `asset_classes`, `products` | Supports global CIB taxonomy plus BU-specific products (`UNIQUE (tenant_id, code)`). |
| `notification-service` (`notification_db`) | `notifications` | Channel/template config | Redis SSE payload carries `tenantId`; BFF filters `/api/v1/stream` events strictly to the session's active `tenant_id`. |
| `audit-service` (`audit_db`) | `audit_events` | — | Hash chain partitioned by **`(tenant_id, month_bucket)`** so each business unit can verify and export its own tamper-evident chain independently. |

### 5. Per-Tenant Integrations
External integrations must be stored as tenant-scoped config records (never global env vars once >1 tenant uses them):
- **Identity:** Allowed corporate IdP issuer / group-to-tenant mapping (`tenants.idp_issuer`, `allowed_email_domains`).
- **Master data ACLs:** Per-tenant CRM / Client Master / OMS / ALERT / CCP endpoints & secret references.
- **Storage & AV:** Optional per-tenant S3 bucket/prefix, retention defaults, and ClamAV / scan profile policy.
- **Outbound delivery:** Per-tenant email/webhook/Teams/Slack targets for SLA warnings and client upload links.

### 6. Standalone Service vs. BFF Topology
- **Microservices (`services/*`)** remain standalone, reusable, tenant-aware domain APIs. Every service enforces auth, tenant scoping, authorization (PDP), validation, and domain events itself.
- **BFFs (`bff/*` & companion admin slices)** are scoped **per trust boundary / UI**, not blindly duplicated per endpoint:
  - `bff-web` serves the main SRT web app across business units (storing active `tenantId` in Redis session and forwarding `X-Tenant-Id`).
  - `bff-public-intake` isolates unauthenticated capability-token uploads on `public_intake_net`.
  - Standalone vertical-slice services (`org-entitlement-service`, `document-service`) bundle zero-dep companion admin BFFs (`bff-org-entitlement-admin`, `bff-document-admin`) and Shadow DOM Web Component UIs on dedicated admin networks.

## Phased Rollout Plan
1. **[x] Phase A — Contract & Seam (non-breaking):**
   - Added `token_use`, `client_id`, `srt_tenant_id`, and `srt_tenant_ids` in `identity-auth-service` (`DEFAULT_TENANT_ID`).
   - Added `tenant_id`, `allowed_tenant_ids`, `is_service_principal`, `client_id` to `srt_common.auth.AuthContext` with `X-Tenant-Id` validation and header forwarding in `pdp_client.py`.
   - Added `srttenantid` to `contracts/events/event-envelope.schema.json` and `srt_common.events.build_cloudevent()`.
   - Moved standalone `entitlement:org:manage` / `is_service_principal` / self-inspection guard into `org-entitlement-service` for `/v1/users/{id}/profile` and `/v1/authz/*`.
2. **[x] Phase B — Schema Migrations (Alembic):**
   - Rolled out Alembic across all 10 DB services (`0001_initial_schema` → `0002_add_multi_tenancy`).
   - Added `tenants` + `tenant_memberships` in `org-entitlement-service`, `tenant_id` columns (backfilled to `DEFAULT_TENANT_ID`) across all service DBs, and composite `UNIQUE (tenant_id, code)` on `org_units`, `teams`, `work_queues`, and `roles`.
   - Partitioned `audit_events` hash chains by `(tenant_id, partition_month, sequence_no)`.
3. **[x] Phase C — Enforcement, Composite Keys & Fail-Closed RLS:**
   - Added `0003_tenant_composite_keys.py` across 6 DBs (`catalog`, `document`, `request`, `product`, `customer`, `workflow`).
   - Enforced `tenant_id` scoping across all SQL queries, S2S `X-Tenant-Id` headers, and CloudEvent emitters across all 10 services, plus `tenant_memberships` enforcement in `org-entitlement-service`.
   - Prefixed Redis PDP cache keys (`srt:ent:{tenant_id}:u:{user_id}`), S3 object keys (`{tenant_id}/{document_id}/v{version}/{file_name}`), Temporal workflow IDs (`sr-{tenant_id}-{request_id}`) + auto-registered `TenantId` (`Keyword`) search attribute, and BFF SSE stream filtering.
   - Marked `"srttenantid"` required in `contracts/events/event-envelope.schema.json` and added it to `contracts/events/asyncapi.yaml`.
   - Enabled fail-closed **PostgreSQL RLS (`ENABLE` + `FORCE ROW LEVEL SECURITY`)** via `0004_enable_rls.py` and subsequent queue/signal migrations (now **58 tables in 9 tenant DBs**, including `outbox_events`, `inbox_processed_events`, `resource_scope_projections`, and `object_cleanup_queue`), wired via `srt_common.rls.tenant_session()` (`after_begin` transaction-local `app.current_tenant_id` across commits) with narrow read-only `FOR SELECT` lookup policies on `client_upload_links` (`app.upload_token_hash`) and `workflow_instances` (`app.lookup_request_id`).
   - Verified via `tests/integration/verify_rls_live.py` (10/10 DBs, 58 RLS tables, 0 drift) and `tests/integration/test_multitenancy_isolation.py`.
4. **[ ] Phase D — Tenant Admin, Integrations & Strict Prod Flip (Deferred):**
   - Tenant switcher in `bff-web` + SPA header for multi-tenant users.
   - Tenant onboarding API/UI in `org-entitlement-service` (default role provisioning, `GLOBAL_TEMPLATE_TENANT_ID` inheritance/override UX, and per-tenant integration configs).
   - Separate `*_migrator` / `*_relay` / `*_app` non-owner DB roles, `REQUIRE_TENANT_HEADER=true` strict mode flip, and infra-level S3 IAM prefix / Redis ACL isolation.

## Consequences
- **Positive:** Every service can be deployed and consumed independently across business units; clean blast-radius isolation for configs, data, caches, S3 objects, and compliance audit chains; zero rework needed on BFF topology when adding new portals.
- **Negative / Mitigations:** Composite unique keys and `tenant_id` predicates add minor boilerplate across queries and tests; mitigated by implementing Phase B alongside **Alembic migrations** and a shared cross-tenant isolation test suite that attempts cross-tenant reads/writes on every service.
- **Non-Goal (Deferred):** Physical DB-per-tenant or cluster-per-tenant deployments. Logical `tenant_id` + RLS isolation covers most business units; regulated jurisdictions requiring physical separation can deploy a dedicated instance of the same stateless service containers using separate DB/S3/RMQ credentials.
