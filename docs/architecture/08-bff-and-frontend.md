# 08 — BFF & React Frontend Architecture

## 1. Multi-BFF Topology (Isolated by Trust Boundary & UI)

Frontend SPAs **never** call domain microservices directly. SRT currently operates **four focused BFFs** separated by trust boundary and network:

| BFF | Runtime & Port | Network(s) | Downstream Access | Key Responsibilities |
| --- | --- | --- | --- | --- |
| `bff-web` | Fastify / TypeScript (`:8080`) | `edge_net`, `internal_net` | All 10 employee domain APIs + Redis | Modularized composition root (`config.ts`, `lib/{redis,http,session,telemetry}.ts`, 11 domain route plugins under `src/routes/`), `srt_session` HttpOnly cookie, CSRF, `X-Tenant-Id` forwarding, tenant-filtered SSE (`srt:sse:events`), redacted Pino logger, Redis fixed-window auth rate limiting |
| `bff-public-intake` | Zero-dep `node:http` (`:8090`) | `edge_net`, `public_intake_net` | `document-service` `/v1/public-upload*` **only** | Unauthenticated one-time client upload proxy using `X-Upload-Token` header; 64 KB body limit; zero cookies, Redis, or employee service access |
| `bff-org-entitlement-admin` | Zero-dep `node:http` (`:8092`) | `edge_net`, `entitlement_admin_net` | `identity-auth-service` + `org-entitlement-service` **only** | Standalone companion BFF (`services/org-entitlement-service/bff`); `srt_ent_admin_session` cookie + CSRF + confidential client refresh/revoke; bounded in-memory sessions (swap to Redis for multi-replica prod) |
| `bff-document-admin` | Zero-dep `node:http` (`:8094`) | `edge_net`, `document_admin_net` | `identity-auth-service` + `document-service` **only** | Standalone companion BFF (`services/document-service/bff`); `srt_doc_admin_session` cookie + CSRF + confidential client refresh/revoke; keeps public uploads strictly in `bff-public-intake` |

All three `node:http` BFFs have **zero third-party runtime npm dependencies** and refuse startup if `ENABLE_DEV_AUTH=true` outside `APP_ENV=local` (same guard in `bff-web`).

### Key `bff-web` Responsibilities
| Responsibility | Implementation in `bff-web` |
| --- | --- |
| **Confidential OIDC Auth** | Opaque `HttpOnly; SameSite=Strict` cookie (`srt_session`); tokens held in Redis (never `localStorage`) with automatic JWT refresh |
| **CSRF & Redaction** | `X-CSRF-Token` validated on every mutation; logger redacts `authorization`, `cookie`, `x-csrf-token`, `x-upload-token`, `set-cookie` |
| **Screen Composition** | Parallel downstream fan-out (`/requests/:id/workspace`, `/catalog/request-types/:code/intake-bundle`) |
| **Tenant-Scoped SSE** | `GET /api/v1/stream` backed by Redis Pub/Sub (`srt:sse:events`), filtered strictly to the session's active `tenantId` |
| **Telemetry & Errors** | `installBffTelemetry(app)` propagates W3C `traceparent` + exposes `/metrics`; returns RFC 9457 `application/problem+json` |

---

## 2. Frontend Applications & Embeddable Web Components

1. **`frontend/web` (`web-spa`, `:8081` → `/`):** Main React 18 + TypeScript + Vite SPA covering queue workbench (search, `Account` column, bulk claim/reassign), dynamic intake wizard, case detail workspace (`PATCH` + `If-Match` 412 conflict modal, ad-hoc tasks, doc download/legal hold/link revoke), tasks/four-eyes queue, notifications modal, Catalog/Form/Workflow/Routing Admin UI, Compliance Audit view (+ integrity verify), and public `/upload/:token` client upload page (`ClientUploadPage.tsx`).
2. **`services/org-entitlement-service/frontend` (`org-entitlement-admin-ui`, `:8082` → `/entitlement-admin/` & host `127.0.0.1:8092`):** Standalone admin SPA **and** embeddable Shadow DOM Web Component (`<srt-org-entitlement-admin>`, built via `npm run build:wc`).
3. **`services/document-service/frontend` (`document-admin-ui`, `:8084` → `/document-admin/` & host `127.0.0.1:8094`):** Standalone governance SPA **and** embeddable Shadow DOM Web Component (`<srt-document-admin>`, built via `npm run build:wc`).

### Shared AST Rule Test Vectors
`tests/golden/ast-vectors.json` runs against **both** the TypeScript evaluator (`astEval.ts` via `node tests/test_ast_ts.mjs`) and Python (`rules-engine-service` / `srt_common/ast_eval.py`) in CI so client preview and server validation cannot diverge.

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
