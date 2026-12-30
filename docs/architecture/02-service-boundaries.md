# 02 — Microservice Boundaries & Swap-Out Contracts

## 1. Boundary Design Rules

Every service boundary follows four strict criteria:
1. **Single Domain Ownership (DDD Bounded Context):** Exactly one service is the system of record for each business entity and its invariants.
2. **Independent Deployability & Data Isolation:** Owns its own PostgreSQL logical database, migrations, and DB credentials. No other service reads or writes its tables directly.
3. **Contract-First Integration:** Exposed via versioned OpenAPI 3.1 (sync) and AsyncAPI 3.0 / CloudEvents (async). Breaking changes require a new major path/event version (`/v2`, `.v2`) with overlap deprecation.
4. **Replaceability Test:** Any service can be replaced with a different implementation, language, or vendor product in isolation by fulfilling its published contracts and event semantics.

---

## 2. Service Catalog

| # | Service | Runtime | Port | Database | Core Responsibility | Explicit Non-Responsibilities | Primary Swap-Out Path |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | `bff-web` | TypeScript / Node.js (Fastify) | `8080` | None (Redis sessions) | OIDC login/session, CSRF, UI aggregation, form+data bundling, ETag header forwarding, tenant/user SSE channel routing | Domain rules, DB queries, workflow orchestration, public unauthenticated uploads, blob streaming | Add sibling BFFs (`bff-mobile`, partner portals) without changing core services |
| 0b | `bff-public-intake` | TypeScript / Node.js (`node:http`, 0 runtime deps) | `8090` | None | Unauthenticated capability-token external client upload proxy (`/api/v1/public-upload*`) on isolated `public_intake_net` (`DOCUMENT_URL` only) | Session cookies, Redis access, employee service URLs, domain policy | Swap or front with WAF/CDN/API Gateway without touching `bff-web` |
| 0c | `bff-org-entitlement-admin` | TypeScript / Node.js (`node:http`, 0 runtime deps) | `8092` | None (bounded in-memory sessions; swap to Redis for HA) | Standalone admin companion BFF (`services/org-entitlement-service/bff`, `/entitlement-admin/api/v1/*`) on isolated `entitlement_admin_net` (`IDENTITY_URL` + `ENTITLEMENT_URL` only); cookie session + CSRF + confidential client refresh/revoke | Case/catalog/document/DB/RMQ access, domain rules, static file serving | Swap session store to Redis or replace with enterprise IAM portal |
| 0d | `org-entitlement-admin-ui` | React 18 / TypeScript / Vite + Shadow DOM Web Component (`<srt-org-entitlement-admin>`) | `8082` (`127.0.0.1:8092` host) | None | Standalone admin SPA (`services/org-entitlement-service/frontend`, `/entitlement-admin/`) and embeddable `/entitlement-admin/wc.js` custom element (8 modular tabs, decoupled from `bff-web` and `catalog-config-service`) | Direct calls to `org-entitlement-service`, owning host app navigation or calendar lookups | Embed in any web framework via `<srt-org-entitlement-admin>` or deploy independently |
| 0e | `bff-document-admin` | TypeScript / Node.js (`node:http`, 0 runtime deps) | `8094` | None (bounded in-memory sessions; swap to Redis for HA) | Standalone admin companion BFF (`services/document-service/bff`, `/document-admin/api/v1/*`) on isolated `document_admin_net` (`IDENTITY_URL` + `DOCUMENT_URL` only); cookie session + CSRF + confidential client refresh/revoke | Case/catalog/workflow/entitlement/DB/RMQ access, public unauthenticated uploads (`bff-public-intake`), blob streaming | Swap session store to Redis or front with enterprise IAM portal |
| 0f | `document-admin-ui` | React 18 / TypeScript / Vite + Shadow DOM Web Component (`<srt-document-admin>`) | `8084` (`127.0.0.1:8094` host) | None | Standalone governance SPA (`services/document-service/frontend`, `/document-admin/`) and embeddable `/document-admin/wc.js` custom element (Documents governance, Document Types registry, File Formats policy, Upload Links inspector) | Direct calls to `document-service`, owning host app navigation or `sensitivity_tiers` lookup tables | Embed in any web framework via `<srt-document-admin>` or deploy independently |
| 1 | `identity-auth-service` | Python / FastAPI | `8101` | `identity_db` | Lightweight OIDC/OAuth2 issuer (`RS256` JWT, JWKS, discovery, dev persona switcher) | Org hierarchy, business roles, request entitlements | Replace with Entra ID / Okta / PingFederate / Keycloak via env vars |
| 2 | `org-entitlement-service` | Python / FastAPI | `8102` | `entitlement_db` (+ Redis cache) | Org tree, teams/queues, memberships, roles/permissions, ABAC/ReBAC PDP, query-scope predicates, Information Barriers, delegation | Authentication/passwords, HR mastering, case lifecycle | Swap policy engine internals to OPA/Rego or enterprise IAM PDP behind `/v1/authz/*` |
| 3 | `catalog-config-service` | Python / FastAPI | `8103` | `catalog_db` | Product taxonomy, request types, immutable versioned dynamic form schemas, workflow templates, routing rules, SLA calendars, lookups | Executing workflows, storing request instances, user auth | Replace with headless CMS / enterprise rules engine (Drools/DMN) behind OpenAPI |
| 4 | `request-service` | Python / FastAPI | `8104` | `request_db` | Service request aggregate, status state machine, validated dynamic JSONB + promoted trade columns, queue/team assignment, reassignment history, SLA clock tracking, comments, links | Multi-task DAG execution, binary files, policy definitions, email delivery | Scale independently with read replicas; swap storage/search index (OpenSearch) later |
| 5 | `workflow-task-service` | Python / FastAPI + Temporal SDK | `8105` | `workflow_db` (+ Temporal DBs) | Temporal workflow client & worker, task DAG execution, signals, SLA timers, four-eyes gates, doc-verification gates, relational task projection | Owning parent request metadata, storing files, defining templates | Temporal Server (`temporalio/auto-setup` → Temporal Cloud / HA cluster) |
| 6 | `document-service` | Python / FastAPI | `8106` | `document_db` (+ S3/MinIO) | Pre-signed upload/download URLs, **one-time client upload links**, local `resource_scope_projections` (async synced via RMQ), metadata, checksums, AV scan lifecycle, verification state, retention/legal holds | Synchronous HTTP calls to `request-service`, parsing business meaning of request payloads, inline byte proxying, email-to-case parsing (future slot) | Swap MinIO ↔ AWS S3 / Azure Blob / GCS; swap ClamAV ↔ enterprise DLP/AV API |
| 7 | `notification-service` | Python / FastAPI | `8107` | `notification_db` | In-app notification inbox, templates, user/team prefs, batch digests, channel dispatch & retry tracking | Blocking request mutations, being the source of truth for case status | Swap SMTP/SES, MS Teams, Slack, ServiceNow via notification channel adapters |
| 8 | `audit-service` | Python / FastAPI | `8108` | `audit_db` (append-only) | Immutable hash-chained compliance log, security denial audit, compliance search & regulatory export, WORM archival | Operational dashboards, mutable annotations, workflow control | Mirror/stream sink to enterprise SIEM (Splunk/Sentinel) or immutable ledger DB |
| 9 | `customer-service` | Python / FastAPI | `8109` | `customer_db` | Customer index for Clients/Institutions, Individuals, Accounts, authorized contacts, and master-system crosswalk lookups/hydration port | Case workflow, document storage, authentication | Pull live records from MDM / KYC / CRM / Custody via `refdata-integration-service` |
| 10 | `product-service` | Python / FastAPI | `8110` | `product_db` | Asset classes, CIB/Capital Markets products, settlement/CCP defaults, supported request types, lookup feed | Form schemas, workflow templates, trade booking | Sync from product master / reference data hub via `refdata-integration-service` |
| 11 | `rules-engine-service` | Python / FastAPI | `8112` | None (stateless) | Bounded declarative JSON AST predicate evaluation, form-rule validation, RE2-safe regex checks (`/v1/rules/*`) | DB persistence, workflow orchestration, authz policy decisions | Swap internally for OPA/DMN/CEL engine behind `/v1/rules/*` |
| 12 | `outbox-relay` | Python / Worker (1 generic image, per-service instances) | — | Owning service's DB only | Polls UUID-only `outbox_tenant_signals`, opens `tenant_session` under `FORCE RLS` on `outbox_events`, asserts `row.tenant_id == envelope.srttenantid`, publishes with confirms | Cross-tenant payload reads, HTTP APIs, holding multi-DB credentials | Replace with Debezium CDC / Kafka Connect reading outbox tables |
| 13 | `otel-collector` *(Observability profile)* | OpenTelemetry Collector Contrib | `4317/4318/8889` | None | Centralized trace/metric ingestion, path/header redaction (`transform/redact`), batching, Prometheus & Jaeger export | Application logging policy, domain metrics | Swap backend exporters (Jaeger → Tempo / Datadog / Dynatrace) in YAML |
| 14 | `refdata-integration-service` *(Phase 2/3)* | Python / FastAPI | `8111` | `refdata_db` | Anti-Corruption Layer for OMS/TMS, Client Master/KYC, SSI Golden Source, DTCC/Euroclear, CCPs, HR/AD SCIM sync | Core request/task orchestration | Add/swap per-venue adapters (FIX, ISO 20022, SWIFT MX/MT, REST, Kafka) |
| 15 | `email-intake-adapter` *(Future / Out of Scope)* | Python / Worker | — | — | Future email-to-case & email attachment ingestion feeding `request-service` and `document-service` | Verification / workflow decisions | Pluggable IMAP/Graph API/SES parser |

