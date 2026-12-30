# SRT Platform — OWASP Security Review

> **Date:** 2026-12-29  
> **Scope:** Full read-only defensive audit across `infra/`, `bff/web/`, `frontend/web/`, `services/_common/srt_common/`, all 10 Python microservices (`identity-auth`, `org-entitlement`, `catalog-config`, `request`, `workflow-task`, `document`, `customer`, `product`, `notification`, `audit`), Dockerfiles, `requirements.txt`, and `.github/workflows/ci.yml`.  
> **Standards:** OWASP Top 10 (2021) & OWASP API Security Top 10 (2023).  
> **Note:** No functional exploit scripts or attack payloads are included; all Critical findings were cross-verified directly against source code. No unverified CVE IDs are fabricated.

---

## 1. Executive Summary

SRT already has a **strong architectural security foundation** — notably fail-closed PostgreSQL Row-Level Security (`ENABLE` + `FORCE` across 41 tables in 9 tenant DBs), RS256-pinned JWT validation, zero SQL injection, zero DOM-XSS sinks in React, `HttpOnly` + `SameSite=Strict` BFF session cookies, non-root Python/BFF containers, and safe S3 object key sanitization.

However, before moving beyond isolated local development into any shared, UAT, or regulated CIB/Capital Markets production environment, there are **7 Critical** and **13 High** findings (deduplicated across tiers) that must be remediated. Most stem from Phase 1 local-dev shortcuts (unauthenticated mock OAuth grants, `{"type": "CATALOG"}` PDP bypasses in `document-service`, missing object/user checks on a few read/notification endpoints, permissive BFF CORS, and Maker-Checker workflow gaps).

| Severity | Unique Count | Core Risk Areas |
| --- | :---: | --- |
| **Critical** | **7** | Unauthenticated wildcard `client_credentials` & `/oauth/authorize`; ungated BFF dev-persona routes; permissive CORS exposing `csrfToken`; `FOUR_EYES_APPROVAL` Maker-Checker bypass via `/complete`; cross-tenant global `users` mutation; `document-service` missing / `{"type": "CATALOG"}`-bypassed PDP checks |
| **High** | **13** | Unencoded BFF path/wildcard proxying; unauthenticated RFC 8693 token exchange & non-rotating refresh tokens; unvalidated `X-Act-As-Delegator`; service-principal `["*"]` tenant wildcard; cross-tenant FK references & privilege escalation in org admin; missing BOLA/user scoping on `workflow` read & `notification-service`; barrier/sensitivity drops on tasks & events; `request-service` form/lifecycle bypasses; `audit_events` hash-chain omissions; upload-link TOCTOU & unbounded S3 stream read; capability tokens in URLs/OTLP spans; ReDoS in `ast_eval`; unsigned RMQ events & default-tenant fallback |
| **Medium** | **15** | Hardcoded dev credentials/unauthenticated Redis/exposed non-loopback admin ports/`edge_net` tier collapse; missing TLS/`COOKIE_SECURE` fail-open; `ENABLE_INFORMATION_BARRIERS=false` default; SSE revocation/filtering gaps; refresh-token race; logout CSRF/revocation; rate-limit gaps; missing CSP/HSTS/Nginx headers; supply-chain lockfiles/digest pinning/CI permissions; `str(exc)` leakage; EICAR-only AV stub; document governance gaps; catalog Maker-Checker & default-tenant routing UUIDs; missing `If-Match` optimistic locking; Temporal mTLS/outbox consistency |
| **Low / Info** | **12** | Constant-time CSRF compare; orphaned sessions; unvalidated `sid`/UUID/`Idempotency-Key`; unauthenticated `/metrics`; `ILIKE` wildcard DoS & `ge=1` bounds; global sequences; `events.py` relay reconnect bug; container `HEALTHCHECK`/`read_only`; `AUTO_RUN_MIGRATIONS=true` & runtime DB role separation; frontend URL/JSON/error guards; `pdp_client` & `list_comments` error handling |

> [!CAUTION]
> **Do not deploy SRT to any shared or internet-reachable environment** until all 7 Critical findings (Section 2) plus HTTPS/TLS, Redis auth, `ENABLE_INFORMATION_BARRIERS=true`, and removal of dev-persona auth are resolved.

---

## 2. Critical Findings

