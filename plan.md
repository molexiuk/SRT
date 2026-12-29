# SRT (Service Request Tool) — Handoff & Execution Plan

> **Workspace Root:** `c:\Gemini\SRT` *(renamed from `c:\Gemini\Service Request Tool`)*  
> **Last Updated:** 2026-12-29  
> **Goal:** Containerized, swappable microservices platform with a Backend-for-Frontend (BFF) and dynamic metadata-driven UI for Corporate & Investment Banking (CIB) and Capital Markets middle/back office operations (~5,000–6,000 users).

---

## 1. Confirmed Architecture Decisions (Do Not Re-Ask)

| Area | Decision |
| --- | --- |
| **Stack** | React + TypeScript + Vite SPA (`frontend/web`) → TypeScript/Node.js Fastify BFF (`bff/web`) → 10 Python/FastAPI microservices (`services/*`) |
| **Auth / SSO** | Lightweight built-in OIDC/JWT issuer (`identity-auth-service`, RS256 JWKS) with 8 pre-seeded CIB/MO/BO personas; swappable for Entra ID / Okta / PingFederate / Keycloak via env vars |
| **Persistence & Messaging** | PostgreSQL 16 (isolated DB & role per service) + RabbitMQ 3.13 (CloudEvents v1.0, transactional outbox + idempotent inbox) + Redis 7 + S3-compatible object store |
| **Workflow Engine** | **Temporal** from day one behind `workflow-task-service` (durable signals, rework loops, timers) + PostgreSQL `workflow_db` relational projection & Maker-Checker DB `CHECK` constraints |
| **Information Barriers / MNPI** | **Phased:** Deferred in Phase 1 (`ENABLE_INFORMATION_BARRIERS=false`). Org/team/queue/legal-entity scoping, `PII_SENSITIVE` masking, and Maker-Checker SoD are active now; `barrier_tags[]` seams remain in schema & PDP for Phase 2 |
| **Client Document Intake** | **Secure one-time capability upload links** (`/upload/<token>`, SHA-256 hashed, single-use/short TTL, quarantine-first AV scan) + authenticated **MO/BO manual upload**. Email-to-case (`EMAIL_INTAKE`) is out of scope for now (reserved `source_channel` slot only) |
| **First Vertical Slice** | `CM.SSI_UPDATE` (dynamic form + one-time client link + MO upload + verification + four-eyes approval) and `CM.SETTLEMENT_FAIL` (cross-team reassignment + `ACCEPT_REQUIRED` handoff + `ping_pong_alert`). `CM.CLEARING_BREAK` schema/template is also seeded |

---

## 2. Current State (Already Built)

### Blueprint & Contracts
- **Docs (`docs/architecture/`):** `01` through `10` covering system overview, service boundaries, security/entitlements, org/routing, dynamic forms & workflows, data architecture, RabbitMQ/outbox, BFF/frontend, container ops/sizing, and Capital Markets domain catalog.
- **ADRs (`docs/adr/`):** `0001`–`0009` (polyglot stack, DB-per-service, RabbitMQ outbox, centralized PDP, versioned metadata, phased barriers, Temporal, one-time upload links, multi-tenancy / business units).
- **OpenAPI 3.1 (`contracts/openapi/`):** 11 specs (`bff-web-api.yaml` + 10 microservice specs including `customer-service.yaml` and `product-service.yaml`).
- **Events & Schemas:** `contracts/events/asyncapi.yaml`, `contracts/events/event-envelope.schema.json`, `contracts/schemas/dynamic-form-schema.json`, `contracts/schemas/workflow-template.schema.json`, plus 3 examples (`ssi-update-form-v1.json`, `trade-settlement-break-v1.json`, `clearing-issue-v1.json`).
- **Database DDL Reference:** `contracts/db/schema-overview.sql` (8 service DBs, 32 tables).

