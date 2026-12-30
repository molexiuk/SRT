# Enterprise Service Request Tool (SRT) — Architecture Blueprint & Implementation Reference

> **Status:** Phase 1 Hardened & Live (Docker Compose) — Phase 2 Enterprise Scale-Out Next  
> **Domain:** Corporate & Investment Banking (CIB) & Capital Markets — Middle & Back Office Operations  
> **Scale Target:** 5,000–6,000 named users (~1,200–1,800 peak concurrent), multi-region, multi-entity, multi-tenant (`ADR-0009`)  
> **Stack:** React + TypeScript + Vite SPAs & Shadow DOM Web Components · Multi-BFF Tier (Fastify `bff-web` + zero-dep `node:http` `bff-public-intake`, `bff-org-entitlement-admin`, `bff-document-admin`) · 11 Python/FastAPI Microservices + `outbox-relay` Workers · 11 Dedicated PostgreSQL 16 Instances (Alembic + Fail-Closed `FORCE RLS`) · RabbitMQ 3.13 (HMAC-Signed CloudEvents + Outbox/Inbox) · Redis 7 · Temporal 1.26 · S3-Compatible Object Store (`pgsty/silo`) · Opt-in OpenTelemetry + Jaeger

---

## Quick Navigation

### Architecture Documents (`docs/architecture/`)
0. [00 — Visual Architecture Guide (High-Level & Detailed Diagrams)](docs/architecture/00-architecture-visuals.md)
1. [01 — System Overview & Architecture Principles](docs/architecture/01-system-overview.md)
2. [02 — Microservice Boundaries & Swap-Out Contracts](docs/architecture/02-service-boundaries.md)
3. [03 — Security, Identity, Entitlements & Information Barriers](docs/architecture/03-security-entitlements.md)
4. [04 — Org Hierarchy, Work Queues, Routing & Reassignment](docs/architecture/04-org-and-routing.md)
5. [05 — Dynamic Forms, Multi-Task Workflows & Document Verification](docs/architecture/05-dynamic-forms-and-workflows.md)
6. [06 — Data Architecture & Persistence Strategy](docs/architecture/06-data-architecture.md)
7. [07 — Event-Driven Messaging, RabbitMQ & Outbox Pattern](docs/architecture/07-event-driven-messaging.md)
8. [08 — BFF & React Frontend Architecture](docs/architecture/08-bff-and-frontend.md)
9. [09 — Container Topology, Deployment, Sizing & Operations](docs/architecture/09-deployment-and-operations.md)
10. [10 — CIB & Capital Markets Domain Catalog (Seed Scenarios)](docs/architecture/10-capital-markets-domain-catalog.md)

### Architecture Decision Records (`docs/adr/`)
- [ADR-0001: Polyglot Stack — Python (FastAPI) Domain Services + TypeScript BFF & React SPA](docs/adr/0001-polyglot-python-services-ts-bff.md)
- [ADR-0002: Database-per-Service Isolation on PostgreSQL](docs/adr/0002-db-per-service-postgres.md)
- [ADR-0003: RabbitMQ with Transactional Outbox and Idempotent Inbox](docs/adr/0003-rabbitmq-transactional-outbox.md)
- [ADR-0004: Centralized Entitlement PDP with Every-Hop Enforcement](docs/adr/0004-centralized-entitlement-pdp-with-every-hop-enforcement.md)
- [ADR-0005: Immutable Versioned Metadata for Dynamic Forms and Workflows](docs/adr/0005-versioned-metadata-driven-forms-and-workflows.md)
- [ADR-0006: Org-Scoped Visibility and Phased Information Barriers (Chinese Walls)](docs/adr/0006-information-barriers-and-org-scoped-visibility.md)
- [ADR-0007: Temporal as the Workflow Orchestration Engine](docs/adr/0007-temporal-workflow-engine.md)
- [ADR-0008: Secure One-Time Client Upload Links](docs/adr/0008-onetime-client-upload-links.md)
- [ADR-0009: Multi-Tenancy (Business Units) and Standalone Service Contracts](docs/adr/0009-multi-tenancy-business-units.md)

### Handoff & Execution Plan
- [plan.md](plan.md) — Current implementation status, verification checklist, Phase 1 hardening log, and Phase 2+ roadmap

### Machine-Readable Contracts (`contracts/`)

