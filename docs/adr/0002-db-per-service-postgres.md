# 02 — Database-per-Service Isolation on PostgreSQL

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
Microservices must scale independently across teams, remain swappable over time, and prevent tight schema coupling while supporting relational integrity, JSONB dynamic request payloads, and transactional outbox reliability.

## Decision
Every microservice owns an **isolated logical PostgreSQL 16 database** with a dedicated database user/role having **zero grants** to any other service's database. Locally (and in small dev environments) these share one PostgreSQL server container; in staging/production, high-load or regulated databases (`request_db`, `audit_db`, `entitlement_db`) can be split onto dedicated PostgreSQL clusters purely by changing connection strings.

## Rationale
- Prevents accidental cross-service SQL joins, hidden schema dependencies, and coordinated deployment lockstep.
- PostgreSQL 16 natively handles strict relational invariants (FKs, maker-checker `CHECK` constraints, Row-Level Security), high-speed indexed `JSONB` for dynamic product payloads, range partitioning (requests & audit logs), and transactional outbox tables inside a single ACID commit.
- `audit_db` can enforce append-only grants (`INSERT`/`SELECT` only, no `UPDATE`/`DELETE`) at the DB engine level.

## Consequences
- **Positive:** True deploy/swap autonomy; clean blast-radius containment; flexible physical topology.
- **Negative / Mitigations:** No cross-service JOINs for search or reporting. Mitigated by (a) promoted denormalized summary fields updated via events, (b) BFF parallel fan-out + batch lookups, and (c) a future read-model/OpenSearch projection fed by RabbitMQ events for global cross-case analytics.

## Implementation Update (2026-12-29)
- Locally `infra/docker-compose.yml` now runs **11 dedicated PostgreSQL 16 containers** (`127.0.0.1:5433`–`5443`: 10 service DBs + `postgres-temporal`) rather than one shared server container.
- All 10 service DBs are managed by **Alembic** (`db/migrations/versions/`); **58 tables across 9 tenant DBs** enforce fail-closed `ENABLE` + `FORCE ROW LEVEL SECURITY` via `srt_common.rls.tenant_session()`; `audit_events` blocks `UPDATE`/`DELETE`/`TRUNCATE` via both privilege revocation and the `prevent_audit_mutation()` trigger.
