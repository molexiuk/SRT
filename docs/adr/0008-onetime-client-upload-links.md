# 0008 — Secure One-Time Client Upload Links

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
External CIB and Capital Markets clients frequently need to supply supporting documents (e.g., signed SSI confirmation letters, authorized signatory mandates, clearing allocation files) without onboarding onto a full authenticated external client portal. Middle Office teams may also upload documents directly on the client's behalf, and a separate email-to-case ingestion flow may be integrated in a future phase.

## Decision
Support **two active document intake paths in Phase 1** (plus a documented future slot for email-to-case):
1. **Authenticated Internal Upload (FO/MO/BO):** Via `bff-web` → `document-service` pre-signed PUT URL.
2. **Secure One-Time Client Upload Link (No Client Login Required):**
   - An entitled MO/BO user (or automated workflow step) generates a capability link via `POST /v1/documents/upload-links` scoped strictly to `(request_id, task_id, allowed_document_types[], max_files, expires_at)`.
   - Raw 256-bit cryptographically random token (`base64url`, 43+ chars) is returned **once** on creation (and sent via notification template). **Only its SHA-256 hash (`token_hash`) is stored** in `document_db.client_upload_links`.
   - Public upload endpoint (`/api/v1/public-upload/{token}` via edge gateway with strict IP/token rate limiting, separate from authenticated `bff-web` routes — or dedicated route group with zero session cookies) exposes **only** the minimal upload prompt (generic reference number like `SR-2026-004812`, requested document type label, max size, allowed MIME types) — **never** internal notes, counterparty trades, team names, or other uploaded documents.
   - Upload streams directly to S3/MinIO via a short-lived (`300s`) pre-signed PUT URL into an isolated quarantine prefix. Completing the upload atomically consumes the link (or increments `used_count` up to `max_files`), triggers AV scanning, notifies the owning MO/BO queue, and signals Temporal (`document_uploaded`) — never automatically marking the doc `VERIFIED`.
   - MO/BO can **revoke** active links anytime. Expired/consumed/revoked tokens uniformly return `410 Gone` / `404 Not Found`.
3. **Future Email-to-Case Slot (Out of Scope Now):** External ingestion adapter can call `document-service` internal APIs or emit intake events without changing core verification/Temporal flows.

## Rationale
- Removes client login friction and avoids building/securing an external identity portal in Phase 1.
- Minimizes blast radius via single-use, capability-scoped, hashed tokens, quarantine-first AV scanning, and zero exposure of case data.

## Consequences
- **Positive:** Fast client turnaround for SSI/KYC/allocation docs; works cleanly alongside MO manual uploads and future email-to-case.
- **Negative / Mitigations:** Bearer-link risk if forwarded accidentally. Mitigated with short TTL (default 72h, configurable down to 1h), single-use consumption (`max_files = 1` default or exact requested doc count), optional client email domain/code confirmation note, rate limiting, full audit logging (IP + user agent hash + timestamp), and mandatory human `DOC_VERIFICATION` before acceptance.

## Implementation Update (2026-12-29)
- Public uploads are now isolated inside **`bff-public-intake`** (`:8090`, zero-runtime-dep `node:http`) on `public_intake_net` reaching `document-service` only, passing tokens via the **`X-Upload-Token` header** (redacted in Nginx logs via `$srt_redacted_uri` and in OTel Collector `transform/redact`).
- Nginx enforces `limit_req` (`10r/s`, burst `20`), `limit_conn` (`10`), and a `64k` body cap. `document-service` uses `{tenant_id}/{document_id}/v{version}/{file_name}` S3 keys (`pgsty/silo`), magic-byte MIME validation, fail-closed `SCAN_FAILED` quarantine, `resource_scope_projections` (zero sync HTTP to `request-service`), and a durable `object_cleanup_queue` deletion sweeper.
