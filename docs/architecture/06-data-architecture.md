# 06 — Data Architecture & Persistence Strategy

## 1. Isolated Database-per-Service Topology

All persistence runs on **PostgreSQL 16**. Each microservice connects with its **own restricted role** to its **own isolated database** (zero cross-DB grants, zero foreign keys across service boundaries, zero shared schemas).

| Database | Owner Service | DB Role | Est. Year-1 Size | Est. Year-7 Size (incl. archive) | Partition Strategy |
| --- | --- | --- | --- | --- | --- |
| `identity_db` | `identity-auth-service` | `svc_identity` | `< 100 MB` | `< 500 MB` | None (dev IdP only) |
| `entitlement_db` | `org-entitlement-service` | `svc_entitlement` | `~500 MB` | `~2 GB` | None (6k users, ~1k queues) |
| `catalog_db` | `catalog-config-service` | `svc_catalog` | `~200 MB` | `~1 GB` | None (immutable versions) |
| `request_db` | `request-service` | `svc_request` | `15–40 GB` | `100–250 GB` | Range by `created_at` (quarterly) once >10M rows |
| `workflow_db` | `workflow-task-service` | `svc_workflow` | `20–50 GB` | `140–350 GB` | Range by `created_at` (quarterly) |
| `document_db` | `document-service` | `svc_document` | `5–15 GB` (metadata; blobs in S3!) | `40–100 GB` | Metadata only; blobs in S3/MinIO (10–60 TB/yr) |
| `notification_db` | `notification-service` | `svc_notification` | `10–25 GB` | Rolling 180-day TTL | Monthly range, drop expired partitions |
| `audit_db` | `audit-service` | `svc_audit` (append-only) | `40–100 GB` | `300–700 GB` hot/cold | Monthly range + cold WORM S3 Parquet archival |

> Reference DDL for every database: [schema-overview.sql](../../contracts/db/schema-overview.sql).

---

## 2. Core Entity-Relationship Diagrams

### `entitlement_db` — Org Tree, Queues, Roles & Information Barriers

```mermaid
erDiagram
    ORG_UNITS ||--o{ ORG_UNITS : "parent_id"
    ORG_UNITS ||--o{ ORG_UNIT_CLOSURE : "ancestor / descendant"
    ORG_UNITS ||--o{ TEAMS : "belongs_to"
    TEAMS ||--o{ WORK_QUEUES : "owns"
    USERS ||--o{ TEAM_MEMBERSHIPS : "has"
    TEAMS ||--o{ TEAM_MEMBERSHIPS : "contains"
    TEAMS ||--o{ QUEUE_ACCESS_GRANTS : "staffs"
    WORK_QUEUES ||--o{ QUEUE_ACCESS_GRANTS : "accessed_by"
    USERS ||--o{ ROLE_ASSIGNMENTS : "holds"
    ROLES ||--o{ ROLE_ASSIGNMENTS : "assigned"
    USERS ||--o{ USER_BARRIER_CLEARANCES : "cleared_for"
    INFORMATION_BARRIERS ||--o{ USER_BARRIER_CLEARANCES : "grants"
    USERS ||--o{ DELEGATIONS : "delegator / delegate"
```

### `catalog_db` — Versioned Product Forms, Workflow Templates & Routing

```mermaid
erDiagram
    ASSET_CLASSES ||--o{ REQUEST_TYPES : "classifies"
    REQUEST_TYPES ||--o{ FORM_SCHEMA_VERSIONS : "versions"
    REQUEST_TYPES ||--o{ WORKFLOW_TEMPLATE_VERSIONS : "versions"
    REQUEST_TYPES ||--o{ ROUTING_RULES : "routes"
    SLA_POLICIES ||--o{ ROUTING_RULES : "applies"
    BUSINESS_CALENDARS ||--o{ SLA_POLICIES : "uses"
```

### `request_db` — Requests, Reassignments, Comments & External Refs

```mermaid
erDiagram
    SERVICE_REQUESTS ||--o{ REQUEST_ASSIGNMENT_HISTORY : "tracks"
    SERVICE_REQUESTS ||--o{ REQUEST_COMMENTS : "has"
    SERVICE_REQUESTS ||--o{ REQUEST_WATCHERS : "watched_by"
    SERVICE_REQUESTS ||--o{ REQUEST_LINKS : "links"
    SERVICE_REQUESTS ||--o{ REQUEST_EXTERNAL_REFS : "maps_to_oms_ccp"
    SERVICE_REQUESTS ||--o{ REQUEST_SLA_EVENTS : "clocks"
    SERVICE_REQUESTS ||--o{ OUTBOX_EVENTS : "emits_tx"
```

### `workflow_db` — Multi-Task DAG & Maker-Checker Instances