#### OpenAPI 3.1 Specifications (`contracts/openapi/`)
| Spec | Owner | Port (internal) | Purpose |
| --- | --- | --- | --- |
| [bff-web-api.yaml](contracts/openapi/bff-web-api.yaml) | `bff-web` | `8080` | Frontend-facing API (sessions, composed views, forms, SSE) |
| [identity-auth-service.yaml](contracts/openapi/identity-auth-service.yaml) | `identity-auth-service` | `8101` | Swappable OIDC/JWT token issuer (dev personas → Corp SSO) |
| [org-entitlement-service.yaml](contracts/openapi/org-entitlement-service.yaml) | `org-entitlement-service` | `8102` | Org hierarchy, teams/queues, PDP authz, query scopes, barriers |
| [catalog-config-service.yaml](contracts/openapi/catalog-config-service.yaml) | `catalog-config-service` | `8103` | Product catalog, versioned forms, task templates, routing & SLAs |
| [request-service.yaml](contracts/openapi/request-service.yaml) | `request-service` | `8104` | Service requests, state machine, assignment/reassignment, notes |
| [workflow-task-service.yaml](contracts/openapi/workflow-task-service.yaml) | `workflow-task-service` | `8105` | Temporal-backed multi-task DAGs, four-eyes approvals, doc gates |
| [document-service.yaml](contracts/openapi/document-service.yaml) | `document-service` | `8106` | Pre-signed upload/download, one-time client links, AV scan, verification |
| [notification-service.yaml](contracts/openapi/notification-service.yaml) | `notification-service` | `8107` | In-app feed, channel preferences, template dispatch tracking |
| [audit-service.yaml](contracts/openapi/audit-service.yaml) | `audit-service` | `8108` | Append-only hash-chained compliance audit trail & export |
| [customer-service.yaml](contracts/openapi/customer-service.yaml) | `customer-service` | `8109` | Customer index (institutions, individuals, accounts, contacts & master-system crosswalk) |
| [product-service.yaml](contracts/openapi/product-service.yaml) | `product-service` | `8110` | Asset classes, products, settlement/CCP defaults & lookups |
| [rules-engine-service.yaml](contracts/openapi/rules-engine-service.yaml) | `rules-engine-service` | `8112` | Stateless declarative JSON AST evaluation & RE2-safe form validation |

> Additional internal/companion runtimes without separate OpenAPI files: `bff-public-intake` (`:8090`), `bff-org-entitlement-admin` (`:8092`) + `org-entitlement-admin-ui` (`:8082`), `bff-document-admin` (`:8094`) + `document-admin-ui` (`:8084`), 7 standalone `outbox-relay` workers, and optional `otel-collector` + `jaeger`.

#### Async Events (`contracts/events/`)
- [asyncapi.yaml](contracts/events/asyncapi.yaml) — AsyncAPI 3.0 specification for RabbitMQ topic exchanges, queues, DLQs, and domain event payloads.
- [event-envelope.schema.json](contracts/events/event-envelope.schema.json) — JSON Schema (2020-12) for the standard CloudEvents v1.0 wrapper.

#### Dynamic Configuration Schemas & Examples (`contracts/schemas/`)
- [dynamic-form-schema.json](contracts/schemas/dynamic-form-schema.json) — Meta-schema governing configurable request forms & conditional UI rules.
- [workflow-template.schema.json](contracts/schemas/workflow-template.schema.json) — Meta-schema governing multi-task DAG templates, document checklists & maker-checker gates.
- Examples:
  - [ssi-update-form-v1.json](contracts/schemas/examples/ssi-update-form-v1.json) — Settlement Standing Instructions (SSI) Update
  - [trade-settlement-break-v1.json](contracts/schemas/examples/trade-settlement-break-v1.json) — Trade Settlement Fail / Break Investigation
  - [clearing-issue-v1.json](contracts/schemas/examples/clearing-issue-v1.json) — CCP / Clearing Break & Allocation Issue

#### Database Blueprint (`contracts/db/`)
- [schema-overview.sql](contracts/db/schema-overview.sql) — Reference PostgreSQL 16 DDL segmented strictly by service database (includes RLS patterns, indexes, outbox/inbox, maker-checker constraints, and append-only audit chain).

---

## Core Architectural Guarantees

1. **Zero-Trust API-First Layering:** No service trusts the edge or BFF blindly. Every downstream microservice validates caller JWT claims (`srt_tenant_id`, `token_use`, `client_id`), enforces standalone RBAC/ABAC/org-scope via `org-entitlement-service` (with Redis L2 caching and event-driven invalidation), and scopes every query and event to `tenant_id`.
2. **Fail-Closed Multi-Tenant Database Isolation:** 11 dedicated PostgreSQL 16 containers (10 service DBs + Temporal) managed by Alembic migrations, composite tenant keys/FKs, and `ENABLE` + `FORCE ROW LEVEL SECURITY` across **58 tables** in 9 tenant DBs via `srt_common.rls.tenant_session()`.
3. **Signed Async Messaging & Isolated Workers:** Standalone per-service `outbox-relay` workers hold single-DB credentials, poll UUID-only `outbox_tenant_signals`, assert `row.tenant_id == envelope.srttenantid`, and publish HMAC-SHA256-signed CloudEvents (`srtsig`/`srtsigkid`) over `srt.events.v1`.
4. **Swappable Microservices & Vertical-Slice Companions:** Every service owns its database and exposes versioned contracts; `org-entitlement-service` and `document-service` also ship standalone `bff/`, `frontend/` (SPA + Shadow DOM Web Component), and `docker-compose.yml` stacks. Unauthenticated external uploads are isolated inside `bff-public-intake` on `public_intake_net`.
5. **Metadata-Driven Scalability & Regulated Auditability:** Onboarding a Capital Markets desk requires versioned JSON form/workflow/routing configs evaluated by `rules-engine-service` (RE2-safe AST). Maker-checker SoD is enforced in both PDP and PostgreSQL `CHECK` constraints, `audit_db` maintains per-tenant append-only SHA-256 hash chains with mutation-blocking triggers, and `document-service` enforces quarantine-first magic-byte/AV scanning with durable `object_cleanup_queue` deletion retries.