---

## 3. Sync vs. Async Interaction Matrix

> **Rule of Thumb:** Use **synchronous HTTP** only when the caller cannot safely commit its response without an immediate answer (authz checks, schema validation, immediate UI read composition). Use **asynchronous RabbitMQ events** for every cross-service side effect (creating workflow tasks, notifications, audit entries, projections, downstream updates).

| Caller → Target | Sync HTTP | Async Event | Reason |
| --- | --- | --- | --- |
| `bff-web` → Any domain service | Yes | — | Screen composition & employee commands |
| `bff-public-intake` → `document-service` | Yes (`public_intake_net`) | — | Unauthenticated capability-token uploads only (zero access to other services) |
| `bff-org-entitlement-admin` → `org-entitlement-service`, `identity-auth-service` | Yes (`entitlement_admin_net`) | — | Standalone Org/Entitlement admin console only |
| `bff-document-admin` → `document-service`, `identity-auth-service` | Yes (`document_admin_net`) | — | Standalone Document governance & policy admin console only |
| `request-service` → `customer-service` | Yes | — | Account validation & counterparty hydration on trading requests |
| `catalog-config-service` → `rules-engine-service` | Yes | — | Stateless RE2-bounded AST validation & routing/form evaluation |
| `workflow-task-service` → `rules-engine-service` | Yes (via Temporal activity) | — | Conditional task activation behind `workflow.patched("rules-engine-activity-v1")` |
| `request-service` → `document-service` | **No** | `request.case.{created,updated,reassigned,status_changed}.v1` | Populates `document_db.resource_scope_projections` for local PDP scoping |
| `outbox-relay-<svc>` → RabbitMQ | — | Publishes `srt.events.v1` | Single-DB credential, strict `FORCE RLS` + tenant-envelope assertion |
| `notification-service` → `bff-web` | — | Yes (via RMQ/Redis pub-sub) | Real-time SSE push without coupling |
| Any domain service → `org-entitlement-service` | Yes (cached) | Invalidated via `entitlement.*` | Fail-closed security check on every API call |
| `request-service` → `catalog-config-service` | Yes (cached by version ID) | `catalog.*.published.v1` warms/invalidates | Strict schema validation & routing at submit |
| `request-service` → `workflow-task-service` | **No** (for creation) | `request.case.created.v1` | Decouples submission latency & enables saga/swap |
| `workflow-task-service` → `request-service` | **No** (status rollup) | `workflow.instance.*`, `workflow.task.*` | Request updates derived status & SLA counters idempotently |
| `workflow-task-service` → `document-service` | Read verify state if needed | `document.file.verified.v1` / `rejected.v1` | Event advances `DOC_VERIFICATION` gate |
| `document-service` → `request-service` / `workflow-task-service` | **No** | `document.file.*` | Avoids circular sync dependencies |
| All services → `audit-service` | Fallback only for hard security denials | `*.v1` topic binding (`audit.#`) | Zero impact on hot-path latency; guaranteed via outbox |
| All services → `notification-service` | **No** | `request.*`, `workflow.*`, `document.*` | Fire-and-forget notification fan-out |
| `refdata-integration-service` (Phase 2) → Core | Read lookups (cached) | `integration.*` / command queues | Isolates flaky/legacy bank systems behind ACL + circuit breaker |

