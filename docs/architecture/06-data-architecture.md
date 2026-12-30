# 06 — Data Architecture & Persistence Strategy

## 1. Isolated Database-per-Service Topology (11 Dedicated PostgreSQL 16 Containers)

All persistence runs on **PostgreSQL 16**, with **one dedicated container, volume, and restricted role per database** locally (`127.0.0.1:5433`–`5443`; zero cross-DB grants, zero foreign keys across service boundaries, zero shared schemas). Schema changes run exclusively via **Alembic migrations** (`alembic==1.14.1`, `AUTO_RUN_MIGRATIONS` toggle for initContainer/Job deploys).

| Database (Host Port) | Owner Service | DB Role | Current Alembic Head | RLS Tables | Partition / Notes |
| --- | --- | --- | --- | --- | --- |
| `identity_db` (`5433`) | `identity-auth-service` | `svc_identity` | `0003_oauth_persistence` | 0 *(platform IdP; `dev_personas` non-RLS)* | OAuth clients, refresh tokens, keys, dev personas |
| `entitlement_db` (`5434`) | `org-entitlement-service` | `svc_entitlement` | `0007_composite_tenant_fks` | 13 | `tenants` platform registry + `tenant_memberships`, org closure, queues, roles, delegations |
| `catalog_db` (`5435`) | `catalog-config-service` | `svc_catalog` | `0005_queue_rls_and_signals` | 8 | Request types, immutable versions, routing, SLA, `business_calendars` & holidays |
| `request_db` (`5436`) | `request-service` | `svc_request` | `0005_queue_rls_and_signals` | 8 | Promoted columns (incl. `account_code`) + `payload_jsonb`, `reassignment_reason_codes` |
| `workflow_db` (`5437`) | `workflow-task-service` | `svc_workflow` | `0006_queue_rls_and_signals` | 7 | Temporal read projection + `task_approvals` DB SoD `CHECK` constraints |
| `document_db` (`5438`) | `document-service` | `svc_document` | `0008_object_cleanup_queue` | 8 | Metadata, `resource_scope_projections`, `object_cleanup_queue`, `document_types`, `allowed_file_formats`, `client_upload_links` |
| `notification_db` (`5439`) | `notification-service` | `svc_notification` | `0006_queue_rls_and_signals` | 2 | Rolling 180-day TTL target |
| `audit_db` (`5440`) | `audit-service` | `svc_audit` (append-only) | `0005_queue_rls_and_signals` | 2 | Per-tenant SHA-256 hash chain + `prevent_audit_mutation()` trigger |
| `customer_db` (`5441`) | `customer-service` | `svc_customer` | `0006_composite_tenant_fks` | 6 | Institutions, individuals, `customer_accounts`, contacts, external crosswalk |
| `product_db` (`5442`) | `product-service` | `svc_product` | `0005_queue_rls_and_signals` | 4 | `asset_classes`, `products`, settlement/CCP defaults |
| `temporal` / `temporal_visibility` (`5443`) | Temporal Server | `svc_temporal` | Managed by `temporalio/auto-setup` | — | Dedicated `postgres-temporal` container |

> *Total: **58 RLS-protected tables** across 9 tenant DBs verified by [verify_rls_live.py](../../tests/integration/verify_rls_live.py) (note: `outbox_tenant_signals` and `object_cleanup_signals` are intentionally non-RLS UUID-only wakeup tables; `outbox_events` and `inbox_processed_events` are strictly `FORCE RLS`).*
> Reference baseline DDL: [schema-overview.sql](../../contracts/db/schema-overview.sql) (live source of truth is each service's `db/migrations/versions/`).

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
  - Financial-services searchable: `legal_entity_id`, `region_code`, `counterparty_id`, `account_code`, `trade_id`, `isin`, `cusip`, `settlement_date`, `value_date`, `currency`, `notional_amount` (`NUMERIC(24,6)` — never float!), `settlement_venue`, `ccp_venue`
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
- **Fail-Closed PostgreSQL Row-Level Security (RLS) (Implemented):** All **58 tenant-owned tables** across the 9 tenant databases enable **`ENABLE` + `FORCE ROW LEVEL SECURITY`** with `USING` and `WITH CHECK` bound to transaction-local `app.current_tenant_id` (applied automatically via `srt_common.rls.tenant_session()`, persisting across `commit()` via an `after_begin` hook). Unset GUC returns 0 rows and rejects `INSERT`. Two narrow `FOR SELECT`-only lookup policies allow pre-tenant resolution without mutating rows: `wf_request_tenant_lookup` (`app.lookup_request_id` on `workflow_instances`) and `upload_link_token_lookup` (`app.upload_token_hash` on `client_upload_links`).
- **Per-Tenant Tamper-Evident Audit Chain (`audit_db`):**
  - `UPDATE`, `DELETE`, and `TRUNCATE` are revoked from `PUBLIC` **and** blocked by the `prevent_audit_mutation()` database trigger (even for `svc_audit`).
  - Hash chains are scoped by **`(tenant_id, partition_month, sequence_no)`** with `entry_hash = sha256(prev_entry_hash || canonical_json(entry))`, so each business unit verifies and exports its chain independently.

---

## 5. Encryption, Backups & Retention

- **At Rest:** AES-256 volume/storage encryption on Postgres, MinIO/S3, and Redis backups; application-level envelope encryption (KMS) optional for highest-sensitivity `PII_SENSITIVE` attributes (e.g., full bank account IBAN if stored beyond masked ref).
- **Backup / RPO / RTO:** Automated continuous WAL archiving (PITR) + daily snapshots; target `RPO ≤ 5 min`, `RTO ≤ 30 min`.
- **Cold Archival:** After `24 months` closed (configurable per jurisdiction), partition dumps + document blobs move to immutable S3 Glacier / Object Lock (`7 years` SEC 17a-4 / MiFID II baseline; extended indefinitely if `legal_hold = true`).
- **Future Search Read-Model:** Once cross-type full-text search or BI analytics exceeds Postgres capacity, subscribe an **OpenSearch** (or ClickHouse) indexer to RabbitMQ domain events without touching OLTP DBs.