---

## Running the Platform (Docker Compose)

```powershell
# Full stack
docker compose -f infra/docker-compose.yml up --build

# With optional OpenTelemetry Collector + Jaeger tracing
docker compose -f infra/docker-compose.yml --profile observability up -d

# Standalone vertical-slice admin consoles
docker compose -f services/org-entitlement-service/docker-compose.yml up -d --build
docker compose -f services/document-service/docker-compose.yml up -d --build
```

| UI / Endpoint | URL | Credentials / Notes (Local Dev Only) |
| --- | --- | --- |
| SRT Web Application (`gateway` → `web-spa` + `bff-web`) | http://localhost:8088 | Pick any pre-seeded persona on login screen |
| Client One-Time Upload Link (`gateway` → `bff-public-intake`) | `http://localhost:8088/upload/<token>` | Public, no login; `X-Upload-Token` header & rate limited |
| Org & Entitlement Admin UI (`bff-org-entitlement-admin`) | http://localhost:8088/entitlement-admin/ | Standalone port: http://127.0.0.1:8092 |
| Document Governance Admin UI (`bff-document-admin`) | http://localhost:8088/document-admin/ | Standalone port: http://127.0.0.1:8094 |
| Temporal Web UI | http://localhost:8233 | None (local dev) |
| RabbitMQ Management UI | http://127.0.0.1:15672 | `srt` / `dev_rmq_password` |
| Object Store Console (`pgsty/silo`, MinIO fork) | http://127.0.0.1:9001 | `minioadmin` / `minioadmin_dev_secret` (S3 API `:9000`) |
| Jaeger UI *(with `--profile observability`)* | http://127.0.0.1:16686 | Collector OTLP `:4317`/`:4318`, Prom `:8889` |
| PostgreSQL 16 (11 dedicated containers) | `127.0.0.1:5433`–`5443` | One container per service DB + `postgres-temporal` (`5443`) |

### Key Walkthroughs
- **SSI Update (`CM.SSI_UPDATE`):** Sign in as *Alex Mercer (FO Rates Trader)* → submit an SSI Update (try toggling **DTCC** and **Beneficiary Changed** to see dynamic fields, warning banners, and required docs) → switch to *Tom Hayes (BO SSI Maker)* → generate a **one-time client upload link**, open it in an incognito tab to upload a PDF, or use **MO Upload** → verify the document (signals Temporal) → complete maker tasks → switch to *Elena Rostova (BO SSI VP Checker)* to approve the **Four-Eyes Approval** (try approving as Maker to confirm SoD denial!).
- **Trade Settlement Fail (`CM.SETTLEMENT_FAIL`):** Submit a fail request → sign in as *Marcus Bell* → use **Reassign Team** with a reason code and handoff note (triggers `ACCEPT_REQUIRED` handshake on AMER queues and `ping_pong_alert` after bouncing `≥ 3` times).
- **Compliance Audit:** Sign in as *David Chen (Compliance Auditor)* → open **Compliance Audit** to inspect the append-only SHA-256 hash-chained log.

## Phase 1 Implementation Decisions (Confirmed)

1. **Information Barriers / MNPI (Phased):** Phase 1 enforces org/team/queue/legal-entity scoping, `PII_SENSITIVE` masking, and Maker-Checker SoD. Full MNPI / Chinese Wall clearance management is kept behind `ENABLE_INFORMATION_BARRIERS=false` and empty `barrier_tags[]` seams for Phase 2+.
2. **Client Document Intake:** Supports **secure one-time capability upload links** (no client login, hashed token, single-use/short TTL, AV quarantine) plus authenticated **MO/BO manual upload**. A separate **email-to-case** ingestion flow is documented as a future out-of-scope adapter slot.
3. **Workflow Engine:** **Temporal** is used from day one behind `workflow-task-service` (with `workflow_db` serving as the fast entitlement-scoped relational read projection and SoD audit record).
4. **First Vertical Slice:** `CM.SSI_UPDATE` (dynamic form + one-time client upload link + MO upload + verification + four-eyes approval) and `CM.SETTLEMENT_FAIL` (cross-team reassignment + bounce-back detection + linked SSI update).
