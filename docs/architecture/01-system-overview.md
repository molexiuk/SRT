# 01 — System Overview & Architecture Principles

## 1. Business Purpose & Context

This platform is an enterprise **Service Request Tool (SRT)** system built for **Corporate & Investment Banking (CIB)** and **Capital Markets** middle and back office operations. It enables front office (sales, trading, bankers, coverage) and middle office teams to submit structured, product-specific requests that are routed to specialized middle/back office queues, decomposed into multi-step operational tasks (including client document collection, four-eyes verification, and downstream account/SSI updates), tracked against business-day SLAs, and reassigned across teams when misrouted — all within a strictly entitled organizational hierarchy.

### Scale & Operational Profile
| Dimension | Target | Architectural Implication |
| --- | --- | --- |
| Total named users | 5,000–6,000 | Standard enterprise SSO/SCIM sync; horizontal stateless pods |
| Peak concurrent users | 1,200–1,800 (market open / T+1 settlement cutoff) | Read-heavy queue polling + SSE push; Redis PDP cache; indexed DB queries |
| Teams / work queues | 150–400 teams, 300–1,000 queues | Materialized org tree / closure table; dynamic queue routing rules |
| Request types / product templates | 100–500+ (grows continuously) | Zero-code versioned JSON form & DAG workflow engine |
| Sustained request volume | 5,000–25,000 requests/day (1.5M–6M/yr) | Time-partitioned request & audit tables; promoted searchable columns |
| Tasks per request | 1–25 (median ~3–5) | Independent `workflow-task-service` DAG orchestration |
| Document attachments | 10,000–50,000 files/day (avg 1–5 MB) | Direct pre-signed upload/download to S3-compatible store; zero BFF buffering |
| Audit retention | 7+ years (MiFID II / SEC 17a-4 / SOX readiness) | Append-only DB, monthly partitions, WORM cold archival |
| Availability target | 99.9% during regional market hours (Sun 22:00 – Fri 22:00 UTC) | Multi-replica stateless services, HA Postgres, RabbitMQ quorum queues |

---

## 2. High-Level System Context (C4 Level 1)

```mermaid
flowchart LR
    FO["Front Office Users<br/>(Trading, Sales, IB Bankers)"]
    MO["Middle Office Users<br/>(Trade Support, Client Service, Risk)"]
    BO["Back Office Users<br/>(Settlements, Clearing, SSI, KYC Ops)"]
    ADM["Platform & Config Admins<br/>(Catalog, Routing, Entitlements)"]
    COMP["Compliance & Audit<br/>(Read-Only Surveillance & Export)"]

    SRT["CIB / Capital Markets<br/>Service Request Tool<br/>Platform"]

    IDP["Corporate SSO / IdP<br/>(OIDC / Entra ID / Ping / Dev IdP)"]
    HR["HR & Org Directory<br/>(Workday / Active Directory)"]
    TRADING["Upstream Trade & Client Systems<br/>(OMS / TMS / Client Master / RefData)"]
    MARKET["Post-Trade Venues & Golden Sources<br/>(SSI DB, DTCC, Euroclear, CCPs)"]
    COMMS["Enterprise Channels<br/>(Email / SMTP, MS Teams)"]

    FO --> SRT
    MO --> SRT
    BO --> SRT
    ADM --> SRT
    COMP --> SRT

    SRT <-->|"OIDC Auth & Token Validation"| IDP
    HR -->|"Org & Membership Feed (Phase 2)"| SRT
    TRADING -.->|"Reference Lookups / Links (ACL)"| SRT
    SRT -.->|"Account / SSI Updates (ACL)"| MARKET
    SRT -->|"Notifications"| COMMS
```

---

## 3. Container & Layered Architecture (C4 Level 2)