### Implemented Phase 1 Code
- **Infrastructure (`infra/`):** `docker-compose.yml`, `postgres/init/01-init-dbs.sql` (8 service DBs + `temporal` + `temporal_visibility`), `nginx/nginx.conf`, `.env.example`.
- **Shared Cross-Cutting Helpers (`services/_common/srt_common/`):** `ast_eval.py`, `auth.py`, `pdp_client.py`, `events.py` (includes `exec_ddl()` for multi-statement `asyncpg` DDL), `errors.py`. No domain ORM models shared.
- **Microservices (`services/`):**
  - `identity-auth-service` (`:8101`) — OIDC discovery, RS256 JWKS, PKCE, refresh, RFC 8693 token exchange, `client_credentials` internal JWT, 8 dev personas.
  - `org-entitlement-service` (`:8102`) — org closure table, teams, queues, roles, PDP (`/v1/authz/*`), SoD, PII masking.
  - `catalog-config-service` (`:8103`) — seeded `CM.SSI_UPDATE`, `CM.SETTLEMENT_FAIL`, `CM.CLEARING_BREAK`, routing rules, SLA targets, lookups.
  - `request-service` (`:8104`) — SQL-scoped queries, hybrid promoted columns + `payload_jsonb`, `If-Match`, `Idempotency-Key`, claim, cross-team reassign, `ACCEPT_REQUIRED`, `ping_pong_alert`, comments (`PUBLIC` / `INTERNAL_OPS`), links, outbox.
  - `workflow-task-service` (`:8105`) — Temporal Python SDK `ServiceRequestWorkflow` + worker + activities + RMQ event bridge + `task_approvals` DB SoD constraint.
  - `document-service` (`:8106`) — pre-signed S3/MinIO URLs, one-time client upload links (`/v1/public-upload/{token}`), async AV scan (EICAR detection), checklist verification, PDP checks.
  - `notification-service` (`:8107`) — RMQ fan-out, inbox API, Redis pub/sub SSE bridge.
  - `audit-service` (`:8108`) — append-only SHA-256 hash-chained log + `/v1/audit/integrity/verify`.
  - `customer-service` (`:8109`) — customer index (`customer_db`) for institutions/clients, individuals, accounts, authorized contacts, and master-system crosswalk lookups (`/v1/customers/lookup`, `/v1/customers/resolve`, `/v1/accounts/lookup`, `/hydrate`).
  - `product-service` (`:8110`) — asset classes & CIB/Capital Markets products (`product_db`), settlement/CCP defaults, `/v1/products/lookup`.
- **BFF & SPA:**
  - `bff/web/` (`:8080`, Fastify/TS) — modularized composition root (`config.ts`, `lib/{redis,http,session}.ts`, 11 domain route plugins under `src/routes/`) with HttpOnly Redis session cookies, CSRF validation, JWT refresh, `X-Tenant-Id` forwarding, tenant-filtered `/api/v1/stream` SSE, composed `/workspace` & `/intake-bundle`, and rate-limited public capability-token proxy.
  - `frontend/web/` (`:8081`, React/Vite/TS) — `DynamicFormRenderer.tsx`, `astEval.ts`, `ClientUploadPage.tsx` (`/upload/:token`), queue workbench, tasks/four-eyes queue, reassign modal, audit view.
- **Unit Tests:** `tests/test_core_logic.py` (7/7 passed prior to folder rename).

### Local Docker Adjustments Already Applied in `c:\Gemini\SRT`
- `infra/docker-compose.yml` uses `pgsty/silo:latest` and `pgsty/mc:latest` (drop-in replacements for removed Docker Hub MinIO images).
- `temporal` (`temporalio/auto-setup:1.26.2`) sets `SKIP_DB_CREATE: "true"` and uses a dynamic container-IP healthcheck.
- Services carry `srt-platform-*:latest` image tags and run under Compose project `name: srt-platform`.
- `rabbitmq` is attached to both `internal_net` and `edge_net`.
- `exec_ddl()` helper exists in `services/_common/srt_common/events.py` and is wired into all DB-backed services (`org-entitlement-service`, `catalog-config-service`, `request-service`, `workflow-task-service`, `document-service`, `notification-service`, `audit-service`).
- **Many Docker images and containers have already been created** — inspect them first before rebuilding.