> **Acyclic Sync Dependency Graph:** No circular synchronous HTTP calls are permitted.
> `bff-web` → `{request, workflow, document, catalog, notification, audit}` → `org-entitlement-service` (and `request` → `catalog` read-only by immutable version ID).

---

## 4. Ports & Adapters (Hexagonal Structure Inside Each Python Service)

Every service follows the same vertical-slice layout (exemplified by `org-entitlement-service` and `document-service`):

```text
services/<service-name>/
├── service/            # FastAPI/worker runtime (app/, requirements.txt, Dockerfile)
├── db/                 # Dedicated database ownership (alembic.ini, migrations/, init/01-init-db.sql)
├── bff/                # Optional companion BFF (zero-runtime-dep node:http, e.g. org-entitlement-service)
├── frontend/           # Optional standalone SPA + Shadow DOM Web Component (wc.js)
└── docker-compose.yml  # Optional standalone deployment stack
```

Inside `service/app/`, each Python service keeps clear hexagonal boundaries:

```text
services/<service-name>/service/
├── app/
│   ├── api/            # FastAPI routers, DTOs generated/checked against OpenAPI, Problem+JSON handler
│   ├── middleware/     # JWT verification, correlation/trace IDs, entitlement guard, idempotency
│   ├── domain/         # Pure business entities, state machines, invariants (zero framework imports)
│   ├── application/    # Use cases / command & query handlers (orchestrates ports inside tx)
│   ├── ports/          # Abstract Python Protocols (AuthzClient, EventPublisher, BlobStore, AvScanner)
│   └── adapters/       # Concrete implementations (PostgresRepo, RabbitMQOutbox, HttpEntClient, MinioStore)
├── tests/
│   ├── unit/           # Domain & state machine tests (no containers)
│   ├── contract/       # Schemathesis / OpenAPI & AsyncAPI schema validation
│   └── integration/    # Testcontainers Postgres + RabbitMQ + Redis
└── Dockerfile          # Multi-stage non-root distroless/slim Python 3.12 image
```