```mermaid
flowchart TB
    subgraph ClientTier["Client Tier (Browser)"]
        SPA["web-spa<br/>React + TypeScript + Vite"]
    end

    subgraph EdgeTier["Edge / Ingress Tier"]
        GW["API Gateway / Reverse Proxy<br/>TLS · Rate Limit · CORS · Request ID"]
    end

    subgraph BFFTier["Backend-for-Frontend Tier (Node.js / TypeScript)"]
        BFF["bff-web (Fastify :8080)<br/>Confidential OIDC · Cookie Session · CSRF<br/>Screen Composition · Dynamic Form Bundle · SSE"]
        REDIS[("Redis 7<br/>Sessions · PDP Cache · Rate Limits")]
        BFF <--> REDIS
    end

    subgraph ServiceMesh["Internal Microservices Network (Python / FastAPI — No Direct External Exposure)"]
        IDP["identity-auth-service :8101<br/>(Dev OIDC/JWT — Swappable)"]
        ENT["org-entitlement-service :8102<br/>Org Tree · PDP · Barriers"]
        CAT["catalog-config-service :8103<br/>Product Catalog · Forms · Templates"]
        REQ["request-service :8104<br/>Cases · State · Assignment · Reassign"]
        WKF["workflow-task-service :8105<br/>Multi-Task DAG · Four-Eyes"]
        DOC["document-service :8106<br/>Pre-Signed URLs · AV · Verify"]
        NOTIF["notification-service :8107<br/>In-App Feed · Email · Teams"]
        AUDIT["audit-service :8108<br/>Immutable Hash-Chained Log"]
        CUST["customer-service :8109<br/>Institutions · Individuals · Accounts · Index"]
        PRD["product-service :8110<br/>Asset Classes · Products · Defaults"]
        ACL["refdata-integration-service :8111<br/>(Extension Slot — Phase 2/3 ACL)"]
    end

    subgraph DataTier["Isolated Persistence & Messaging Tier"]
        PG["PostgreSQL 16<br/>Logical DB & Role per Service"]
        RMQ[("RabbitMQ 3.13+<br/>Quorum Queues · Topic Exchange · DLX")]
        OBJ[("S3-Compatible Object Store<br/>MinIO (dev) / S3 / Blob (prod)")]
        AV["Malware Scanner Port<br/>ClamAV / Enterprise AV API"]
    end

    SPA -->|"HTTPS + HttpOnly Cookie + CSRF"| GW
    GW -->|"/api/v1/*"| BFF
    BFF -.->|"OIDC Code/Token"| IDP
    BFF -->|"Bearer OBO JWT (≤5 min)"| ENT
    BFF --> CAT
    BFF --> REQ
    BFF --> WKF
    BFF --> DOC
    BFF --> NOTIF
    BFF --> AUDIT

    ENT <--> REDIS
    REQ -->|"Authz / Scope Check"| ENT
    WKF -->|"Authz / Check"| ENT
    DOC -->|"Authz / Barrier Check"| ENT
    CAT -->|"Authz Check"| ENT
    AUDIT -->|"Authz Check"| ENT

    REQ -.->|"Validate schema ref"| CAT
    WKF -.->|"Fetch DAG template"| CAT
    DOC -->|"Pre-signed URLs"| OBJ
    DOC -.->|"Scan trigger"| AV

    IDP --- PG
    ENT --- PG
    CAT --- PG
    REQ --- PG
    WKF --- PG
    DOC --- PG
    NOTIF --- PG
    AUDIT --- PG

    REQ -->|"Outbox → Publish"| RMQ
    WKF -->|"Outbox → Publish"| RMQ
    DOC -->|"Outbox → Publish"| RMQ
    CAT -->|"Outbox → Publish"| RMQ
    ENT -->|"Outbox → Publish"| RMQ

    RMQ -->|"Consume"| WKF
    RMQ -->|"Consume"| NOTIF
    RMQ -->|"Consume"| AUDIT
    RMQ -->|"Consume"| REQ
    RMQ -->|"Consume"| ENT
    RMQ -.->|"Future"| ACL
```

---

## 4. Core Architectural Principles