```mermaid
erDiagram
    WORKFLOW_INSTANCES ||--o{ TASK_INSTANCES : "contains"
    TASK_INSTANCES ||--o{ TASK_DEPENDENCIES : "predecessor / successor"
    TASK_INSTANCES ||--o{ TASK_DOCUMENT_REQUIREMENTS : "requires"
    TASK_INSTANCES ||--o{ TASK_APPROVALS : "records_maker_checker"
    TASK_INSTANCES ||--o{ TASK_REASSIGNMENT_HISTORY : "tracks"
```

---

## 3. Hybrid Dynamic Storage Pattern (`Promoted Columns` + `JSONB`)

Storing *only* JSONB breaks queue filtering and sorting performance at millions of rows. Storing *only* rigid columns prevents onboarding 200+ Capital Markets products. This blueprint uses the **Hybrid Pattern**:

- **Promoted Typed Columns** (indexed with B-tree composites) on `service_requests`:
  - Operational: `request_number`, `request_type_code`, `asset_class_code`, `status`, `priority`, `owner_org_id`, `owner_team_id`, `owner_queue_id`, `assignee_user_id`, `requester_user_id`, `sla_due_at`, `ola_due_at`, `reassignment_count`, `escalated`, `barrier_tags` (`TEXT[]` + GIN), `sensitivity_tier`
  - Financial-services searchable: `legal_entity_id`, `region_code`, `counterparty_id`, `trade_id`, `isin`, `cusip`, `settlement_date`, `value_date`, `currency`, `notional_amount` (`NUMERIC(24,6)` — never float!), `settlement_venue`, `ccp_venue`
- **Dynamic Payload (`payload_jsonb`)**: Stores all product-specific fields validated against `form_schema_version_id`, indexed selectively with GIN `jsonb_path_ops` for ad-hoc deep search.
- **Form Pinning**: `form_schema_version_id` and `workflow_template_version_id` are non-null immutable UUIDs referencing `catalog_db` (logical cross-service ref, not SQL FK).

### Exact Numeric & Time Conventions
- **Money / Quantities / Rates:** `NUMERIC(24,6)` in Postgres; exact decimal strings in JSON APIs/events (e.g., `"12500000.250000"`). Zero floating-point math.
- **Timestamps:** `TIMESTAMPTZ` stored in UTC everywhere; market cutoff dates stored as `DATE` alongside explicit `market_timezone` / `business_calendar_code`.
- **Identifiers:** UUIDv7 (time-sortable, index-friendly!) for internal primary keys; human-readable sequential business keys for ops desks (`SR-2026-000001`, `TSK-2026-000042`).

---

## 4. Concurrency, Idempotency & Data Safety

- **Optimistic Locking:** Every mutable aggregate (`service_requests`, `task_instances`, `form_schema_versions`, `documents`) carries `row_version INT NOT NULL DEFAULT 1`. Updates assert `WHERE id = $1 AND row_version = $2`, returning `409 Conflict` / `412 Precondition Failed` on stale `If-Match` ETag.
- **Idempotency Keys:** Each mutating service maintains `idempotency_keys(key, actor_id, request_hash, response_status, response_body, expires_at)` (24h retention) so retries from flaky networks or browser double-clicks never create duplicate requests or double-reassign.
- **Soft-Delete / Zero Hard-Delete on Regulated Entities:** Requests, tasks, documents, assignments, approvals, and audit records are **never** hard-deleted in normal operation. Drafts may be cancelled/purged only before submission if policy allows.
- **PostgreSQL Row-Level Security (RLS):** Enabled on `service_requests`, `request_comments`, `documents`, and `task_instances` as a second defense line behind PDP-generated SQL predicates (`SET LOCAL app.cleared_barriers = '...'`, `app.allowed_queue_ids = '...'`, `app.is_compliance_override = 'false'`).
- **Tamper-Evident Audit Chain (`audit_db`):**
  - Application role `svc_audit` has **only** `SELECT` and `INSERT` privileges (`REVOKE UPDATE, DELETE, TRUNCATE`).
  - Each row stores `prev_entry_hash` and `entry_hash = sha256(prev_entry_hash || canonical_json(entry))` per monthly partition stream, allowing periodic cryptographic verification jobs and WORM export to S3 Object Lock.

---

## 5. Encryption, Backups & Retention

- **At Rest:** AES-256 volume/storage encryption on Postgres, MinIO/S3, and Redis backups; application-level envelope encryption (KMS) optional for highest-sensitivity `PII_SENSITIVE` attributes (e.g., full bank account IBAN if stored beyond masked ref).
- **Backup / RPO / RTO:** Automated continuous WAL archiving (PITR) + daily snapshots; target `RPO ≤ 5 min`, `RTO ≤ 30 min`.
- **Cold Archival:** After `24 months` closed (configurable per jurisdiction), partition dumps + document blobs move to immutable S3 Glacier / Object Lock (`7 years` SEC 17a-4 / MiFID II baseline; extended indefinitely if `legal_hold = true`).
- **Future Search Read-Model:** Once cross-type full-text search or BI analytics exceeds Postgres capacity, subscribe an **OpenSearch** (or ClickHouse) indexer to RabbitMQ domain events without touching OLTP DBs.
