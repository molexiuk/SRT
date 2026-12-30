# 09 — Container Topology, Deployment, Sizing & Operations

## 1. Local Container Topology (`infra/docker-compose.yml`, Project `srt-platform`)

All containers run on **6 segmented Docker bridge networks**:
- `edge_net`: `gateway`, `web-spa`, all 4 BFFs, and standalone admin UIs.
- `admin_net`: Host-bound (`127.0.0.1`) management/debug ports for Postgres, RabbitMQ, Silo, Temporal UI, Jaeger, and OTel Collector.
- `internal_net` (`internal: true`): `bff-web`, all 11 Python microservices, 7 `outbox-relay-*` workers, 11 Postgres containers, Temporal, RabbitMQ, Redis, Silo.
- `public_intake_net` (`internal: true`): **`bff-public-intake` ↔ `document-service` only**.
- `entitlement_admin_net` (`internal: true`): **`bff-org-entitlement-admin` ↔ `org-entitlement-service` + `identity-auth-service` only**.
- `document_admin_net` (`internal: true`): **`bff-document-admin` ↔ `document-service` + `identity-auth-service` only**.

All Python services, `outbox-relay` workers, and Node BFFs inherit hardened runtime settings (`cap_drop: [ALL]`, `no-new-privileges:true`, `read_only: true`, `tmpfs: [/tmp]`). NGINX (`gateway`) runs with `server_tokens off`, URI token redaction (`$srt_redacted_uri`), `limit_req`/`limit_conn`, and `64k` body limit on `/api/v1/public-upload`.

| Component | Image / Build | Internal Port (Host Port) | Network(s) |
| --- | --- | --- | --- |
| `gateway` | `nginx:1.27-alpine` | `80` (`8088`) | `edge_net` |
| `web-spa` | `frontend/web` (React/Vite → nginx) | `8081` | `edge_net` |
| `bff-web` | `bff/web` (Fastify/TS) | `8080` | `edge_net`, `internal_net` |
| `bff-public-intake` | `bff/public-intake` (`node:http`) | `8090` | `edge_net`, `public_intake_net` |
| `bff-org-entitlement-admin` | `services/org-entitlement-service/bff` | `8092` | `edge_net`, `entitlement_admin_net` |
| `org-entitlement-admin-ui` | `services/org-entitlement-service/frontend` | `8082` (`127.0.0.1:8092`) | `edge_net` |
| `bff-document-admin` | `services/document-service/bff` | `8094` | `edge_net`, `document_admin_net` |
| `document-admin-ui` | `services/document-service/frontend` | `8084` (`127.0.0.1:8094`) | `edge_net` |
| `identity-auth-service` | `services/identity-auth-service/service` | `8101` | `internal_net`, `entitlement_admin_net`, `document_admin_net` |
| `org-entitlement-service` | `services/org-entitlement-service/service` | `8102` | `internal_net`, `entitlement_admin_net` |
| `catalog-config-service` | `services/catalog-config-service/service` | `8103` | `internal_net` |
| `request-service` | `services/request-service/service` | `8104` | `internal_net` |
| `workflow-task-service` | `services/workflow-task-service/service` | `8105` | `internal_net` |
| `document-service` | `services/document-service/service` | `8106` | `internal_net`, `public_intake_net`, `document_admin_net` |
| `notification-service` | `services/notification-service/service` | `8107` | `internal_net` |
| `audit-service` | `services/audit-service/service` | `8108` | `internal_net` |
| `customer-service` | `services/customer-service/service` | `8109` | `internal_net` |
| `product-service` | `services/product-service/service` | `8110` | `internal_net` |
| `rules-engine-service` | `services/rules-engine-service/service` | `8112` | `internal_net` |
| `outbox-relay-*` (×7) | `services/outbox-relay/service` | — (heartbeat `/tmp/relay.heartbeat`) | `internal_net` |
| `postgres-*` (×11) | `postgres:16-alpine` | `5432` (`127.0.0.1:5433`–`5443`) | `internal_net`, `admin_net` |
| `temporal` + `temporal-ui` | `temporalio/auto-setup:1.26.2`, `temporalio/ui:2.34.0` | `7233` (`127.0.0.1:8233`) | `internal_net` (+ `admin_net` UI) |
| `rabbitmq` | `rabbitmq:3.13-management-alpine` | `5672` (`127.0.0.1:15672`) | `internal_net`, `admin_net` |
| `redis` | `redis:7-alpine` | `6379` | `internal_net` |
| `minio` + `minio-init` | `pgsty/silo:latest`, `pgsty/mc:latest` | `9000` (`127.0.0.1:9000`, `9001`) | `internal_net`, `admin_net` |
| `otel-collector` *(profile)* | `otel/opentelemetry-collector-contrib:0.114.0` | `4317/4318/8889/13133` (`127.0.0.1`) | `internal_net`, `admin_net` |
| `jaeger` *(profile)* | `jaegertracing/all-in-one:1.62.0` | `16686` (`127.0.0.1:16686`) | `internal_net`, `admin_net` |

