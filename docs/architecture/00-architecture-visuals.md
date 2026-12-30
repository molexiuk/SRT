# 00 — Visual Architecture Guide (High-Level & Detailed Diagrams)

This document provides version-controlled Mermaid visuals of the **Enterprise Service Request Tool (SRT)** architecture at both a **high level** and a **detailed level**, synchronized with `infra/docker-compose.yml`, `infra/nginx/nginx.conf`, `infra/otel/otel-collector-config.yaml`, and `tests/integration/verify_rls_live.py`.

---

## 1. High-Level System Context (C4 Level 1)

```mermaid
flowchart LR
    FO["Front Office (Trading, Sales, IB)"]
    MO["Middle Office (Trade Support, Client Service)"]
    BO["Back Office (SSI Maker & VP Checker, Fails, Clearing)"]
    EXT["External Institutional Client (One-Time Upload Link)"]
    ADM["Platform & Config Admins"]
    AUD["Compliance & Audit"]

    SRT["SRT Platform (CIB & Capital Markets, 5-6k Users)"]

    IDP["Corporate SSO / IdP (OIDC: Entra, Okta, Ping, Dev IdP)"]
    OMS["Upstream OMS / TMS / MDM / HR (Phase 2 ACL :8111)"]
    CSD["Post-Trade Venues (ALERT, DTCC, Euroclear, CCPs)"]
    COMMS["Enterprise Channels (Email, MS Teams, SIEM)"]

    FO --> SRT
    MO --> SRT
    BO --> SRT
    EXT -->|"X-Upload-Token (no login)"| SRT
    ADM --> SRT
    AUD --> SRT

    SRT <-->|"OIDC Auth & JWKS"| IDP
    OMS -.->|"Reference & Org Sync"| SRT
    SRT -.->|"Account / SSI Updates"| CSD
    SRT -->|"Alerts & Archive"| COMMS
```

---

## 2. High-Level 5-Tier & 6-Network Trust Topology

```mermaid
flowchart TB
    subgraph EDGE["edge_net (Ingress, UIs & 4 Isolated BFFs)"]
        GW["NGINX gateway (:8088) — limit_req 10r/s · 64k Cap · URI Redaction"]
        SPA["web-spa (:8081) — React 18 / Vite"]
        EAUI["org-entitlement-admin-ui (:8082 / host :8092) + WC"]
        DAUI["document-admin-ui (:8084 / host :8094) + WC"]
        BFF["bff-web (:8080) — Fastify / TS"]
        PUB["bff-public-intake (:8090) — 0-dep node:http"]
        EABFF["bff-org-entitlement-admin (:8092) — 0-dep node:http"]
        DABFF["bff-document-admin (:8094) — 0-dep node:http"]
    end

    subgraph PUBNET["public_intake_net (internal: true)"]
        PUB_RULE["Only bff-public-intake <-> document-service /v1/public-upload*"]
    end

    subgraph EADMINNET["entitlement_admin_net (internal: true)"]
        EADMIN_RULE["Only bff-org-entitlement-admin <-> identity + entitlement"]
    end

    subgraph DADMINNET["document_admin_net (internal: true)"]
        DADMIN_RULE["Only bff-document-admin <-> identity + document"]
    end

    subgraph INTNET["internal_net (internal: true)"]
        CORE["11 Python/FastAPI Services (:8101–:8110, :8112) + 7 outbox-relay Workers"]
        DATA["11x PostgreSQL 16 (58 FORCE RLS Tables) · Temporal · RabbitMQ · Redis · Silo"]
    end

    subgraph ADMNET["admin_net (127.0.0.1 loopback only)"]
        MGMT["PG :5433–:5443 · RMQ UI :15672 · Silo :9000/:9001 · Temporal UI :8233 · Jaeger :16686"]
    end

    GW --> SPA
    GW --> BFF
    GW --> PUB
    GW --> EABFF
    GW --> EAUI
    GW --> DABFF
    GW --> DAUI

    PUB --> PUBNET
    PUBNET --> CORE
    EABFF --> EADMINNET
    EADMINNET --> CORE
    DABFF --> DADMINNET
    DADMINNET --> CORE
    BFF --> CORE
    CORE --- DATA
    DATA --- MGMT
```

---

## 3. Detailed Microservice, Outbox Relay & 11-Database Map

