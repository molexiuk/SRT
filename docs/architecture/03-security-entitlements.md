# 03 — Security, Identity, Entitlements & Information Barriers

## 1. Security Architecture Layers (Zero-Trust, Defense-in-Depth)

Every single API call — whether from a user in `web-spa` or an internal service — passes through **five independent enforcement layers**:

```mermaid
flowchart LR
    U["Browser<br/>(web-spa)"] -->|"1. TLS 1.3 + HttpOnly<br/>SameSite=Strict Cookie + CSRF"| GW["API Gateway<br/>(Rate Limit · WAF · Headers)"]
    GW -->|"2. Session → OBO JWT<br/>(≤5 min TTL, audience-scoped)"| BFF["bff-web"]
    BFF -->|"3. mTLS + Bearer JWT<br/>+ Trace/Correlation/Idem"| SVC["Domain Microservice<br/>(PEP Middleware)"]
    SVC -->|"4. Authz Check / Query Scope<br/>(RBAC+ABAC+Org+Barrier)"| PDP["org-entitlement-service<br/>(PDP + Redis Cache)"]
    SVC -->|"5. SQL Scope Predicates<br/>+ Postgres RLS + Maker≠Checker"| DB[("Service Postgres DB")]
```

1. **Edge & Transport:** TLS 1.3 externally, mTLS internally (Istio/Linkerd in prod; isolated Docker bridge network in dev), strict CORS, CSRF double-submit / SameSite=Strict cookies on `bff-web`, WAF/rate limiting.
2. **Authentication (Token Exchange / BFF Pattern):** Browser **never** receives raw access or refresh tokens in `localStorage`/`sessionStorage`. `bff-web` terminates OAuth2 Authorization Code + PKCE, holds refresh tokens in Redis (encrypted at rest), and mints/exchanges short-lived (`≤ 5 min`) signed JWTs scoped to the caller + downstream audience.
3. **Service-Layer PEP Middleware:** Every Python microservice independently validates JWT signature (via cached JWKS), `iss`, `aud`, `exp`, `nbf`, `token_use` (`user` vs `service`), `client_id`, and `srt_tenant_id` (checking `X-Tenant-Id` against `tenant_memberships` / `srt_tenant_ids`). It never trusts unsigned `X-User-Id` headers.
4. **Fine-Grained Standalone PDP (`org-entitlement-service`):** Evaluates Role + Permission + Org Scope + Product/Entity/Desk Scope + Active Delegation + Information Barriers (explicit DENY overrides) + Sensitivity Tier. Enforces `entitlement:org:manage` / self-inspection / `is_service_principal` directly on `/v1/users/{id}/profile` and `/v1/authz/*` (no reliance on `bff-web` edge guards).
5. **Data-Layer Enforcement:** Collection queries inject SQL predicates returned by `POST /v1/authz/query-scope` (always including `tenant_id`). All **58 tenant-owned tables** across 9 PostgreSQL databases enforce **fail-closed `ENABLE` + `FORCE ROW LEVEL SECURITY`** keyed on transaction-local `app.current_tenant_id` via `srt_common.rls.tenant_session()`, alongside Maker-Checker `CHECK` constraints (`task_approvals`) and the `prevent_audit_mutation()` trigger on `audit_events`.
6. **Runtime & Messaging Hardening:** Containers run non-root with `cap_drop: [ALL]`, `no-new-privileges`, `read_only: true`, and `/tmp` tmpfs. CloudEvents carry HMAC-SHA256 signatures (`srtsig`/`srtsigkid`, `EVENTS_SIGNING_REQUIRED=true`) verified fail-closed alongside AMQP header `srt_tenant_id` equality. Unauthenticated client uploads use `X-Upload-Token` via isolated `bff-public-intake` (`public_intake_net`), Nginx URI redaction, `limit_req`/`limit_conn`, and magic-byte MIME validation with fail-closed `SCAN_FAILED` quarantine.

---

## 2. Swappable Identity Provider (`identity-auth-service`)