### Local Endpoints
| UI / Endpoint | URL | Credentials (Dev Only) |
| --- | --- | --- |
| SRT Web App (NGINX → SPA + BFF) | http://localhost:8088 | Select seeded persona on login |
| One-Time Client Upload Link | `http://localhost:8088/upload/<token>` | Generated from inside a case |
| Temporal Web UI | http://localhost:8233 | None |
| RabbitMQ Management | http://localhost:15672 | `srt` / `dev_rmq_password` |
| MinIO / Silo Console | http://localhost:9001 | `minioadmin` / `minioadmin_dev_secret` |

---

## 3. Immediate Next Steps (Start Here)

### Step 1 — Inspect Existing Docker State (Before Building Anything)
```powershell
docker ps -a --format "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"
docker images "srt-platform-*"
docker compose -f infra/docker-compose.yml ps
```
- Start/reconcile without unnecessary rebuilds:
  ```powershell
  docker compose -f infra/docker-compose.yml up -d --no-build
  ```
- Inspect logs for any unhealthy/exited container:
  ```powershell
  docker compose -f infra/docker-compose.yml logs --tail=100 <service-name>
  ```
- Only rebuild specific services whose code changes (`docker compose -f infra/docker-compose.yml up -d --build <service>`).

### Step 2 — Known Code Issues to Fix During Live Bring-Up *(Done)*
1. **[x] Fail-open AV scan (`services/document-service/app/main.py`):** Changed `except Exception:` to log and mark `"SCAN_FAILED"`.
2. **[x] `requester_org_id` accuracy (`services/request-service/app/main.py` & `services/org-entitlement-service/app/main.py`):** PDP returns `actorOrgUnitId` and `request-service` persists it into `requester_org_id`.
3. **[x] Verify `exec_ddl()` on `notification-service` and `audit-service`:** Confirmed clean startup DDL across all DB-backed services.
4. **[x] Browser → Silo CORS (`http://localhost:8088` → `http://localhost:9000`):** Verified `OPTIONS` preflight and pre-signed `PUT` CORS headers live.
5. **[x] Verify `asyncpg` array casts under live load:** Verified live; also fixed `AmbiguousParameterError` in `org-entitlement-service` (`GET /v1/queues`), `catalog-config-service` (`GET /v1/request-types`), and `workflow-task-service` (`update_task_status_activity`), plus RabbitMQ wildcard binding `workflow.task.#` / `workflow.instance.#` in `request-service`.

### Step 3 — Live End-to-End Smoke Tests *(Done)*
- [x] **Health:** All 18 containers running/healthy (`minio-init` exited `0`); `/health/ready` and external endpoints verified.
- [x] **`CM.SSI_UPDATE` Happy Path + SoD + One-Time Link:** Verified DTCC routing (`BO_SSI_AMER_EQ`, `ACCEPT_REQUIRED`), Temporal 7-task DAG completion, one-time link upload + `410 Gone` reuse, EICAR `QUARANTINED` + `423`, `SCAN_FAILED` + `423`, Maker `403 ERR_SOD_VIOLATION`, Checker unmasked IBAN, and rollup to `RESOLVED`.
- [x] **`CM.SETTLEMENT_FAIL` Cross-Team Reassignment + Ping-Pong:** Verified 3× cross-team bounce (`ACCEPT_REQUIRED`, `pingPongAlert`, `escalated`, history, and notification).
- [x] **Compliance Audit Chain:** Verified multi-service events and `POST /api/v1/audit/integrity/verify` (`valid: true`).
- [x] **Static Checks / Unit Tests:** `compileall`, Python `unittest`, `bff/web` build, and `frontend/web` build all green.

---

## 4. Phase 1 Hardening Backlog (After Smoke Tests Pass)