```mermaid
flowchart TB
    subgraph BFFs["BFF Layer"]
        BFFW["bff-web (:8080, Fastify)"]
        BFFP["bff-public-intake (:8090, 0-dep)"]
        BFFE["bff-org-entitlement-admin (:8092, 0-dep)"]
        BFFD["bff-document-admin (:8094, 0-dep)"]
    end

    subgraph Services["11 Python / FastAPI Services (cap_drop: ALL · read_only · non-root)"]
        IDP["identity-auth-service (:8101)"]
        ENT["org-entitlement-service (:8102, PDP)"]
        CAT["catalog-config-service (:8103)"]
        REQ["request-service (:8104)"]
        WKF["workflow-task-service (:8105, Temporal SDK)"]
        DOC["document-service (:8106)"]
        NOT["notification-service (:8107)"]
        AUD["audit-service (:8108)"]
        CUST["customer-service (:8109)"]
        PRD["product-service (:8110)"]
        RULE["rules-engine-service (:8112, stateless RE2)"]
    end

    subgraph Relays["7 Standalone outbox-relay Workers (1 DB Credential Each)"]
        R_ENT["outbox-relay-entitlement"]
        R_CAT["outbox-relay-catalog"]
        R_REQ["outbox-relay-request"]
        R_WKF["outbox-relay-workflow"]
        R_DOC["outbox-relay-document"]
        R_CUST["outbox-relay-customer"]
        R_PRD["outbox-relay-product"]
    end

    subgraph Infra["Shared Infrastructure & Observability"]
        RMQ[("RabbitMQ 3.13 — srt.events.v1 / srt.dlx.v1")]
        TEMP["Temporal 1.26 (:7233, UI :8233)"]
        REDIS[("Redis 7 (:6379) — Sessions, PDP L2, SSE")]
        SILO[("pgsty/silo (:9000/:9001) — srt-documents")]
        OTEL["otel-collector (:4317/:4318/:8889) -> jaeger (:16686)"]
    end

    subgraph DBs["11 Dedicated PostgreSQL 16 Containers (127.0.0.1:5433–:5443)"]
        DB_ID[("identity_db (:5433) — 0 RLS")]
        DB_ENT[("entitlement_db (:5434) — 13 RLS")]
        DB_CAT[("catalog_db (:5435) — 8 RLS")]
        DB_REQ[("request_db (:5436) — 8 RLS")]
        DB_WKF[("workflow_db (:5437) — 7 RLS")]
        DB_DOC[("document_db (:5438) — 8 RLS")]
        DB_NOT[("notification_db (:5439) — 2 RLS")]
        DB_AUD[("audit_db (:5440) — 2 RLS, append-only")]
        DB_CUST[("customer_db (:5441) — 6 RLS")]
        DB_PRD[("product_db (:5442) — 4 RLS")]
        DB_TMP[("postgres-temporal (:5443)")]
    end

    BFFW --> IDP
    BFFW --> ENT
    BFFW --> CAT
    BFFW --> REQ
    BFFW --> WKF
    BFFW --> DOC
    BFFW --> NOT
    BFFW --> AUD
    BFFW --> CUST
    BFFW --> PRD
    BFFW <--> REDIS
    BFFP -->|"X-Upload-Token"| DOC
    BFFE --> IDP
    BFFE --> ENT
    BFFD --> IDP
    BFFD --> DOC

    REQ -->|"Validate & Route"| CAT
    REQ -->|"Account Check"| CUST
    CAT -->|"RE2 AST"| RULE
    WKF -.->|"Temporal Activity"| RULE
    WKF <--> TEMP
    TEMP --- DB_TMP
    DOC <--> SILO
    ENT <--> REDIS
    NOT -->|"Pub/Sub srt:sse:events"| REDIS

    IDP --- DB_ID
    ENT --- DB_ENT
    CAT --- DB_CAT
    REQ --- DB_REQ
    WKF --- DB_WKF
    DOC --- DB_DOC
    NOT --- DB_NOT
    AUD --- DB_AUD
    CUST --- DB_CUST
    PRD --- DB_PRD

    DB_ENT --- R_ENT
    DB_CAT --- R_CAT
    DB_REQ --- R_REQ
    DB_WKF --- R_WKF
    DB_DOC --- R_DOC
    DB_CUST --- R_CUST
    DB_PRD --- R_PRD

    R_ENT --> RMQ
    R_CAT --> RMQ
    R_REQ --> RMQ
    R_WKF --> RMQ
    R_DOC --> RMQ
    R_CUST --> RMQ
    R_PRD --> RMQ

    RMQ -->|"q.workflow.domain-events.v1"| WKF
    RMQ -->|"q.request.workflow-events.v1"| REQ
    RMQ -->|"q.document.scope-projections.v1"| DOC
    RMQ -->|"q.notification.all-events.v1"| NOT
    RMQ -->|"q.audit.all-events.v1"| AUD
    RMQ -->|"q.entitlement.invalidation.v1"| ENT
    Services -.->|"Opt-in OTLP/HTTP JSON"| OTEL
```