Standalone vertical-slice Compose stacks also exist for [org-entitlement-service](../../services/org-entitlement-service/docker-compose.yml) and [document-service](../../services/document-service/docker-compose.yml).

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

### Three Pillars (OpenTelemetry Native — Implemented)
1. **Traces:** Zero-dep [telemetry.py](../../services/_common/srt_common/telemetry.py) (all Python services) and [telemetry.ts](../../bff/web/src/lib/telemetry.ts) (`bff-web`) propagate W3C `traceparent` across HTTP, Outbox, RabbitMQ, and Consumers, with opt-in OTLP/HTTP JSON export (`OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318`). `otel-collector-config.yaml` scrubs `authorization`, `cookie`, `x-upload-token`, and `/public-upload/*` + `/upload/*` paths via `transform/redact` before forwarding to `jaeger:4317`.
2. **Metrics (Prometheus `/metrics` & Collector `:8889`):** HTTP request/duration histograms, RabbitMQ consumer outcome counters, OTLP export counters, plus planned business/security gauges (`srt_authz_decisions_total`, `srt_outbox_pending_count`, `srt_dlq_messages_total`, `srt_av_quarantined_total`).
3. **Structured JSON Logs:** Zero PII/MNPI, redacted headers & URIs, mandatory `correlationId`, `traceId`, `service`, `route`, `status`.

### Key Alerting Thresholds
- PDP `p95 > 50 ms` or error rate `> 0.5%` (Page)
- Outbox oldest pending event `> 30 s` (Warning) / `> 2 min` (Page)
- Any message in `q.dlq.srt.v1` `> 0` (Warning — immediate triage)
- Any `QUARANTINED` malware file or `audit_chain_verification_failed` (Security Alert / P1)
- `srt_barrier_denials_total` anomaly spike per user (Control Room alert)

---

## 5. CI/CD, Contract Testing & Safe Schema Migrations

Implemented in [.github/workflows/ci.yml](../../.github/workflows/ci.yml) and `tests/run_ci_local.ps1`:
1. **`contracts-and-lint`:** `python -m compileall -q services`, Python unit + Draft 2020-12 contract tests (`tests/`), shared golden AST vectors in TypeScript (`node tests/test_ast_ts.mjs`), Spectral lint (`.spectral.yaml`) across `contracts/openapi/*.yaml` & `contracts/events/asyncapi.yaml`, and production builds of `bff/web` and `frontend/web`.
2. **`oasdiff-breaking`:** Runs `tufin/oasdiff breaking --fail-on ERR` against changed OpenAPI specs on PRs/pushes.
3. **`testcontainers`:** Spins up ephemeral Postgres/Redis/RabbitMQ verifying reversible Alembic migrations across all 10 DBs, cross-DB privilege revocation, schema drift + fail-closed RLS, composite keys/FKs, append-only `audit_events`, Redis tenant prefixing, and RabbitMQ outbox/inbox.
4. **`rls-and-multitenancy`:** Boots the full Compose stack and executes `tests/integration/test_multitenancy_isolation.py` and `tests/integration/verify_rls_live.py` (10/10 DBs, 0 drift).
5. **Expand-and-Contract DB Migrations (Alembic):** Each service owns `db/alembic.ini` and `db/migrations/versions/` with `AUTO_RUN_MIGRATIONS` toggle for initContainer/Job deployments.
6. **Container Supply Chain & Secrets:** Non-root UIDs, `cap_drop: [ALL]`, `no-new-privileges`, read-only root filesystems, `/tmp` tmpfs. Secrets injected via Vault / Secrets Manager in prod.