- **Database & Security:**
  - [x] Replace startup `CREATE TABLE IF NOT EXISTS` with **Alembic migrations** per service (`alembic==1.14.1`, shared async runner `srt_common/migrations.py`, standalone `alembic.ini` + `migrations/versions/0001_initial_schema.py` across all 10 DB services, `AUTO_RUN_MIGRATIONS` toggle for initContainer/Job deploys).
  - [x] Append-only DB protection on `audit_db` (`REVOKE UPDATE, DELETE, TRUNCATE FROM PUBLIC` + `prevent_audit_mutation()` trigger blocking `UPDATE`/`DELETE`/`TRUNCATE` even by `svc_audit`).
  - [x] **Redis L2 PDP caching** (`srt:ent:u:{user_id}`, TTL `300s`) + RabbitMQ invalidation consumer (`q.entitlement.invalidation.v1` on `entitlement.{policy,membership,barrier}.#`).
  - [x] **Rate limiting** on `/api/v1/public-upload/*` (Redis fixed window in `bff-web`, `429` + `Retry-After`) and **magic-byte MIME validation** in `document-service`.
  - [x] **Multi-tenancy Phases A–C + Fail-Closed PostgreSQL RLS (ADR 0009):** JWT `srt_tenant_id`/`token_use`/`client_id`, `tenants` + `tenant_memberships`, composite tenant PKs/unique keys/FKs (`0003_tenant_composite_keys`), full SQL/event/header scoping across all 10 services, `srt:ent:{tenant_id}:u:{user_id}` Redis keys, `{tenant_id}/{document_id}/v{version}/{file_name}` S3 keys, Temporal `TenantId` search attribute + `sr-{tenant_id}-{request_id}` IDs, BFF SSE tenant filtering, required `srttenantid` in CloudEvents schema, and `ENABLE` + `FORCE ROW LEVEL SECURITY` (`0004_enable_rls`) across 41 tables in 9 tenant DBs via `srt_common.rls.tenant_session()`.
  - [ ] Optional **ClamAV** Compose profile.
- **Product & Ops UX:**
  - [x] Self-service **Catalog / Form / Workflow / Routing Admin UI** (Request Types bootstrap, versioned Form Builder with live preview & immutability, Workflow DAG builder with cycle detection & SoD checks, ordered Routing Rules + Dry-Run Simulator, SLA Policies, RBAC & audit events).
  - [x] **Org / Team / Queue / Role / Delegation Admin UI** (`org-entitlement-service` CRUD + closure rebuild + PDP cache invalidation + `entitlement:org:manage` RBAC + `delegations` table, BFF `/api/v1/admin/org/*`, `OrgAdminPage.tsx` at `/admin/org?tab=hierarchy|teams|queues|roles|delegations`).
  - [x] Request editing (`PATCH` + `If-Match` 412 diff modal), document **download**, **legal hold**, & upload-link **revoke**, **ad-hoc task injection**, Queue search/`Account` column + **bulk claim/reassign**, **Notifications** modal (+ Mark All Read), and **Audit Integrity Verify** UI (`POST /api/v1/audit/integrity/verify`).
  - [x] Business-day holiday calendars (`TARGET2`, `US_SIFMA`, `GLOBAL` with DST-aware `tzdata` calculation & `/v1/business-calendars/{code}/add-hours`) + **Temporal durable SLA warning timers** (`75%` / `90%` / `100%` via `workflow.patched("sla-warning-timers-v1")`, emitting `workflow.sla.warning.v1` / `workflow.sla.breached.v1` into `request-service`, `notification-service`, and `audit-service`).
  - [x] Live walkthrough of `CM.CLEARING_BREAK`.
