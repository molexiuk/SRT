# 05 — Dynamic Forms, Multi-Task Workflows & Document Verification

## 1. Metadata-Driven Dynamic Form Engine

Every product/request type (`CM.SSI_UPDATE`, `CM.SETTLEMENT_FAIL`, `CM.CLEARING_BREAK`, `IB.DEAL_FEE_APPROVAL`, etc.) is driven by an immutable versioned JSON Schema artifact conforming to [dynamic-form-schema.json](../../contracts/schemas/dynamic-form-schema.json).

### Architecture of a Dynamic Form Version
```text
FormDefinition (versioned, immutable when PUBLISHED)
├── metadata: requestTypeCode, schemaVersion, title, description, assetClass, effectiveFrom
├── layout: tabs / sections / collapsible groups / responsive 1–3 column grid
├── fields[]: typed field descriptors
│   ├── key, label, helpText, placeholder, componentType
│   ├── dataType: string | integer | decimal | currency_amount | date | datetime | boolean | enum | multi_enum | entity_lookup | user_lookup | repeatable_grid
│   ├── validation: required, regex, min/max, scale, cross-field expressions
│   ├── promotedColumn?: maps high-frequency field → indexed column in request_db (e.g., isin, trade_id, settlement_date, notional_amount, currency)
│   ├── lookupSource?: { sourceKey: "counterparties" | "legal_entities" | "ssi_profiles" | "custodians" | "ccps", dependsOn: ["legal_entity_id"], searchable: true }
│   ├── access?: { visibility: "ALL" | "INTERNAL_OPS", classification, readPermissions, writePermissions, maskPattern }
│   └── defaultValue / prefillFromContext
├── rules[]: declarative conditional logic (ZERO eval() / arbitrary JS!)
│   ├── when: safe AST predicate (all/any/not, eq/neq/in/gt/lt/isEmpty/matches)
│   └── then: show | hide | require | unrequire | enable | disable | setValue | clearValue | setOptionFilter | showWarningBanner
├── documentRequirements[]: declarative required/conditional doc types (e.g., if notional > 10M require CALLBACK_EVIDENCE)
└── submissionSummary: key-value badges shown in list grids & header cards
```

### Safe Expression Evaluation (Stateless `rules-engine-service`)
- Conditional rules use a **strict declarative JSON AST** (e.g., `{"all": [{"field": "update_type", "op": "eq", "value": "NEW_BENEFICIARY"}, {"field": "currency", "op": "in", "value": ["USD", "EUR", "GBP"]}]}`).
- Evaluated consistently via **shared golden vectors** (`tests/golden/ast-vectors.json`) by:
  - Frontend React dynamic renderer (`astEval.ts`, tested via `tests/test_ast_ts.mjs`)
  - Dedicated stateless **`rules-engine-service` (`:8112`)** enforcing RE2-safe regex checks and bounded AST depth/count (`/v1/rules/evaluate`, `/evaluate-batch`, `/evaluate-form`, `/validate`), called by `catalog-config-service` and by `workflow-task-service` Temporal activities.
- Supported widgets now include `account_lookup` / `account_code` with `autoFill` backed by `customer-service` (`:8109`) alongside `product-service` (`:8110`) taxonomy lookups.

### Supported Field Types Tailored to Financial Services
- `currency_amount` — Exact decimal string (`"12500000.50"`, never IEEE float!) + ISO 4217 currency selector.
- `security_id` — ISIN (ISO 6166 check-digit), CUSIP, SEDOL, Ticker with format validator.
- `bic_swift` — ISO 9362 8/11-char BIC validator.
- `settlement_date` — Date picker annotated with holiday calendar warnings (`T+1`, `T+2`, non-business-day warning).
- `entity_lookup` — Async typeahead backed by `catalog-config-service` lookup proxy / future `refdata-integration-service`.
- `repeatable_grid` — Multi-row structured sub-table (e.g., multiple failing trade legs, split allocations, multiple currency SSIs inside one request).
- `info_callout` — Read-only compliance or cutoff warning banner shown conditionally.

### Form Versioning & In-Flight Safety
- Draft → Review (four-eyes optional for high-risk templates) → Published (SHA-256 checksum, immutable) → Deprecated.
- **Open & closed requests stay pinned** to `form_schema_version_id`.
- A newer version can specify `compatibleMigrationHint` only if ops explicitly runs a guided upgrade; automatic silent rewriting of submitted payloads is **prohibited**.

---

## 2. Multi-Task Workflow Engine (Temporal in `workflow-task-service`)