### Dev / Local Setup (Pre-Seeded Personas)
`identity-auth-service` implements standard OIDC/OAuth2 endpoints:
- `GET /.well-known/openid-configuration`
- `GET /oauth/authorize` (PKCE S256)
- `POST /oauth/token` (`authorization_code`, `refresh_token`, internal `token-exchange` RFC 8693)
- `GET /oauth/jwks.json` (RS256 public keys with `kid` rotation)
- `GET /oauth/userinfo`
- `POST /dev/personas/login` *(strictly disabled and unregistered unless `APP_ENV in {"local","dev"}`)*

### Pre-Seeded CIB / Capital Markets Personas (for Blueprint & Future MVP)
| Persona ID | Role / Title | Org Placement | Key Scopes / Barriers |
| --- | --- | --- | --- |
| `fo_rates_trader` | Front Office — Rates Trader | `GLOBAL / EMEA / GB / MARKETS / RATES_DESK` | Submit requests, view own/desk requests, **public-side** |
| `fo_ib_banker` | Front Office — IB M&A Director | `GLOBAL / EMEA / GB / IB / MA_ENERGY` | Submit IB requests, **cleared: `BARRIER:PRIVATE_SIDE_IB`**, `DEAL_ALPHA` |
| `mo_trade_support` | Middle Office — Trade Support | `GLOBAL / EMEA / GB / MO_OPS / FI_TRADE_SUPPORT` | Triage, claim, reassign, view EMEA Fixed Income & Rates |
| `bo_ssi_maker` | Back Office — SSI Specialist (Maker) | `GLOBAL / EMEA / GB / BO_OPS / SSI_STATIC_DATA` | Work SSI queue, request client docs, mark verified (maker) |
| `bo_ssi_checker` | Back Office — SSI VP (Checker) | `GLOBAL / EMEA / GB / BO_OPS / SSI_STATIC_DATA` | Four-eyes approve/verify SSI updates (cannot approve own maker step) |
| `bo_clearing_ops` | Back Office — Clearing Break Ops | `GLOBAL / AMER / US / BO_OPS / CCP_CLEARING` | Work US CCP Clearing queue, view US Equities/Derivatives |
| `bo_kyc_analyst` | Back Office — Client Doc / KYC Ops | `GLOBAL / EMEA / GB / BO_OPS / KYC_DOCS` | Verify PII/KYC docs (`PII_SENSITIVE` clearance) |
| `team_lead_em_ops` | Operations Manager | `GLOBAL / EMEA / GB / BO_OPS` | Descendant visibility (non-barrier), SLA override, queue rebalance |
| `catalog_admin` | Platform Catalog Admin | `GLOBAL / CORP / PLATFORM_CFG` | Author & publish dynamic forms/workflows (**no payload read** on restricted requests) |
| `compliance_auditor` | Compliance / Audit Read-Only | `GLOBAL / CORP / COMPLIANCE` | Read-only audit trail + surveillance (`audit:read`, barrier break-glass with ticket) |

### JWT Claim Contract (Canonical — Implemented)
```json
{
  "iss": "http://identity-auth-service:8101",
  "aud": "srt-platform",
  "sub": "sub_bo_ssi_checker",
  "srt_user_id": "40000000-0000-4000-8000-000000000004",
  "srt_tenant_id": "00000000-0000-4000-9000-000000000001",
  "srt_tenant_ids": ["00000000-0000-4000-9000-000000000001"],
  "token_use": "user",
  "client_id": "bff-web",
  "jti": "tok_01J9X7C9M3",
  "iat": 1798462800,
  "exp": 1798463100,
  "email": "elena.rostova@bank.example",
  "name": "Elena Rostova (BO SSI VP Checker)",
  "employee_id": "EMP-10004",
  "idp_groups": ["SRT_BO_SSI", "SRT_CHECKER", "REGION_EMEA"],
  "amr": ["pwd"],
  "act": { "sub": "bff-web" }
}
```
> Service-to-service `client_credentials` tokens set `"token_use": "service"` and `"idp_groups": ["SRT_INTERNAL_SERVICE"]`. Confidential client secrets are authenticated via HTTP Basic auth (including dedicated clients `bff-web`, `org-entitlement-admin`, `document-admin`, and `workflow-task-service`). Dev persona login (`ENABLE_DEV_AUTH=true`) refuses startup whenever `APP_ENV != "local"`.
> Notice: Fine-grained team memberships, permissions, product scopes, and Information Barriers are **NOT** stuffed into JWTs (avoids stale tokens, cookie bloat across 40+ groups, and delayed revocation). They live in `org-entitlement-service` and update instantaneously via event-driven cache invalidation.