- **Testing, CI & Observability:**
  - [x] Shared golden JSON AST test vectors (`tests/golden/ast-vectors.json`) executed by **both** Python (`ast_eval.py`) and TypeScript (`astEval.ts`).
  - [x] OpenAPI 3.1 / AsyncAPI 3.0 / Draft 2020-12 contract checks & CI workflow (`tests/test_contracts.py`, `.spectral.yaml`, `.github/workflows/ci.yml`, `tests/run_ci_local.ps1`); fixed drift in `dynamic-form-schema.json` (`account_lookup`, `account_code`, `autoFill`) and `asyncapi.yaml` (`srttenantid`, `srtorgid`, `datacontenttype`, `workflow.sla.*`).
  - [x] Promoted live RLS & cross-tenant isolation suites into `tests/integration/verify_rls_live.py` and `tests/integration/test_multitenancy_isolation.py`.
  - [x] **Testcontainers integration suite** (`tests/testcontainers/`, ephemeral `postgres:16-alpine` + `redis:7-alpine` + `rabbitmq:3.13-management-alpine` — reversible Alembic `head -> 0001 -> head` across all 10 DBs, cross-DB privilege revocation, schema drift + fail-closed RLS, composite keys/FKs, per-tenant append-only `audit_events`, Redis tenant prefixing, CloudEvents schema + RabbitMQ outbox/inbox) wired into `.github/workflows/ci.yml` and `tests/run_ci_local.ps1 -WithTestcontainers`.
  - [x] **OpenTelemetry traces/metrics (W3C `traceparent`, opt-in OTLP/HTTP JSON, Prometheus `/metrics`):** Zero-dep [telemetry.py](services/_common/srt_common/telemetry.py) wired into all 10 Python services (`errors.py`, `auth.py`, `events.py`, `pdp_client.py`, `clients.py`, `event_bridge.py`) and [telemetry.ts](bff/web/src/lib/telemetry.ts) in `bff-web`, plus opt-in `jaegertracing/all-in-one:1.62.0` under `--profile observability` in `infra/docker-compose.yml` (`OTEL_EXPORTER_OTLP_ENDPOINT` disabled by default).
  - [x] **`oasdiff` breaking-change gate:** Added `oasdiff-breaking` job to `.github/workflows/ci.yml` (diffs all changed `contracts/openapi/*.yaml` specs against `origin/<base_ref>` on PRs or `event.before` on pushes via `tufin/oasdiff breaking --fail-on ERR`, skipping initial pushes and newly added specs) and `-WithOasdiff [-BaseRef origin/main]` option to `tests/run_ci_local.ps1`.
- **Naming Cleanup (Done):** All `SRM` / `srm-platform` identifiers (Compose `name:`, `srt_common`, CloudEvents envelope, RabbitMQ exchange/DLQ/user, MinIO bucket, Temporal task queue, BFF cookie/Redis keys, doc titles, UI labels) aligned to `SRT` / `srt-platform` (Service Request Tool).

---

## 5. Phase 2+ Roadmap (Enterprise Scale-Out)

- Complete ADR 0009 Phase D when >1 business unit onboards: Tenant onboarding API/UI & SPA switcher, per-tenant external integration configs, `GLOBAL_TEMPLATE_TENANT_ID` inheritance UX, separate `*_migrator`/`*_relay`/`*_app` DB roles, and `REQUIRE_TENANT_HEADER=true` flip.
- Swap `identity-auth-service` for corporate SSO (Entra ID / Okta / PingFederate) + HR/SCIM org directory sync.
- Enable `ENABLE_INFORMATION_BARRIERS=true` for full MNPI / Chinese Wall clearances & dual-approved break-glass access.
- Implement `refdata-integration-service` ACL (OMS/TMS, Client Master, ALERT/SSI golden source, DTCC/Euroclear, CCPs) and optional `email-intake-adapter` (email-to-case).
- Add more CIB & Capital Markets request types via metadata config (Confirmations, Collateral/Margin Disputes, Corporate Actions, KYC Doc Refresh, Loan Amendments).
- Add Kubernetes/Helm deployment manifests, HA Postgres/RabbitMQ/Temporal topology, and OpenSearch read-model projection for global analytics.