### Swap-Out Examples
- **Dev OIDC → Microsoft Entra ID:** Change `OIDC_ISSUER`, `OIDC_JWKS_URL`, `OIDC_AUDIENCE`, and `OIDC_CLAIM_MAP` in environment config. Zero code changes.
- **RabbitMQ → Kafka / Redpanda:** Replace `adapters/messaging/rabbitmq_relay.py` and consumer adapter while keeping `EventPublisher` port, `outbox_events` table schema, and CloudEvents JSON payloads unchanged.
- **Internal DAG Engine → Temporal:** Keep `workflow-task-service` OpenAPI contract and `workflow.*` events; swap internal `application/dag_runner.py` with a Temporal worker client.
- **MinIO → AWS S3 / Azure Blob:** Swap `adapters/storage/s3_store.py` (uses S3 API already for MinIO/AWS) or add Azure Blob adapter behind `BlobStoragePort`.
- **ClamAV → Enterprise AV/DLP API:** Swap `adapters/scanner/` adapter behind `MalwareScannerPort`.
- **Custom PDP → OPA (Open Policy Agent):** Implement `PolicyEvaluatorPort` in `org-entitlement-service` calling an OPA sidecar with compiled Rego bundles.

---

## 5. Shared vs. Strictly Non-Shared Code Policy

To prevent a "distributed monolith," sharing across microservices is tightly controlled:

| Allowed to Share (Versioned Packages) | **Forbidden** to Share |
| --- | --- |
| Thin cross-cutting runtime (`services/_common/srt_common/`: JWT auth, PDP client, CloudEvents/HMAC, `tenant_session`, telemetry, RFC 9457 errors, Alembic migration runner) | Domain ORM / SQLAlchemy table models |
| CloudEvents envelope schema & JSON validators | Database connection pools or migrations |
| Observability/logging/trace middleware | Business logic / state machines |
| JWT verification & RFC 9457 error utilities | Internal service utility mega-libraries with DB access |
| `Idempotency-Key` & header propagation helpers | Direct imports between `services/<a>` and `services/<b>` |

---

## 6. Anti-Corruption Layer for CIB & Capital Markets Legacy Systems

Financial institutions have dozens of authoritative systems (OMS like Charles River/Fidessa/Aladdin, TMS/risk like Murex/Calypso/Summit, SSI golden sources like ALERT/SSIs, CSDs like DTCC/Euroclear/Clearstream, CCPs like LCH/CME/ICE, CRM/Client Master). Core services **never** embed venue-specific field codes or protocols.

Phase 2+ introduces `refdata-integration-service` (and specialized connector pods as needed):
- Translates external identifiers (e.g., SWIFT BIC, DTC participant ID, FIX ExecID, ISO 20022 `EndToEndId`) into canonical SRT lookup records & external link references.
- Protects internal services with timeouts, circuit breakers, retry queues, and dead-letter review queues.
- Supports **read-through lookup APIs** (for dynamic dropdowns like Counterparty, Legal Entity, ISIN/CUSIP, Account, SSI Profile) and **command execution adapters** (e.g., triggering an automated SSI update or settlement repair once four-eyes verification finishes).