### C-01 — Unauthenticated `client_credentials` Grant Mints Wildcard Cross-Tenant Service JWTs
- **OWASP:** A07:2021 Auth Failures, A02:2021 Crypto Failures, API2:2023 Broken Auth, API5:2023 BFLA
- **Locations:** [oidc.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/routers/oidc.py#L47-L61), [oauth.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/services/oauth.py#L120-L126), [keys.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/keys.py#L77-L99)
- **Finding:** `POST /oauth/token` accepts `grant_type=client_credentials` unconditionally with no `client_secret`, HTTP Basic auth, `private_key_jwt`, or mTLS verification, and mints a JWT containing `"srt_tenant_ids": ["*"]`, `"token_use": "service"`, `"idp_groups": ["SRT_INTERNAL_SERVICE"]`, and a hardcoded `"srt_user_id": "00000000-0000-4000-8000-000000000105"`. Because `org-entitlement-service` trusts `ctx.is_service_principal` across subjects, any caller reaching `/oauth/token` gains wildcard cross-tenant service access.
- **Remediation:** Require authenticated confidential clients (hashed `client_secret` with constant-time compare, `private_key_jwt`, or mTLS) backed by a registered client table; replace `["*"]` with explicit per-client tenant allowlists and least-privilege scopes; remove default `client_id` / fixed `srt_user_id`.

### C-02 — Unauthenticated `/oauth/authorize` Mints Codes for Arbitrary Personas Without `redirect_uri` Allowlisting
- **OWASP:** A07:2021 Auth Failures, A01:2021 Broken Access Control, API2:2023
- **Locations:** [oidc.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/routers/oidc.py#L25-L42), [oauth.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/services/oauth.py#L43-L66), [oauth.py](file:///c:/Gemini/SRT/services/identity-auth-service/app/services/oauth.py#L78-L94)
- **Finding:** Unlike `dev.py`, `GET /oauth/authorize` has no `APP_ENV` guard and no user authentication — any `persona` query parameter receives an authorization code. `client_id` and `redirect_uri` are not validated against an allowlist, `state` is interpolated without URL encoding, `exchange_token` does not verify matching `client_id`/`redirect_uri`, `nonce` is absent, and `access_token` is reused verbatim as `id_token`.
- **Remediation:** Gate mock authorize/persona flows behind explicit local-only dev configuration and swap for corporate OIDC/SSO (Entra ID / Okta / PingFederate) in non-local environments; enforce exact registered `client_id`/`redirect_uri` matching on both endpoints; URL-encode redirect parameters; mint distinct `id_token` vs `access_token` with `nonce` binding.

### C-03 — Ungated Dev-Persona Impersonation Routes in `bff-web`
- **OWASP:** A04:2021 Insecure Design, A07:2021 Auth Failures, API2:2023
- **Locations:** [auth.ts](file:///c:/Gemini/SRT/bff/web/src/routes/auth.ts#L21-L55), [docker-compose.yml](file:///c:/Gemini/SRT/infra/docker-compose.yml#L360-L361)
- **Finding:** `GET /api/v1/auth/dev-personas` and `POST /api/v1/auth/dev-persona` are registered unconditionally with no `APP_ENV` or `ENABLE_DEV_AUTH` check even when `NODE_ENV=production`.
- **Remediation:** Register dev-persona routes only when `APP_ENV === "local" && process.env.ENABLE_DEV_AUTH === "true"`; fail startup if `ENABLE_DEV_AUTH === "true"` outside isolated local profiles.

### C-04 — Permissive BFF CORS (`origin: true` + `credentials: true`) Exposing `csrfToken`
- **OWASP:** A01:2021 Broken Access Control, A05:2021 Security Misconfiguration, API8:2023
- **Locations:** [server.ts](file:///c:/Gemini/SRT/bff/web/src/server.ts#L29), [auth.ts](file:///c:/Gemini/SRT/bff/web/src/routes/auth.ts#L69)
- **Finding:** `@fastify/cors` reflects any `Origin` header with `Access-Control-Allow-Credentials: true`, while `GET /api/v1/auth/me` returns `csrfToken` in JSON. While `SameSite=Strict` blocks unrelated cross-site origins, same-site sibling subdomains (or any context attaching `srt_session`) can read `csrfToken` and issue authenticated mutating calls.
- **Remediation:** Replace `origin: true` with an exact-match origin allowlist derived from `PUBLIC_APP_BASE_URL`, or disable CORS completely in production since the SPA and BFF share the Nginx origin (`/api/`).

### C-05 — Complete Maker-Checker (`FOUR_EYES_APPROVAL`) Bypass via `complete_task`
- **OWASP:** A04:2021 Insecure Design, A01:2021 Broken Access Control, API6:2023
- **Locations:** [tasks.py](file:///c:/Gemini/SRT/services/workflow-task-service/app/services/tasks.py#L106-L158), [workflows.py](file:///c:/Gemini/SRT/services/workflow-task-service/app/workflows.py#L246-L249)
- **Finding:** `complete_task` never rejects `row["task_type"] == "FOUR_EYES_APPROVAL"`. It marks the task `COMPLETED` directly without inserting into `task_approvals` (bypassing both PDP SoD and PostgreSQL `CHECK` constraints) and signals `{"action": "complete"}`. Inside `ServiceRequestWorkflow.run`, `elif action in ("complete", "approve"):` treats `"complete"` identically to `"approve"`.
- **Remediation:** Return `409 Conflict` in `complete_task` when `task_type == "FOUR_EYES_APPROVAL"`, and enforce inside `ServiceRequestWorkflow.run` that `FOUR_EYES_APPROVAL` tasks advance only on `"approve"`. Also require verified docs on `CLIENT_DOC_COLLECTION` where applicable and add `AND status IN (...)` predicates to the `UPDATE`.

### C-06 — Cross-Tenant Mutation of Global `users` Table in `org-entitlement-service`
- **OWASP:** A01:2021 Broken Access Control, API1:2023 BOLA
- **Locations:** [admin.py](file:///c:/Gemini/SRT/services/org-entitlement-service/app/services/admin.py#L847-L965), [0004_enable_rls.py](file:///c:/Gemini/SRT/services/org-entitlement-service/migrations/versions/0004_enable_rls.py#L18-L29)
- **Finding:** `users` is a global table without `tenant_id` or RLS. `update_user` updates `display_name`, `email`, `employee_id`, `primary_org_unit_id`, `active`, and `policy_epoch` globally (`WHERE id = :id`) while invalidating Redis cache only for `ctx.tenant_id`. A tenant admin in Tenant B can deactivate or alter a shared user across Tenant A, and `create_user` allows claiming globally unique `external_subject` strings.
- **Remediation:** Scope tenant-admin updates strictly to `tenant_memberships`; restrict global `users` table mutations to a platform/IdP SCIM sync principal; scope `external_subject` uniqueness by `(idp_issuer, subject)`.

### C-07 — Missing PDP Checks & `{"type": "CATALOG"}` Authorization Bypass in `document-service`
- **OWASP:** A01:2021 Broken Access Control, API1:2023 BOLA, API5:2023 BFLA
- **Locations:** [documents.py (router)](file:///c:/Gemini/SRT/services/document-service/app/routers/documents.py#L17-L110), [upload_links.py (router)](file:///c:/Gemini/SRT/services/document-service/app/routers/upload_links.py#L18-L33), [pdp.py](file:///c:/Gemini/SRT/services/org-entitlement-service/app/services/pdp.py#L251), [documents.py (service)](file:///c:/Gemini/SRT/services/document-service/app/services/documents.py#L389-L418)
- **Finding:**
  - `GET /v1/documents` (including `includeDeleted=true`), `GET /v1/documents/{id}`, `GET /v1/documents/{id}/versions`, and `GET /v1/documents/upload-links` have **no `pdp.check` call** (only `require_auth`).
  - All mutating/download endpoints pass hardcoded `{"type": "CATALOG"}` to `pdp.check(...)`, which hits `pdp.py:251` (`if rtype in ("CATALOG", "AUDIT", "CUSTOMER", "PRODUCT") or permission.endswith(":create"): return {"allowed": True, ...}`), completely bypassing org/team/queue/requester/watcher scope, `legalEntityId`, `barrierTags`, and `makerUserIds`.
  - `verify_document` neither passes `makerUserIds` nor checks `ctx.user_id != uploaded_by_user_id`, and `pdp.py:235` enforces SoD only for `workflow:task:approve`/`reject`, not `document:file:verify`/`reject`.
- **Remediation:** Enforce `pdp.check` / `query_scope` on all document and upload-link reads; pass real `type="DOCUMENT"` descriptors (owner org/team/queue/requester/watcher, `legalEntityId`, `barrierTags`, `sensitivityTier`, `makerUserIds`) with `anti_enumeration_404=True`; extend PDP SoD rules to `document:file:verify`/`reject` and assert `uploaded_by_user_id != ctx.user_id`; restrict `includeDeleted=true` to privileged roles.

---

## 3. High Findings (Consolidated)

| ID | OWASP | Location(s) | Summary & Impact | Remediation |
| --- | --- | --- | --- | --- |
| **H-01** | A03 / A10 / API7 | `bff/web/src/routes/documents.ts:27-31,90-141`, `catalog.ts:18-42`, `requests.ts:43-124`, `tasks.ts:24` | Unencoded path params — especially wildcard `req.params["*"]` on `/file-formats/*` — allow downstream path traversal / query injection while `bff-web` attaches `Authorization` and `X-Tenant-Id`. | Validate all IDs/codes against strict regexes (UUID, code pattern), replace wildcard MIME path with query/ID lookup, use `encodeURIComponent()` and `URLSearchParams` everywhere. |
| **H-02** | A07 / A09 / API2 | `bff/web/src/routes/documents.ts:147-169`, `bff/web/src/lib/telemetry.ts:240,346,358`, `services/_common/srt_common/errors.py:93`, `infra/nginx/nginx.conf`, `ClientUploadPage.tsx` | Secret one-time upload capability tokens live in URL paths and are emitted verbatim in **OTLP span `url.path`**, Fastify/Nginx logs, and browser history. *(Caught in our newly added telemetry attributes too!)* | Emit `route` template instead of raw `url.path` in both Python and BFF telemetry immediately; move browser token to URL fragment (`/upload#<token>`) and send via `X-Upload-Token` header or POST body; add Fastify/Nginx log redaction. |
| **H-03** | A01 / API1 | `services/workflow-task-service/app/routers/workflows.py:17-20`, `services/workflow-task-service/app/services/workflows.py:21-60` | `GET /v1/workflows/by-request/{request_id}` has no `pdp.check` — any authenticated tenant user can view task metadata, assignees, and DAG state for restricted cases. | Fetch workflow/task resource descriptor and enforce `pdp.check(ctx, "workflow:task:read", resource, anti_enumeration_404=True)`. |
| **H-04** | A01 / API1 | `services/notification-service/app/routers/notifications.py:16-35`, `services/notifications.py:55-134` | `list_notifications`, `mark_notification_read`, and `mark_all_notifications_read` filter only by `tenant_id` (no `recipient_user_id`, sensitivity, or barrier checks). Global Redis channel `srt:sse:events` omits `recipientUserId`/`sensitivityTier`/`barrierTags`. | Scope queries and updates to `recipient_user_id = :uid` (returning 404 when unmatched), carry/enforce `sensitivity_tier` and `barrier_tags`, switch to per-tenant/per-user SSE channels, and truncate event text lengths. |
| **H-05** | A01 / A04 | `workflow-task-service/app/temporal_runtime.py:105-133`, `tasks.py:23-33,251`, `workflows.py:92-95`, `request-service/app/services/requests.py:350,459,482,538` | `task_instances` lacks `sensitivity_tier`; `barrier_tags` are not projected into tasks; `reassign_task` and `create_adhoc_task` hardcode `([], "PUBLIC_INTERNAL")`; subsequent request events drop classification metadata. | Add `sensitivity_tier` to `task_instances`, propagate `sensitivity_tier` + `barrier_tags` end-to-end through Temporal inputs, projection, PDP checks, `check_target_queue`, and all emitted request events. |
| **H-06** | A04 / A01 | `services/workflow-task-service/app/services/tasks.py:161-243` | `approve_task` omits `completed_on_behalf_of` from `maker_ids` (delegated maker can self-approve), skips `status`/`task_type` checks (can approve `PENDING_DEPS`), and `reject_task` accepts arbitrary `reopenTaskCode`. | Union `completed_by_user_id` and `completed_on_behalf_of` into `maker_ids`; enforce `task_type == 'FOUR_EYES_APPROVAL'` and `status IN ('READY','IN_PROGRESS')` in SQL `UPDATE` + `row_version`; allowlist `reopenTaskCode` against template. |
| **H-07** | A04 / A01 / API3 | `request-service/app/clients.py:39-48`, `catalog-config-service/app/services/form_schemas.py:186-195`, `request-service/app/services/requests.py:326-362,524-549` | `POST /v1/form-schemas/{id}/validate` ignores `request_type_code`/`status == 'PUBLISHED'`; `patch_request` merges raw JSON without schema validation, terminal-state guard, or promoted-column sync; `DRAFT -> SUBMITTED` via `transition_status` bypasses submit checks and workflow creation. | Verify `request_type_code` & `PUBLISHED` status; re-validate, block terminal states, sync promoted columns & barriers on `patch_request`; move `DRAFT -> SUBMITTED` into a dedicated `/submit` endpoint. |
| **H-08** | A07 / A02 / API2 | `services/identity-auth-service/app/services/oauth.py:17-41,96-116`, `keys.py:102-103` | RFC 8693 `token-exchange` has no client auth, no `subject_token_type`/`token_use` check, overwrites `act`, and leaks unhandled `PyJWTError` 500s. `_REFRESH_TOKENS`/`_AUTH_CODES` are unbounded plaintext in-memory dicts with non-rotating refresh tokens and no client binding or revocation endpoint. | Authenticate exchanging clients, validate `token_use` & nest `act`, store hashed tokens in Redis/DB with TTL cleanup, enforce one-time refresh rotation + reuse detection + `client_id` binding, add `/oauth/revoke`. |
| **H-09** | A01 / A07 | `services/_common/srt_common/auth.py:99-120,138`, `pdp_client.py:38,69`, `pdp.py:369-385` | Raw `X-Act-As-Delegator` header is unvalidated (no UUID check, trusted into `AuthContext.on_behalf_of_user_id`, ignored by `compute_query_scope`). Service principals missing `srt_tenant_ids` default to `["*"]`; missing `srt_tenant_id` falls back to `DEFAULT_TENANT_ID`. | Validate `X-Act-As-Delegator` as UUID and distinguish unverified header from PDP-verified/JWT-signed `act` claim; require `srt_tenant_id` in JWT; never default service principals to `["*"]`; check `token_use == "service"` strictly. |
| **H-10** | A01 / API5 | `services/org-entitlement-service/app/services/admin.py:125-189,274-283,335-565,983-1379` | Missing tenant checks on FK refs (`managerUserId`, `orgUnitId`, `legalEntityId`; `list_teams` joins global `users` without `tenant_memberships`). Role create/update accepts arbitrary permissions beyond caller's own (including `audit:log:export`), self-assigned roles/barriers, and unapproved delegations with no max TTL. | Validate every FK against `ctx.tenant_id` + composite FKs; validate role permissions against `ALL_PERMISSIONS` + "cannot grant what you don't hold"; require dual control/separate permission (`entitlement:barrier:manage`) and max TTLs on clearances/delegations. |
| **H-11** | A04 / API4 / API6 | `services/document-service/app/services/upload_links.py:189-307`, `storage.py:95-146`, `scanner.py:117-125` | `complete_public_upload` increments `used_count` after finalizing the doc without `RETURNING`/rowcount check (TOCTOU allows >`max_files` completions). Presigned PUT lacks `ContentLength`/policy cap, and `_stream_object_sync` reads unbounded streams to EOF before checking size. | Atomically increment `used_count ... WHERE used_count < max_files AND revoked_at IS NULL AND expires_at > NOW() RETURNING id` before finalizing; cap pending intents; switch to presigned `POST` with `content-length-range` or exact `ContentLength`, abort streaming above max size, and delete rejected objects. |
| **H-12** | A04 / A08 / A09 | `services/audit-service/app/hashing.py:10-41`, `services/audit-service/app/services/audit.py:41,115,164-206`, `0004_enable_rls.py` | Hash chain omits `tenant_id`, `on_behalf_of_user_id`, `sensitivity_tier`, `barrier_tags`, and **`diff_summary`**; raw ISO string vs Postgres `+00:00` causes false verification failures; 32-bit `hashtext` lock key; in-memory `.all()` verify with no contiguous sequence or tail-truncation check; `DEFAULT_TENANT_ID` fallback; `inbox_processed_events` non-RLS. | Hash all critical fields incl. canonical `diff_summary` & `tenant_id`; normalize `occurred_at` to UTC ISO-8601 before hashing; use `hashtextextended`; stream verification checking contiguous `sequence_no` + anchor signed chain tips to WORM/SIEM; reject missing `srttenantid`. |
| **H-13** | A03 / A04 / A08 / API4 | `services/_common/srt_common/ast_eval.py:23-33,66-69,189`, `catalog-config-service/app/validators.py:62-112`, `frontend/web/.../astEval.ts:80`, `services/_common/srt_common/events.py:148-277` | Dynamic regexes in form schemas, routing rules, and Temporal workflow `activationCondition` use backtracking `re`/`new RegExp` (CPU DoS / Temporal worker stall) with unbounded recursion. RabbitMQ CloudEvents are unsigned, consumers default missing `srttenantid` to `DEFAULT_TENANT_ID`, and `inbox_processed_events` keys globally on `event_id`. | Switch user-authored regexes to linear-time `re2` (backend) + complexity/length/depth caps; sign/authenticate events (HMAC/JWS or mTLS + per-service RMQ topic write ACLs); reject events missing `srttenantid`; key inbox dedup by `(tenant_id, consumer_name, event_id)`. |

---

## 4. Medium Findings (Key Themes & Exact References)

| ID | OWASP | Summary | Key Locations |
| --- | --- | --- | --- |
| **M-01** | A02 / A05 | Hardcoded dev creds across compose/`.env.example`/SQL init/`config.py`; unauthenticated plaintext Redis storing raw OAuth tokens; `minio-init` secret in shell args; plaintext `amqp://`/`http://`/no PG SSL mode. | `infra/docker-compose.yml:16-374`, `infra/postgres/init/01-init-dbs.sql`, `bff/web/src/lib/redis.ts`, service `config.py` files |
| **M-02** | A05 / API8 | RabbitMQ UI (`15672`), MinIO API/Console (`9000`/`9001`), and unauthenticated Temporal UI (`8233`) bind to `0.0.0.0`; data/admin tier (`postgres`, `rabbitmq`, `minio`, `temporal-ui`, `jaeger`) shares `edge_net` with `gateway`/`web-spa`. | `infra/docker-compose.yml:40,48,55,74-75,83,119-120,435` |
| **M-03** | A02 / A05 | Edge Nginx listens on plaintext HTTP `:80` (no TLS redirect/HSTS), missing CSP/`Permissions-Policy`/`server_tokens off; `/healthz` `add_header` drops server-level security headers; `COOKIE_SECURE` defaults to `"false"`. | `infra/nginx/nginx.conf:7-59`, `bff/web/src/config.ts:5` |
| **M-04** | A01 / A05 | `ENABLE_INFORMATION_BARRIERS` defaults to `"false"` (fail-open for MNPI walls) in compose, `.env.example`, and `org-entitlement-service/app/config.py:17`. | `org-entitlement-service/app/config.py:17`, `pdp.py:142,230,415` |
| **M-05** | A01 / API1 / API5 | Only 2 BFF routes call `requirePermission()` (defense-in-depth missing on admin/audit/format routes); `customer`/`product` `/lookup` routes lack PDP checks & CRUD ignores `sensitivity_tier`/`barrier_tags`; `GET /v1/users` & `GET /v1/teams` lack `_require_admin(ctx)`; `audit-service` ignores barriers/PII masking and labels failures `SUCCESS`. | `bff/web/src/routes/org.ts:154,162`, `customer-service/app/routers/*`, `product-service/app/routers/products.py`, `org-entitlement-service/app/routers/admin.py:62,131`, `audit-service/app/services/audit.py:112,141` |
| **M-06** | A01 / A04 / API3 | `list_requests` & `patch_request` skip `masked_fields` and barrier/sensitivity filtering; `request.case.created.v1` strips only `agent_account_number` instead of allowlisting non-PII routing keys; `add_link` does not authorize `targetRequestId`. | `request-service/app/services/requests.py:95-110,155,295,361,632-644` |
| **M-07** | A04 / A07 | SSE session missing `tenantId` falls back to `DEFAULT_TENANT_ID`; open SSE streams aren't terminated on logout/expiry and lack connection caps; JWT refresh has parallel-call race, drops rotated `refresh_token`, and omits `client_secret`; logout skips CSRF and IdP revocation. | `bff/web/src/routes/notifications.ts:8-57`, `lib/session.ts:17-32`, `routes/auth.ts:57-62` |
| **M-08** | A04 / API4 | Rate limiting exists only on `public-upload`, trusts spoofable `x-real-ip` unconditionally (no `trustProxy`), uses non-atomic `INCR`+`EXPIRE`, and lacks edge Nginx `limit_req`/`limit_conn`. No BFF JSON schemas or query-param allowlists (`new URLSearchParams(req.query)`). | `bff/web/src/lib/http.ts:73-86`, `server.ts:24`, `routes/*.ts` |
| **M-09** | A02 / A05 / A07 | Ephemeral in-memory RS256 signing key with static `kid` (`srt-dev-key-1`); unthrottled JWKS `force=True` refetch on unknown `kid` (DoS amplification); `str(exc)` leaked in `ProblemError`, `/health/ready`, and OTLP spans; unvalidated `APP_ENV="local"` default. | `identity-auth-service/app/keys.py:16-22`, `srt_common/auth.py:49-93`, `health.py:27,111`, `errors.py:72,104-135` |
| **M-10** | A04 / A08 | EICAR-only AV stub, fail-open prescan exception catch, weak `TEXT`/`ZIP`/`OLE2` validation (no OOXML/macro checks); unknown `documentType` falls back to `PUBLIC_INTERNAL`; empty `checklistResults` passes; `legal_hold` allows downgrading classification/releasing hold with same permission; active web MIME types not blocked. | `document-service/app/scanner.py:49-57,168-176`, `services/document_types.py:77,108,263`, `documents.py:394,448-524`, `file_formats.py:108` |
| **M-11** | A04 / A01 | Catalog authoring lacks Maker-Checker (`bootstrapStarter` self-publishes) and `status='DRAFT'`/`If-Match` publish guards; `evaluate_routing` returns hardcoded default-tenant seed UUIDs when no rule matches. | `catalog-config-service/app/services/form_schemas.py`, `workflow_templates.py`, `request_types.py`, `routing.py:21,170-183` |
| **M-12** | A04 | Missing optimistic locking (`If-Match` / `row_version` / `status` checks) across claim/reassign/accept/transition/task/customer/product/routing updates; unhandled `int(if_match)` `ValueError`; idempotency keys lack body SHA-256 fingerprint and store unmasked responses. | `request-service/app/routers/requests.py:70`, `services/requests.py:165-177,305-315`, `workflow-task-service/app/services/tasks.py`, `customer`/`product` services |
| **M-13** | A05 / A08 | Temporal connects without mTLS/auth, signals lack schema/transition checks, `event_bridge` omits `client_secret`, DB commits happen before signaling (no outbox), `tasks.py:60` uses legacy `sr-{request_id}` fallback, ad-hoc tasks aren't signaled to Temporal. | `workflow-task-service/app/temporal_runtime.py:290`, `workflows.py:61-94`, `tasks.py:60,150-242`, `event_bridge.py:24-39` |
| **M-14** | A03 / A04 / A10 | Unvalidated `masterDeepLink` URI scheme in `customer-service`; self-assertable `callbackVerified`/`authorizedSignatory`; unvalidated `window.open`/`href`/`fetch` URLs in SPA (`App.tsx:473,592,1002`, `ClientUploadPage.tsx:57`); missing BFF security event logging & Pino `redact`. | `customer-service/app/schemas.py:15,51-57`, `frontend/web/src/App.tsx`, `bff/web/src/server.ts:24` |
| **M-15** | A06 / A08 / A05 | Dockerfiles bypass `package-lock.json` (`npm install`); unpinned `:latest` `pgsty/silo`/`mc` and no `@sha256:` digests; `frontend/web/Dockerfile` runs Nginx as root; no Compose `cap_drop`/`no-new-privileges`/`read_only`/resource limits; `.github/workflows/ci.yml` lacks `permissions: contents: read`, SHA-pinned actions, and `pip-audit`/Trivy; floating `tzdata>=2024.2` & no Python `--require-hashes` lockfiles. | `bff/web/Dockerfile`, `frontend/web/Dockerfile`, `infra/docker-compose.yml`, `.github/workflows/ci.yml`, `services/*/requirements.txt` |

*(Plus `pdp.py` medium gaps: `compute_query_scope` ignores `permission`/`delegation`/LE restrictions/sensitivity tiers; `run_batch_check` omits denial audit events & silently truncates `[:100]`; `check_target_queue_compatibility` fails open on unknown `sensitivityTier`.)*

---

## 5. Low / Informational Highlights

- **Non-constant-time CSRF check** (`bff/web/src/lib/session.ts:48`) → use `crypto.timingSafeEqual`.
- **Orphaned Redis session on re-login & no absolute session TTL** (`bff/web/src/routes/auth.ts:34-44`).
- **Unvalidated `sid`, `x-correlation-id`, `Idempotency-Key`, `If-Match`, path UUIDs, and `limit` `ge=1` bounds** across BFF & Python routers.
- **Unauthenticated `/metrics`** (properly unexposed in Nginx, still reachable across `internal_net`/`edge_net`) + `\r` escaping in `esc()`.
- **Unescaped `ILIKE` wildcards (`%`, `_`)** and missing `max_length` on search queries.
- **Missing `fetch()` timeouts / response size caps** in `bff/web/src/lib/http.ts:56`.
- **Global `sr_number_seq` / `task_number_seq`** expose cross-tenant request volume; hardcoded year `2026`.
- **Broad `except ProblemError`** in `list_comments` swallows PDP `503`s; `pdp_client.check_target_queue` lacks `httpx.HTTPError` catch.
- **Outbox relay reconnect bug** in `services/_common/srt_common/events.py:224-225` (indented inside `except asyncio.TimeoutError:`).
- **Runtime DB ownership / `AUTO_RUN_MIGRATIONS=true`** (split migrator owner role from DML-only runtime roles so `audit_db` `REVOKE` isn't reliant solely on triggers).
- **Silent error swallowing** on Redis PDP cache invalidation (`org-entitlement-service/app/db.py`), startup DB bootstrap (`identity-auth-service/app/main.py`), and S3 orphan cleanup (`document-service/app/services/documents.py`).
- **Frontend polish:** `encodeURIComponent` on client paths, `try/catch` around `decodeURIComponent`/`JSON.parse`, `rel="noopener noreferrer"` at `App.tsx:1002`, and remove unused `BFF_SESSION_SECRET` from `.env.example`.

---

## 6. Verified Strong Controls

- **Fail-closed PostgreSQL RLS (`0004_enable_rls.py`):** `ENABLE` + `FORCE ROW LEVEL SECURITY` across 41 tables in 9 tenant DBs with transaction-local `NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`; verified live and in CI.
- **Zero SQL injection across all 10 services:** Parameterized queries throughout (no unsafe string concatenation of user input into SQL or dynamic `ORDER BY`).
- **Zero classic DOM-XSS / code-exec sinks in React:** No `dangerouslySetInnerHTML`, `innerHTML`, `eval()`, `new Function()`, or `postMessage`; declarative AST evaluation (`ast_eval.py` / `astEval.ts`).
- **Sound browser token storage:** No `localStorage`/`sessionStorage`/`document.cookie`; opaque 192-bit CSPRNG `HttpOnly`, `SameSite=Strict` session cookie + in-memory CSRF token; session ID regenerated on login.
- **Header integrity at BFF:** `downstream()` overwrites `Authorization` and `X-Tenant-Id` after spreading caller headers.
- **Strong JWT algorithm pinning & CSPRNG:** `algorithms=["RS256"]`, required standard claims, `secrets.token_urlsafe(32)`, `secrets.compare_digest` for PKCE S256.
- **Safe S3 keys & downloads:** `{tenant_id}/{document_id}/v{version}/{sanitized_name}` prevents path traversal; `ResponseContentDisposition: attachment` strips control chars/quotes/slashes.
- **Append-only audit triggers & tenant-scoped uniqueness:** `trg_audit_no_update_delete` / `trg_audit_no_truncate` and `UNIQUE (tenant_id, partition_month, sequence_no)`.
- **Container & edge baseline:** All 10 Python Dockerfiles run as `USER 10001:10001`; `bff-web` runs as `USER node`; `internal_net` is `internal: true`; `/metrics` & `/health/*` are not proxied by Nginx; Prometheus metric cardinality uses route templates.

---

## 7. OWASP Top 10 (2021) & API Top 10 (2023) Mapping

| Category | Key SRT Findings |
| --- | --- |
| **A01 / API1 / API5 — Broken Access Control / BOLA / BFLA** | C-04, C-05, C-06, C-07, H-03, H-04, H-05, H-06, H-09, H-10, M-04, M-05, M-06 |
| **A02 — Cryptographic Failures** | C-01, H-08, M-01, M-03, M-09 |
| **A03 — Injection** | H-01, H-13, M-14, L (unencoded paths, `ILIKE` wildcards) |
| **A04 / API3 / API4 / API6 — Insecure Design / BOPLA / Resource Limits** | C-03, C-05, H-06, H-07, H-11, H-12, H-13, M-06, M-07, M-08, M-10, M-11, M-12 |
| **A05 / API8 — Security Misconfiguration** | C-04, M-01, M-02, M-03, M-04, M-09, M-13, M-15 |
| **A06 — Vulnerable & Outdated Components** | M-15 (unhashed Python lockfiles, floating `tzdata`, missing `pip-audit`/Trivy) |
| **A07 / API2 — Auth & Session Failures** | C-01, C-02, C-03, H-02, H-08, H-09, M-07 |
| **A08 — Software & Data Integrity Failures** | H-12, H-13, M-10, M-13, M-15 |
| **A09 — Logging & Monitoring Failures** | H-02, H-12, M-05, M-09, M-14 (missing BFF security logs & Pino `redact`) |
| **A10 / API7 — SSRF** | H-01 (same-origin BFF path traversal); external SSRF mitigated today (no arbitrary URL fetches; verify in Phase 2 `refdata-integration-service`) |

---

## 8. Recommended Phased Remediation Plan

### Phase A — Immediate High-Impact Fixes (Small Diffs, Close Criticals & Token Leaks)
1. **Fix `C-05` & `H-06` (`workflow-task-service`):** Block `complete_task` on `FOUR_EYES_APPROVAL`, enforce `"approve"`-only in `ServiceRequestWorkflow.run`, include `completed_on_behalf_of` in `maker_ids`, and enforce `status`/`task_type` checks.
2. **Fix `C-07` (`document-service` + `pdp.py`):** Replace `{"type": "CATALOG"}` with real `DOCUMENT` descriptors, add `pdp.check`/`query_scope` to read routes, extend SoD to `document:file:verify`/`reject`.
3. **Fix `H-03` & `H-04` (`workflow-task-service` & `notification-service`):** Add `pdp.check` on `GET /v1/workflows/by-request/{id}`; scope notifications to `recipient_user_id`.
4. **Fix `H-02` (Telemetry token leak):** Emit `route_path` / `route` instead of raw `url.path` in [errors.py](file:///c:/Gemini/SRT/services/_common/srt_common/errors.py#L93) and [telemetry.ts](file:///c:/Gemini/SRT/bff/web/src/lib/telemetry.ts#L346).
5. **Fix `C-03`, `C-04`, & `H-01` (`bff-web`):** Strict CORS allowlist, gate dev-persona routes behind `ENABLE_DEV_AUTH=true && APP_ENV=local`, encode path params & remove wildcard `/file-formats/*`.
6. **Fix `C-06` & `H-11` (`org-entitlement-service` & `document-service`):** Scope admin user updates to `tenant_memberships`; atomic `used_count < max_files RETURNING` on `complete_public_upload`; fix `events.py:224-225` relay bug.

### Phase B — Before Shared Staging / UAT
- **Fix `C-01`, `C-02`, `H-08`, `H-09`:** Authenticate `client_credentials` & `token-exchange`, remove `["*"]` wildcard, fail closed on missing `srt_tenant_id`, validate `X-Act-As-Delegator` / bind via `act` claim, rotate refresh tokens in Redis/DB, gate `/oauth/authorize` and bind `redirect_uri`.
- **Fix `H-05`, `H-07`, `H-10`, `H-12`, `H-13`:** Propagate `barrier_tags`/`sensitivity_tier` across tasks/events; close `DRAFT -> SUBMITTED` & `formSchemaVersionId` bypasses; org-admin FK & permission-subset containment; complete `audit_events` hash fields & UTC canonicalization; `re2` + AST depth cap; signed/authenticated RMQ envelopes + reject missing `srttenantid`.
- **Infra hardening:** Bind `15672`/`9000`/`9001`/`8233` to `127.0.0.1`, remove data/admin stores from `edge_net`, switch Dockerfiles to `npm ci` + non-root `web-spa`, add `permissions: contents: read` & SHA-pinned actions/images to CI, add `pip-audit`/Trivy.

### Phase C — Before Regulated Production Go-Live
- Corporate OIDC/SSO + KMS/Vault signing keys (no ephemeral RS256 key, no hardcoded secrets), TLS everywhere (`https://`, `amqps://`, `rediss://`, PG `verify-full`, Temporal mTLS + authorizer), `COOKIE_SECURE=true` default, `ENABLE_INFORMATION_BARRIERS=true` default, Redis auth + encrypted sessions, real AV engine (ClamAV/cloud scanner), hashed Python lockfiles, split DB migrator vs DML-only runtime roles, Nginx CSP/HSTS/rate limits, Pino `redact` + structured security event logging, and external WORM/SIEM anchoring for `audit_events` chain tips.
