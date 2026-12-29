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

### Safe Expression Evaluation (No Code Injection)
- Conditional rules use a **strict declarative JSON AST** (e.g., `{"all": [{"field": "update_type", "op": "eq", "value": "NEW_BENEFICIARY"}, {"field": "currency", "op": "in", "value": ["USD", "EUR", "GBP"]}]}`).
- Evaluated identically by **both**:
  - Frontend React dynamic renderer (instant UX feedback)
  - Backend Python validator in `catalog-config-service` / `request-service` (authoritative server-side enforcement — never trusts client validation!).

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

`workflow-task-service` uses **Temporal** from day one (see [ADR-0007](../adr/0007-temporal-workflow-engine.md)). When a request is submitted (`request.case.created.v1`), the service starts a durable Temporal workflow (`ServiceRequestWorkflow`, ID `sr-{requestId}`) seeded with the pinned `workflow_template_version_id` JSON and projects task state into PostgreSQL (`workflow_db`) via idempotent activities for fast queue queries and hard DB-level Maker-Checker `CHECK` constraints.

- **Temporal Signals:** `document_uploaded`, `document_verified`, `document_rejected`, `task_completed`, `task_approved`, `task_rejected`, `task_reassigned`, `adhoc_task_added`, `request_cancelled`.
- **Temporal Timers:** Durable SLA warnings (75%/90%/100%), client upload link expiry reminders, and `ACCEPT_REQUIRED` handoff auto-escalation timers.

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

### Key Financial-Services Document Controls
1. **Never Stream Blobs Through API Pods:** Browser uploads directly to MinIO/S3 via pre-signed URL (`max 50 MB`, allow-listed MIME types + magic-byte validation on async scan).
2. **Quarantine-First Policy:** Pre-signed download URLs are **refused** while status is `PENDING_SCAN`, `SCAN_FAILED`, or `QUARANTINED`.
3. **Immutable Versioning:** Re-uploading a corrected client letter creates `version = 2` with `supersedes_document_id = v1`; old file stays preserved for audit trail.
4. **Verification Checklist:** Templates specify structured verification checks (e.g., *Letterhead matches legal entity*, *Dated within 90 days*, *Authorized signatory verified against mandate*, *IBAN/BIC check-digit matches request form*).
5. **Retention & Legal Hold:** Documents carry `retention_until` (default 7 years post request closure) and optional `legal_hold = true` preventing lifecycle deletion.
6. **Document Intake Channels (Phase 1):**
   - **Authenticated Internal Upload (FO/MO/BO)** via `bff-web`.
   - **Secure One-Time Client Upload Link** (see [ADR-0008](../adr/0008-onetime-client-upload-links.md)) — unauthenticated capability URL (`/upload/{token}`) exposing only the generic request ref and requested doc type, SHA-256 hashed in DB, single-use/short TTL, quarantine-first AV scan.
   - **Email-to-Case (Future / Out of Scope):** Documented future adapter feeding `request-service` and `document-service`.
