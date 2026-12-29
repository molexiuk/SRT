# 09 — Container Topology, Deployment, Sizing & Operations

## 1. Local Container Topology (Development Reference)

All services run in isolated containers over dedicated Docker bridge networks:
- `edge_net`: Reverse proxy / gateway + `web-spa` static host + `bff-web`.
- `internal_net` (`internal: true`): `bff-web` + all Python microservices + `postgres` + `rabbitmq` + `redis` + `minio` + `clamav`. Domain microservices have **zero published host ports** in production-like mode (only optional debug ports in explicit dev override).

| Container | Image Base | Internal Port | Health Check | Dev Replicas |
| --- | --- | --- | --- | --- |
| `gateway` | `nginx:1.27-alpine` / `envoy` | `80/443` | `/healthz` | 1 |
| `web-spa` | Static built bundle served via `nginx` | `8081` | `/healthz` | 1 |
| `bff-web` | `node:22-alpine` (non-root) | `8080` | `/health/ready` | 1 |
| `identity-auth-service` | `python:3.12-slim` (non-root) | `8101` | `/health/ready` | 1 |
| `org-entitlement-service` | `python:3.12-slim` | `8102` | `/health/ready` | 1 |
| `catalog-config-service` | `python:3.12-slim` | `8103` | `/health/ready` | 1 |
| `request-service` | `python:3.12-slim` | `8104` | `/health/ready` | 1 |
| `workflow-task-service` | `python:3.12-slim` | `8105` | `/health/ready` | 1 |
| `document-service` | `python:3.12-slim` | `8106` | `/health/ready` | 1 |
| `notification-service` | `python:3.12-slim` | `8107` | `/health/ready` | 1 |
| `audit-service` | `python:3.12-slim` | `8108` | `/health/ready` | 1 |
| `postgres` | `postgres:16-alpine` | `5432` | `pg_isready` | 1 (init scripts create 8 service DBs + `temporal_db` + `temporal_visibility_db`) |
| `temporal` | `temporalio/auto-setup:1.26` | `7233` (`8233` UI) | `temporal operator cluster health` | 1 |
| `temporal-ui` | `temporalio/ui` | `8233` | `/healthz` | 1 |
| `rabbitmq` | `rabbitmq:3.13-management-alpine` | `5672` (`15672` mgmt) | `rabbitmq-diagnostics ping` | 1 |
| `redis` | `redis:7-alpine` | `6379` | `redis-cli ping` | 1 |
| `minio` | `minio/minio` | `9000` (`9001` console) | `/minio/health/ready` | 1 |
| `clamav` *(optional profile)* | `clamav/clamav` | `3310` | `clamdcheck` | 0–1 |
| `otel-collector` *(optional)* | `otel/opentelemetry-collector` | `4317/4318` | `/health` | 0–1 |

---

## 2. Production Sizing Estimate (5,000–6,000 Named Users, 1,200–1,800 Peak Concurrent)

Assuming ~200–350 RPS peak read + ~30–60 RPS peak write during market open / T+1 settlement cutoffs (Kubernetes / OpenShift):

| Component | Replicas (HA Min–Max HPA) | CPU / Mem per Pod | Notes |
| --- | --- | --- | --- |
| `api-gateway` (Envoy/Kong) | 3–6 | 0.5 vCPU / 512 Mi | Multi-AZ ingress |
| `bff-web` | 3–8 | 0.5–1 vCPU / 1 Gi | Handles SSE connections (~2k open easily across 3+ pods) |
| `org-entitlement-service` | 3–6 | 0.5–1 vCPU / 1 Gi | Critical-path PDP; multi-AZ + warm Redis |
| `catalog-config-service` | 2–4 | 0.5 vCPU / 512 Mi | Read-mostly; heavy ETag/version caching |
| `request-service` | 3–8 (+ separate outbox worker) | 1 vCPU / 1 Gi | Primary read/write load + PgBouncer |
| `workflow-task-service` | 2–6 (+ separate consumer/outbox) | 0.5–1 vCPU / 1 Gi | Scales queue consumers independently |
| `document-service` | 2–4 | 0.5 vCPU / 512 Mi | Lightweight (blobs go direct to S3!) |
| `notification-service` | 2–4 | 0.5 vCPU / 512 Mi | Async fan-out + SSE pub-sub bridge |
| `audit-service` | 2–4 | 0.5–1 vCPU / 1 Gi | High write bursts during market peaks |
| **PostgreSQL 16 (Managed HA)** | Primary + Sync Standby (+ Read Replica) | 4–8 vCPU / 16–32 Gi (pooler: PgBouncer) | Split `audit_db` onto dedicated cluster in prod for regulatory isolation |
| **RabbitMQ Cluster** | 3 nodes (quorum queues) | 2 vCPU / 4–8 Gi each | Multi-AZ durability |
| **Redis Cluster / Sentinel** | 1 primary + 2 replicas | 1 vCPU / 2–4 Gi | AOF persistence for BFF sessions |
| **Object Storage (S3/Blob)** | Managed multi-AZ | — | Object Lock / Versioning / Lifecycle rules to Glacier |

