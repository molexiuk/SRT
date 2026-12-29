# 08 — BFF & React Frontend Architecture

## 1. Why a Backend-for-Frontend (`bff-web`)?

`web-spa` (React + TypeScript + Vite) **never** calls domain microservices directly. `bff-web` (Node.js / TypeScript / Fastify) acts as the dedicated edge backend for the web experience:

| Responsibility | Implementation in `bff-web` |
| --- | --- |
| **Confidential OIDC Auth** | Handles Authorization Code + PKCE server-side; stores refresh tokens encrypted in Redis; sends opaque `HttpOnly; Secure; SameSite=Strict` session cookie to browser. Zero JWTs in `localStorage`. |
| **CSRF Protection** | Synchronizer token header (`X-CSRF-Token`) validated on every `POST`/`PUT`/`PATCH`/`DELETE` alongside `SameSite=Strict` and `Origin` checks. |
| **Token Exchange (OBO)** | Mints/fetches short-lived (`≤ 5 min`) downstream RS256 Bearer JWTs scoped per user session before calling microservices. |
| **Screen Composition / Aggregation** | Parallelizes downstream fan-out (e.g., `GET /api/v1/requests/{id}/workspace` fetches Request + pinned Form Schema + Workflow Tasks + Documents + Entitlement Action Flags + User Display Names in one browser round-trip!). |
| **Dynamic Form Bundle Caching** | Caches immutable published form schemas by `(schema_version_id)` with HTTP `ETag` / `Cache-Control: immutable` for instant form switching across teams. |
| **Entitlement-Driven UX Hints** | Computes `allowedActions` (`canReassignCrossTeam`, `canApprove`, `canVerifyDocs`, `canViewInternalNotes`) from PDP so buttons/tabs reflect real privileges (never replacing server-side checks!). |
| **Real-Time Live Updates (SSE)** | Exposes `GET /api/v1/stream` (Server-Sent Events) backed by Redis Pub/Sub fed from RabbitMQ consumer bridge — pushes live queue additions, task completions, reassignment alerts, AV scan completion, and notification badge counts. |
| **Error Normalization** | Passes through clean RFC 9457 `application/problem+json` with `correlationId` for one-click user bug reporting (zero stack traces leaked). |

> Future channels (e.g., external institutional client portal, mobile approvals app, partner REST API) add sibling BFFs (`bff-client-portal`, `bff-partner`) with independent auth and exposure boundaries.

---

## 2. Frontend Architecture (`web-spa` — React + TypeScript + Vite)

### Recommended Module Layout (for Phase 2 build)
```text
frontend/web/src/
├── app/                   # Router, auth bootstrap, query client, SSE listener, error boundary
├── features/
│   ├── workbenches/       # Queue Workbench (dense TanStack Table), My Tasks, Pending Acceptance, SLA At Risk
│   ├── intake/            # Guided Product/Request Type Picker + Dynamic Submission Wizard
│   ├── request-detail/    # Case Header, SLA/OLA clocks, Dynamic Form View/Edit, Task DAG panel, Doc panel, Activity/Timeline, Reassign Drawer
│   ├── documents/         # Direct-to-S3 pre-signed uploader, AV scan status pills, side-by-side Verification Checklist viewer
│   ├── approvals/         # Dedicated Four-Eyes / Checker Queue with diff view (Maker vs. Request)
│   ├── admin-catalog/     # Low-code Form Builder, Rule Builder, Workflow DAG Editor, Routing Matrix, Publish workflow
│   ├── admin-org/         # Org tree, Teams, Queues, Role assignments, Delegations, Barrier Admin
│   └── audit/             # Compliance surveillance search & export
├── components/
│   ├── dynamic-form/      # Core schema-driven renderer (registry of typed field widgets + safe AST rule evaluator)
│   └── ui/                # Accessible design system primitives (keyboard-first ops UX, light/dark tokens)
└── api/                   # Auto-generated typed client from contracts/openapi/bff-web-api.yaml
```

### Core UI Principles for 5,000–6,000 Middle/Back Office Users
- **High-Density Operational Ergonomics:** Financial ops analysts live in queues all day. Support resizable/pinned columns, saved personal/team views, instant keyboard shortcuts (`j`/`k` navigate, `c` claim, `r` reassign, `/` quick search), column sorting/filtering synced to URL query params.
- **Zero-Reload Real-Time Sync:** SSE pushes subtle deltas (`"3 new items in BO_SSI_EMEA_RATES"`, live status badges, AV scan `PENDING → CLEAN`) without wiping unsaved form edits or jumping scroll position.
- **Optimistic Concurrency UX:** If two analysts edit the same request simultaneously, `If-Match` returns `412`; UI shows a clean diff modal (*"Jane updated Priority to CRITICAL while you were editing — Reload or Compare"*).
- **Clear Barrier & Masked Field States:** Masked PII shows `****6789` with lock icon (and optional audited reveal button if entitled). Restricted cases never leak titles in toast/search previews.

---

## 3. Dynamic Form Renderer Engine

How `components/dynamic-form/` works from `catalog-config-service` JSON metadata:

```mermaid
flowchart LR
    SCHEMA["Pinned Form Schema JSON<br/>(from catalog-config)"] --> AST["Safe Rule Evaluator<br/>(JSON AST → derived UI state)"]
    DATA["Request payload_jsonb<br/>+ field permissions"] --> AST
    AST --> REG["Widget Registry<br/>(decimal currency, ISIN, BIC,<br/>entity lookup, repeatable grid)"]
    REG --> RHF["Controlled Form State<br/>(React Hook Form + Zod<br/>runtime validator)"]
    RHF -->|"Submit / Save Draft"| BFF["bff-web → request-service<br/>(re-validates authoritatively!)"]
```

- **Derived State Computation (pure function, deterministic):** Given `(schema, currentValues, userPermissions, mode: 'CREATE'|'EDIT'|'VIEW')`, compute per field: `{ visible, required, disabled, readOnly, masked, warningBanner, optionFilter }`.
- **Shared Rule Test Suite:** A single set of golden JSON test vectors runs against **both** the TypeScript AST evaluator (SPA) and Python AST evaluator (`catalog-config-service` / `request-service`) in CI to guarantee zero divergence between UI behavior and server validation.
- **Field Component Registry (Extensible):** Adding a brand-new specialized widget (e.g., `swift_mt54x_preview` or `yield_curve_tenor_grid`) registers one React component without modifying core form plumbing; schemas fall back cleanly to read-only text if an older client lacks a widget.
- **Async Lookups with Caching & Dependencies:** `dependsOn` (e.g., choosing `legal_entity_id` filters available `settlement_accounts`) cancels stale in-flight requests via `AbortController` and debounces keystrokes (`200 ms`).

---

## 4. State Management & Caching Strategy
- **Server State:** TanStack Query (stale-while-revalidate, query keys scoped by `userId + sessionId + filterHash` — cleared completely on logout or persona switch!).
- **Ephemeral Client State:** Minimal Zustand/React state for drawers, unsaved filter drafts, active inline edits.
- **Static Immutable Assets:** Published form schemas cached in memory + HTTP immutable cache headers keyed by `schemaVersionId`.
- **Resilience:** SSE auto-reconnect with exponential backoff + `Last-Event-ID` catch-up; graceful offline/degraded banner if BFF or downstream returns `503`.