---

## 4. Detailed Sequence: Intake, Temporal DAG, One-Time Upload & Four-Eyes SoD

```mermaid
sequenceDiagram
    actor FO as "Front Office"
    actor EXT as "External Client"
    actor MKR as "BO SSI Maker"
    actor CHK as "BO SSI VP Checker"
    participant GW as "NGINX :8088"
    participant BFF as "bff-web / bff-public-intake"
    participant REQ as "request-service"
    participant CAT as "catalog + rules-engine + customer"
    participant PDP as "org-entitlement PDP"
    participant REL as "outbox-relay"
    participant RMQ as "RabbitMQ srt.events.v1"
    participant WKF as "workflow-task + Temporal"
    participant DOC as "document-service + Silo"
    participant AUD as "audit-service"

    FO->>GW: POST /api/v1/requests (CM.SSI_UPDATE, DTCC)
    GW->>BFF: Cookie + X-CSRF-Token + Idempotency-Key
    BFF->>REQ: OBO JWT (<=5m) + X-Tenant-Id
    REQ->>PDP: POST /v1/authz/check (request:case:create)
    PDP-->>REQ: ALLOW + actorOrgUnitId
    REQ->>CAT: RE2 AST validate, account check & route
    CAT-->>REQ: BO_SSI_AMER_EQ (ACCEPT_REQUIRED) + SLA
    REQ->>REQ: Tx (FORCE RLS) — request + outbox + signal
    REQ-->>FO: 201 Created (SR-2026-00xxxx)

    REL->>RMQ: Publish signed request.case.created.v1
    RMQ->>WKF: Start sr-{tid}-{rid} (TenantId SA + SLA timers)
    RMQ->>DOC: Update resource_scope_projections
    RMQ->>AUD: Append tenant hash-chained entry

    MKR->>DOC: POST /upload-links (256-bit token, SHA-256 stored)
    EXT->>GW: GET/POST /api/v1/public-upload (X-Upload-Token)
    GW->>BFF: limit_req 10r/s + 64k cap + redacted URI
    BFF->>DOC: public_intake_net -> upload_link_token_lookup RLS
    DOC-->>EXT: Pre-signed PUT URL (300s)
    EXT->>DOC: PUT blob to pgsty/silo + complete (link consumed -> 410)
    DOC->>DOC: Magic-byte + fail-closed AV scan (SCAN_FAILED / CLEAN)
    MKR->>DOC: POST /verify (VERIFIED)
    REL->>RMQ: Publish document.file.verified.v1
    RMQ->>WKF: Signal document_verified -> unlock T4/T5

    MKR->>WKF: POST /tasks/{T5}/approve (self-approval attempt)
    WKF->>PDP: Check makerUserIds (T3, T4)
    PDP-->>WKF: 403 ERR_SOD_VIOLATION
    CHK->>WKF: POST /tasks/{T5}/approve (distinct user)
    WKF->>WKF: DB CHECK passes + complete workflow
    REL->>RMQ: Publish workflow.task.completed.v1
    RMQ->>REQ: Rollup status -> RESOLVED
    RMQ->>AUD: Append final chain entry
```

---

## 5. Defense-in-Depth Multi-Tenant `FORCE RLS` & Signed Event Pipeline

```mermaid
flowchart LR
    JWT["OBO JWT (RS256): srt_tenant_id, token_use, client_id"]
    HDR["X-Tenant-Id verified vs. tenant_memberships"]
    CACHE["Redis L2: srt:ent:{tenant_id}:u:{user_id} (300s, RMQ invalidated)"]
    RLS["srt_common.rls.tenant_session(): SET LOCAL app.current_tenant_id (58 FORCE RLS Tables)"]
    SIG["outbox_tenant_signals (UUID-only) -> outbox-relay asserts row.tenant_id == srttenantid"]
    HMAC["HMAC-SHA256 CloudEvent (srtsig / srtsigkid) + AMQP srt_tenant_id header"]
    CONS["Consumer verifies sig + header -> inbox (tenant_id, consumer_name, event_id)"]
    AUDIT["audit_events: advisory lock per (tenant_id, month) + SHA-256 chain + prevent_audit_mutation()"]

    JWT --> HDR --> CACHE --> RLS --> SIG --> HMAC --> CONS --> AUDIT
```