> Separate **API pods** from **Outbox/Consumer worker pods** (same container image, different entrypoint flag) in prod so heavy batch notifications or event bursts never starve interactive UI HTTP latency.

---

## 3. High Availability, Resilience & Disaster Recovery

- **Zero-Trust Network Policies (K8s):** Default-deny ingress/egress; only `api-gateway` talks to `bff-web`; only `bff-web` & designated services talk to `org-entitlement-service`; only `audit-service` writes `audit_db`.
- **Circuit Breakers & Timeouts:** All sync HTTP calls enforce tight budgets (connect `200 ms`, read `1–2 s` for PDP/catalog, `3 s` for mutations), bounded jittered retry on idempotent `GET`s **only**.
- **Multi-Region Strategy:** Active-Passive DR (same-region multi-AZ HA for `99.9%`; cross-region async DB/S3 replication for regional outage DR, target `RPO ≤ 5 min`, `RTO ≤ 30 min`).
- **Graceful Shutdown:** All FastAPI/Fastify pods handle `SIGTERM` with readiness flip → 15–30s drain of in-flight HTTP/SSE + clean RabbitMQ channel close.

---

## 4. Observability & SLOs

### Three Pillars (OpenTelemetry Native)
1. **Traces:** W3C `traceparent` across SPA → Gateway → BFF → FastAPI → Postgres → Outbox → RabbitMQ headers → Consumer → `audit-service`.
2. **Metrics (Prometheus):**
   - RED metrics per route & service (`http_server_duration_ms`, error rates).
   - Security metrics: `srt_authz_decisions_total{outcome, reason}`, `srt_authz_cache_hit_ratio`, `srt_barrier_denials_total`.
   - Messaging health: `srt_outbox_pending_count`, `srt_outbox_oldest_age_seconds`, `srt_rmq_consumer_lag`, `srt_dlq_messages_total`.
   - Business/Ops metrics: `srt_requests_created_total{request_type, region}`, `srt_sla_breaches_total`, `srt_ping_pong_reassignments_total`, `srt_av_quarantined_total`.
3. **Structured JSON Logs:** Zero PII/MNPI, redacted field keys, mandatory `correlationId`, `traceId`, `service`, `actorId` (pseudonymized or internal UUID), `route`, `latencyMs`.

### Key Alerting Thresholds
- PDP `p95 > 50 ms` or error rate `> 0.5%` (Page)
- Outbox oldest pending event `> 30 s` (Warning) / `> 2 min` (Page)
- Any message in `q.dlq.srt.v1` `> 0` (Warning — immediate triage)
- Any `QUARANTINED` malware file or `audit_chain_verification_failed` (Security Alert / P1)
- `srt_barrier_denials_total` anomaly spike per user (Control Room alert)

---

## 5. CI/CD, Contract Testing & Safe Schema Migrations

1. **Contract Gate (PR blocker):** Spectral/Redocly lints all OpenAPI 3.1 specs; `oasdiff` detects accidental breaking API changes; JSON Schema validates all example forms/workflows; golden AST rule vectors pass in both Python and TypeScript.
2. **Container Supply Chain:** Non-root UID, read-only root filesystem, pinned base digests, SBOM generation (Syft/CycloneDX), vulnerability scan (Trivy/Grype), signed images (Cosign).
3. **Expand-and-Contract DB Migrations (Alembic):** Zero-downtime deployments — (1) expand (add nullable col/new index concurrently), (2) deploy code writing both, (3) backfill, (4) contract in later release. Never rename/drop a column in the same deploy as code removal.
4. **Secrets Management:** HashiCorp Vault / cloud Secrets Manager injected via CSI driver; zero secrets committed to Git or baked into Docker layers.