`workflow-task-service` uses **Temporal** from day one (see [ADR-0007](../adr/0007-temporal-workflow-engine.md)). When a request is submitted (`request.case.created.v1`), the service starts a durable Temporal workflow (`ServiceRequestWorkflow`, ID `sr-{tenant_id}-{request_id}` with custom `Keyword` search attribute `TenantId`) seeded with the pinned `workflow_template_version_id` JSON and projects task state into PostgreSQL (`workflow_db`) via idempotent activities for fast queue queries and hard DB-level Maker-Checker `CHECK` constraints.

- **Temporal Signals:** `document_verified`, `document_rejected`, `task_action` (`complete`/`approve`/`reject`), `update_sla`, and `cancel_workflow`.
- **Temporal Timers & Version Patches:** Uses `workflow.patched()` for zero-downtime deterministic evolution:
  - `rules-engine-activity-v1` — evaluates task `activationCondition` predicates via `evaluate_activation_conditions_activity` → `rules-engine-service`.
  - `sla-warning-timers-v1` — durable `75%` / `90%` / `100%` milestones emitting `workflow.sla.warning.v1` and `workflow.sla.breached.v1` (re-armable via `update_sla` signal).
  - `strict-four-eyes-v1` — enforces `FOUR_EYES_APPROVAL` action-type separation, `SKIPPED` guards, and downstream DAG cascade reset back to `PENDING_DEPS` when a verified document is later rejected.

### Example DAG: Settlement Standing Instructions (SSI) Update

```mermaid
flowchart LR
    T1["T1: Triage & Initial<br/>Duplicate Check<br/>(ACTION — SSI Team)"]
    T2["T2: Collect Client<br/>SSI Letter & Auth Signatory<br/>(CLIENT_DOC_COLLECTION)"]
    T3["T3: Perform Recorded<br/>Client Callback<br/>(ACTION — Independent Caller)"]
    T4["T4: Verify Documents &<br/>Signature vs. Mandate<br/>(DOC_VERIFICATION — Maker)"]
    T5["T5: Four-Eyes Final<br/>SSI Approval<br/>(FOUR_EYES_APPROVAL — Checker ≠ Maker)"]
    T6["T6: Update SSI Golden<br/>Source & Confirm<br/>(EXTERNAL_SYSTEM_UPDATE)"]
    T7["T7: Reconcile Pending<br/>Trades & Close<br/>(RECONCILIATION)"]

    T1 --> T2
    T1 --> T3
    T2 --> T4
    T3 --> T5
    T4 --> T5
    T5 --> T6
    T6 --> T7
```

- **Parallel execution:** T2 (client doc collection) and T3 (recorded callback) unlock simultaneously after T1 finishes.
- **Blocking gates:** T4 cannot complete until required document categories (`SSI_CONFIRMATION_LETTER`, `AUTHORIZED_SIGNATORY_CHECK`) are `AV_CLEAN` **and** `VERIFIED` in `document-service`.
- **Maker-Checker (Four-Eyes):** T5 enforces `checker_user_id != T4.completed_by_user_id` **and** `checker_user_id != T3.completed_by_user_id` (configurable `distinctFromTaskCodes[]`) — validated in Python domain logic **and** DB constraint/trigger.
- **Rejection / Send-Back Loop:** If T4 rejects a doc or T5 rejects approval, the engine deterministically re-opens T2 (`AWAITING_CLIENT`) with rejection reason, increments `attempt_number`, preserves prior rejected documents as `SUPERSEDED` / `REJECTED` (never deleted!), and updates parent request status via event.