1. **BFF Isolation & Channel Independence:** `web-spa` communicates exclusively with `bff-web`. External API consumers, mobile apps, or a future client-facing portal receive their own dedicated BFF (`bff-external` / `bff-partner`) with independent rate limits, schemas, and token scopes without modifying domain services.
2. **Defense-in-Depth Entitlements on Every API Call:** Security is never limited to UI hiding or gateway checks. Every microservice verifies the JWT signature and claims, consults `org-entitlement-service` (with short-TTL Redis caching and event-driven invalidation) for action + resource + org-scope + Information Barrier checks, and enforces query predicates directly in SQL (reinforced by PostgreSQL RLS on sensitive tables).
3. **Strict Service Autonomy & Database Isolation:** Zero shared databases, zero cross-service SQL joins, zero shared ORM models. Services integrate strictly via versioned HTTP OpenAPI contracts (queries / immediate validation) and versioned CloudEvents over RabbitMQ (state propagation & decoupling).
4. **Swappable By Design (Hexagonal / Ports & Adapters):** Every external dependency (IdP, message broker, object storage, AV scanner, workflow engine, notification channels, refdata feeds) sits behind a narrow internal interface/port. Every microservice can be re-implemented in a different language or replaced with a COTS/managed platform as long as it satisfies its OpenAPI/AsyncAPI contract.
5. **Metadata-Driven Extensibility:** Capital Markets products move fast. Request fields, layouts, conditional logic, validation, routing rules, SLAs, document checklists, and task DAGs live in immutable versioned metadata managed by `catalog-config-service` rather than hard-coded branches in frontend or backend code.
6. **Transactional Integrity Without Distributed 2PC:** Cross-service workflows use the **Transactional Outbox** pattern for reliable event publication and **Idempotent Inbox** deduplication for at-least-once consumers. No distributed database locks or two-phase commits.
7. **Regulatory Compliance by Construction:** Financial services controls — four-eyes / maker-checker separation, Information Barriers (Chinese Walls / MNPI), append-only tamper-evident audit logging, immutable versions of forms/workflows for historical cases, and 7-year retention holds — are built into core contracts from day one, not bolted on later.

---

## 5. End-to-End Request Lifecycle Overview

```mermaid
sequenceDiagram
    actor FO as Front Office User
    participant SPA as web-spa (React)
    participant BFF as bff-web (Node/TS)
    participant CAT as catalog-config
    participant ENT as org-entitlement
    participant REQ as request-service
    participant RMQ as RabbitMQ
    participant WKF as workflow-task
    participant DOC as document-service
    participant AUD as audit-service
    participant NOT as notification

    FO->>SPA: Select "SSI Update" request type
    SPA->>BFF: GET /api/v1/catalog/request-types/CM.SSI_UPDATE/intake-bundle
    BFF->>CAT: GET published form schema + lookup options
    BFF->>ENT: Check submit entitlement & desk scope
    BFF-->>SPA: Dynamic Form Schema (v3) + allowed entities/options

    FO->>SPA: Fill dynamic fields + Submit
    SPA->>BFF: POST /api/v1/requests (Idempotency-Key)
    BFF->>REQ: POST /v1/requests (OBO JWT)
    REQ->>ENT: POST /v1/authz/check (request:create + org/barrier)
    ENT-->>REQ: ALLOW + resolved requester org context
    REQ->>CAT: Validate payload vs pinned schema v3 + evaluate routing rule
    CAT-->>REQ: Valid + target queue (BO_SSI_VERIFICATION_EMEA) + SLA + template v2
    REQ->>REQ: DB Tx: insert request + assignment + outbox event
    REQ-->>BFF: 201 Created (SR-2026-004812)
    BFF-->>SPA: 201 Created

    REQ-->>RMQ: Publish request.case.created.v1
    RMQ-->>WKF: Deliver → instantiate workflow DAG v2 (Doc Collect → Verify → Update SSI)
    RMQ-->>AUD: Deliver → append hash-chained audit entry
    RMQ-->>NOT: Deliver → notify queue watchers (+ SSE push via BFF)
```

---

## 6. Key Non-Functional Requirements Summary

- **Latency targets (p95, internal):** PDP check (cached) `< 5 ms`; PDP check (cache miss) `< 25 ms`; Queue list endpoint (BFF composed, 50 rows) `< 250 ms`; Dynamic form bundle `< 150 ms`; Request submission write `< 300 ms`; Async event fan-out to task creation `< 2 s`.
- **Idempotency:** All mutating `POST` commands require `Idempotency-Key` (stored 24h in owning service DB or Redis); `PATCH`/`PUT` require optimistic concurrency via `ETag` / `If-Match` (`row_version`).
- **Observability:** Structured JSON logs, W3C `traceparent` + `X-Correlation-Id` propagated from SPA → BFF → HTTP calls → CloudEvents → consumer logs; OpenTelemetry metrics & traces exported to collector.
- **Accessibility & UX:** Keyboard-first dense ops grid, WCAG 2.1 AA contrast and focus navigation, saved queue filters, bulk reassignment with preview.
- **Data Protection:** TLS 1.3 externally, mTLS internally (service mesh in prod), AES-256 encryption at rest (Postgres + Object Store + backups), PII/MNPI field tagging in schemas for masked logs and granular access control.