### Enterprise Swap-Out Path
Replace `identity-auth-service` with **Microsoft Entra ID**, **Okta**, **PingFederate**, or **Keycloak** by changing:
- `OIDC_ISSUER`
- `OIDC_JWKS_URL`
- `OIDC_AUTHORIZE_URL` / `OIDC_TOKEN_URL`
- `OIDC_CLAIM_MAP` (mapping enterprise `oid` / `preferred_username` / `groups` → canonical `sub` / `email` / `idp_groups`)

---

## 3. Entitlement Model: RBAC + ABAC + Org-ReBAC + Explicit Deny Barriers

> **Phased Rollout:** In Phase 1, `ENABLE_INFORMATION_BARRIERS=false` by default — authorization enforces Org/Team/Queue/Legal-Entity/Product scopes, `PII_SENSITIVE` masking, and Maker-Checker SoD (`maker != checker`). All `barrier_tags[]` columns, PDP precedence hooks, and RLS policy seams remain present so full MNPI / Chinese Wall controls activate cleanly in Phase 2 without breaking contracts.

### Evaluation Precedence (Strict Deterministic Order)
1. **System Kill-Switch / Inactive User** → `DENY`
2. **Explicit DENY — Information Barrier (Chinese Wall):** If resource carries any `barrier_tag` and actor does **not** hold an active clearance/wall-crossing grant for every tag → `DENY` (`ERR_BARRIER_RESTRICTED`). *Even org managers and platform admins fail this check.*
3. **Explicit DENY — Sensitivity Tier:** If resource/document/field requires `RESTRICTED_MNPI` or `PII_SENSITIVE` and actor lacks that clearance attribute → `DENY` (or field masked on read).
4. **Explicit DENY — Segregation of Duties (Maker-Checker / Four-Eyes):** On `task:approve` or `document:verify_final`, if `actor.user_id == target.maker_user_id` (including via active delegation!) → `DENY` (`ERR_SOD_VIOLATION`).
5. **Contextual ALLOW — Role + Permission + Scope:** Actor (or active delegator) must hold a role granting `<resource>:<action>` **AND** match **at least one** visibility rule:
   - `REQUESTER`: `actor.user_id == request.requester_user_id` (submitter always sees status + public comments of own non-suppressed request, **excluding internal ops notes**).
   - `ASSIGNEE`: `actor.user_id == request.assignee_user_id` or assigned task owner.
   - `QUEUE_MEMBER`: `request.owner_queue_id IN actor.member_queue_ids`.
   - `TEAM_MEMBER`: `request.owner_team_id IN actor.member_team_ids`.
   - `ORG_DESCENDANT`: `request.owner_org_id` is a descendant of an org node where actor has `scope_level = SUBTREE` (e.g., Head of EMEA Ops).
   - `WATCHER_SHARED`: Explicitly shared/CC'd user or team (only if barriers permit).
   - `PRODUCT_AND_ENTITY_MATCH`: Scoped by `legal_entity_ids`, `regions`, `asset_classes` / `product_codes`.
6. **Default** → `DENY` (fail-closed).

### Permission Naming Convention (`<domain>:<resource>:<action>`)
- `request:case:create`, `request:case:read`, `request:case:update`, `request:case:submit`, `request:case:cancel`, `request:case:reassign_internal`, `request:case:reassign_cross_team`, `request:case:comment_public`, `request:case:comment_internal`, `request:case:share`, `request:case:override_sla`
- `workflow:task:read`, `workflow:task:claim`, `workflow:task:complete`, `workflow:task:approve`, `workflow:task:reject`, `workflow:task:reassign`, `workflow:task:add_adhoc`
- `document:file:upload`, `document:file:download`, `document:file:verify`, `document:file:reject`, `document:file:delete_draft`, `document:file:place_hold`, `document:file:read_restricted`
- `catalog:config:read`, `catalog:config:author`, `catalog:config:review`, `catalog:config:publish`, `catalog:routing:manage`
- `entitlement:org:manage`, `entitlement:role:assign`, `entitlement:barrier:grant`, `entitlement:delegation:create`
- `audit:log:read`, `audit:log:export`, `audit:break_glass:request`