### Task Types Catalog
| Task Type | Behavior | Typical Owner |
| --- | --- | --- |
| `ACTION` | Manual operational step with configurable mini-form checklist/output fields | MO/BO specialist |
| `CLIENT_DOC_COLLECTION` | Tracks requested document types from client/FO; moves request to `AWAITING_CLIENT`; auto-advances or alerts when uploaded | MO/Client Service |
| `DOC_VERIFICATION` | Gate tied to `document_ids[]`; requires checklist confirmation + clean AV scan + reviewer verification decision | BO Ops / KYC |
| `FOUR_EYES_APPROVAL` | Approve/Reject with `distinctFromTaskCodes` & optional `minApproverRole` / notional threshold | VP / Senior Checker |
| `EXTERNAL_SYSTEM_UPDATE` | Captures external ticket/confirmation ref (e.g., ALERT SSI ID, DTC Ack #, Murex Trade ID); Phase 2 triggers ACL adapter | BO Static Data / Settlements |
| `RECONCILIATION` | Compare expected vs. actual state before closure (e.g., settlement match confirmed) | Settlements / Clearing |
| `NOTIFICATION_STEP` | Automated milestone notification (e.g., send confirmation advice to FO/Client) | System |

### Conditional Task Materialization & Ad-Hoc Tasks
- Tasks support `activationCondition` (same safe JSON AST as forms): e.g., *only spawn `CALLBACK_TASK` if notional ≥ \$1M or beneficiary bank changed*.
- Authorized team leads can inject **ad-hoc tasks** (`POST /v1/workflows/{id}/tasks`) mid-flight (e.g., consult Legal or Tax) and wire them before completion.
- **Task-Level Reassignment:** An individual task can be reassigned to a specialized peer team (e.g., `BO_KYC_DOCS` verifies the signatory mandate while `BO_SSI_EMEA` retains ownership of the parent request).

### Parent Request Status Rollup Rules
Driven asynchronously by `workflow.instance.*` and `workflow.task.*` events:
- Any open task of type `CLIENT_DOC_COLLECTION` in `WAITING_EXTERNAL` → parent suggests/sets `AWAITING_CLIENT` (if no internal active tasks).
- Any open task `READY`/`IN_PROGRESS` of type `DOC_VERIFICATION` or `FOUR_EYES_APPROVAL` → `AWAITING_VERIFICATION`.
- All mandatory workflow tasks `COMPLETED` (or `SKIPPED` by rule) → request transitions to `RESOLVED` (auto-close after grace window, or manual close with resolution code).
- Task `BLOCKED` or approval `REJECTED` → alerts parent owner without silently dropping the case.

---

## 3. Document Collection & Verification Lifecycle (`document-service`)

```mermaid
stateDiagram-v2
    [*] --> UPLOAD_INTENT : POST /v1/documents/upload-intent (returns pre-signed PUT URL)
    UPLOAD_INTENT --> PENDING_SCAN : PUT blob to S3/MinIO + POST /complete (SHA-256 check)
    UPLOAD_INTENT --> EXPIRED : Upload TTL elapsed
    PENDING_SCAN --> QUARANTINED : Malware/DLP detected (alert + block download)
    PENDING_SCAN --> CLEAN : AV scan passed
    PENDING_SCAN --> SCAN_FAILED : Scanner error (retry w/ backoff)
    CLEAN --> PENDING_VERIFICATION : Attached to DOC_VERIFICATION task
    PENDING_VERIFICATION --> VERIFIED : Checker marks verified (checklist + notes)
    PENDING_VERIFICATION --> REJECTED : Invalid / expired / signature mismatch
    REJECTED --> SUPERSEDED : New version uploaded for same slot
    VERIFIED --> LEGAL_HOLD : Regulatory/dispute hold applied (blocks purge)
```

### Key Financial-Services Document Controls (Implemented)
1. **Never Stream Blobs Through API Pods:** Browser uploads directly to S3-compatible `pgsty/silo` (dev) / S3 (prod) via pre-signed URL (`max 50 MB`, object key `{tenant_id}/{document_id}/v{version}/{file_name}`) governed by tenant-scoped `allowed_file_formats` + magic-byte validation.
2. **Quarantine-First, Fail-Closed Policy:** Pre-signed download URLs are **refused** (`423`) while status is `PENDING_SCAN`, `SCAN_FAILED`, or `QUARANTINED`. Any S3 read or scanner exception sets `SCAN_FAILED` (never fail-open `CLEAN`).
3. **Zero Sync Coupling to `request-service`:** `document-service` maintains a local RLS-protected `resource_scope_projections` table fed asynchronously by `request.case.{created,updated,reassigned,status_changed}.v1` RabbitMQ events (keeping denormalized ownership aligned on reassignment).
4. **Durable Orphan/Deletion Cleanup:** Deletes enqueue into `object_cleanup_queue` (with `object_cleanup_signals`) and a background sweeper retries strict S3 object removal with exponential backoff under `FORCE RLS`.
5. **Governance Registries & Standalone Admin UI:** Manages `document_types`, `allowed_file_formats`, document versions, legal holds, and upload link revocation via the standalone **Document Admin UI** (`/document-admin/`, `<srt-document-admin>` + `bff-document-admin`).
6. **Document Intake Channels (Phase 1):**
   - **Authenticated Internal Upload (FO/MO/BO)** via `bff-web`.
   - **Secure One-Time Client Upload Link** (see [ADR-0008](../adr/0008-onetime-client-upload-links.md)) — routed via isolated `bff-public-intake` (`:8090`, `public_intake_net`) using the **`X-Upload-Token` header** (redacted in Nginx logs and OTel spans), SHA-256 hashed in DB, single-use/short TTL, `410 Gone` on reuse/expiry/revoke.
   - **Email-to-Case (Future / Out of Scope):** Reserved `EMAIL_INTAKE` `source_channel` slot.
