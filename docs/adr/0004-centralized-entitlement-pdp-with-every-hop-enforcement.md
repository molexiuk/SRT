# 04 — Centralized Entitlement PDP with Every-Hop Enforcement

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
Security and entitlements must be layered into **all API calls** across 5,000–6,000 users in diverse CIB and Capital Markets teams. Relying solely on frontend route hiding or API gateway RBAC cannot enforce fine-grained row-level org visibility, product restrictions, maker-checker rules, or Information Barriers.

## Decision
Establish `org-entitlement-service` as the **Policy Decision Point (PDP)** and implement a lightweight Policy Enforcement Point (PEP) middleware in every microservice (plus the BFF for UX hints).
- Every microservice validates the caller JWT (signature, issuer, audience, expiry) and calls the PDP (backed by short-TTL Redis cache invalidated on entitlement events) before executing any mutation or single-resource read.
- For collection/list endpoints, services call `POST /v1/authz/query-scope` to obtain structured filter predicates (`legal_entity_ids`, `desk_ids`, `team_ids`, `product_codes`, `queue_ids`, `denied_barriers`) and compile them directly into SQL `WHERE` clauses — **never** fetching unfiltered rows to filter in application code.
- Default behavior is **fail-closed (deny)** when PDP is unreachable or cache entry is missing/expired.

## Rationale
- Single source of truth for complex banking entitlements prevents policy drift across 8+ microservices.
- Eliminates pagination leakage and total-count disclosure caused by post-fetch filtering.
- Allows future swap of PDP rule evaluation internals to OPA/Rego or an enterprise bank entitlement platform without touching domain services.

## Consequences
- **Positive:** Consistent auditable authorization across every endpoint; zero privilege-escalation paths if BFF is bypassed internally.
- **Negative / Mitigations:** PDP is on the critical path. Mitigated with HA replicas, multi-tier caching (tiny 30s local L1 + 5m Redis L2 with event invalidation on policy/membership changes), batch-check endpoints, and circuit-broken fail-closed alerts.

## Implementation Update (2026-12-29)
- `org-entitlement-service` now enforces standalone caller guards (`entitlement:org:manage`, self-inspection, or `is_service_principal`) directly on `/v1/users/{id}/profile` and `/v1/authz/*` instead of relying on `bff-web`.
- Redis L2 caching (`srt:ent:{tenant_id}:u:{user_id}`, `300 s` TTL) is live with RabbitMQ invalidation (`q.entitlement.invalidation.v1`). Administration is packaged as a standalone vertical slice (`services/org-entitlement-service/{bff,frontend,docker-compose.yml}`).