### Field-Level Authorization & Visibility Tiers
Dynamic form schemas annotate sensitive fields with `access`:
```json
{
  "key": "bank_account_iban",
  "type": "text",
  "classification": "PII_SENSITIVE",
  "readPermissions": ["request:field:read_bank_details"],
  "writePermissions": ["request:field:write_bank_details"],
  "maskPattern": "**** **** **** **** {last4}",
  "internalOnly": false
}
```
- **Internal-only fields/comments** (`visibility: "INTERNAL_OPS"`): Stripped server-side in `request-service` (never sent to `bff-web` or `web-spa`) when caller is Front Office / requester without `request:case:read_internal`.
- **Masked fields**: Returned masked (e.g., `****1234`) when user has case read access but lacks sensitive field permission; audit event emitted if unmasked value is accessed.

### Delegation (Out-of-Office / Desk Cover)
- Users may grant **time-boxed** delegation (`delegator_id` → `delegate_id`, `valid_from`, `valid_to`, optional `scope_queue_ids`, `max_approval_tier`).
- **Hard Guardrail:** Delegations **cannot** elevate Information Barrier clearances and **cannot** bypass Maker-Checker (`maker_user_id != actor_user_id AND maker_user_id != delegator_id`).
- Both `actor_user_id` (actual human clicking) and `on_behalf_of_user_id` (delegator) are recorded in the audit trail.

### Break-Glass & Compliance Access
- Compliance officers requesting access to a restricted barrier case submit a justified break-glass grant tied to an investigation ticket ID (`max 4 hours`, dual-approved by Control Room / Compliance Lead, immutable audit alert emitted immediately).

---

## 4. PDP Caching, Performance & Fail-Closed Behavior

| Layer | TTL | Invalidation Mechanism | Behavior on Outage |
| --- | --- | --- | --- |
| Redis L2 (implemented in `org-entitlement-service`) | `5 min` (`300 s`) | RabbitMQ consumer `q.entitlement.invalidation.v1` bound to `entitlement.{policy,membership,barrier}.#` evicts tenant-prefixed keys (`srt:ent:{tenant_id}:u:{user_id}`) | Fall through to Postgres; PDP HTTP failure fails closed (`503`) |
| Barrier revocation fast-path *(Phase 2)* | Immediate | `entitlement.barrier.revoked.v1` triggers synchronous Redis delete + per-tenant `policy_epoch` bump in `tenant_memberships` | **Fail-closed (`503` / `403`)** |

> **Epoch Pattern:** `entitlement_db` keeps a monotonic `policy_epoch` per user (and global epoch). Redis caches include the epoch; revoking a barrier or offboarding a user increments the user's epoch immediately and publishes a fan-out event so stale L1 entries expire in `< 1 s`.

---

## 5. Preventing Common Enterprise Auth Pitfalls

- **IDOR / BOLA:** Every `/requests/{id}`, `/tasks/{id}`, `/documents/{id}` endpoint checks authorization against the loaded resource's **actual** `owner_org_id`, `owner_queue_id`, `barrier_tags`, and `sensitivity_tier` before returning `200` (returning `404` or uniform `403` based on resource class so barrier existence isn't leaked via enumeration!).
  - *Anti-enumeration rule:* For `RESTRICTED_MNPI` items, unauthorized users receive `404 Not Found` (`ERR_RESOURCE_NOT_FOUND`), never `"Access denied — Deal Alpha is restricted"`, and the denial is silently written to `audit-service`.
- **Mass Assignment:** Pydantic v2 schemas reject unknown fields (`extra="forbid"`) and separate create/update/transition DTOs; users can never patch `status`, `owner_queue_id`, `barrier_tags`, or `maker_user_id` via generic update endpoints.
- **Pre-Signed URL Leakage:** Object storage URLs expire in `60 s` (download) / `300 s` (upload), bind `Content-Type` + max `Content-Length` + SHA-256 expectation, and are **only** minted after entitlement + AV-clean check passes.
- **Audit Injection / Log Leakage:** Sensitive fields tagged `PII_SENSITIVE` or `RESTRICTED_MNPI` are redacted in structured application logs and stored in audit diffs as field-name + hash/redacted marker unless compliance-encrypted storage is configured.
