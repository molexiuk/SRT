# 07 — Event-Driven Messaging, RabbitMQ & Outbox Pattern

## 1. Topology Overview

All asynchronous communication uses **RabbitMQ 3.13+** with **CloudEvents v1.0** JSON envelopes (see [asyncapi.yaml](../../contracts/events/asyncapi.yaml) and [event-envelope.schema.json](../../contracts/events/event-envelope.schema.json)).

### Exchanges & Queue Architecture
| Exchange | Type | Durable | Purpose |
| --- | --- | --- | --- |
| `srt.events.v1` | `topic` | Yes | Canonical domain event bus for all services |
| `srt.retry.v1` | `direct` | Yes | Delayed retry queues (TTL → re-route back to consumer queue) |
| `srt.dlx.v1` | `topic` | Yes | Dead-letter exchange capturing poison messages after max retries |

### Consumer Queues (All **Quorum Queues** in Prod)
| Queue Name | Owner Service | Binding Key(s) | Purpose |
| --- | --- | --- | --- |
| `q.workflow.domain-events.v1` | `workflow-task-service` | `request.case.created.v1`, `request.case.reassigned.v1`, `request.case.status_changed.v1`, `document.file.verified.v1`, `document.file.rejected.v1` | Start Temporal workflow `sr-{tenant_id}-{request_id}`, send signals, cascade task reassignment |
| `q.request.workflow-events.v1` | `request-service` | `workflow.instance.#`, `workflow.task.#`, `workflow.sla.#` | Update parent request rollup status, SLA warning %, and escalation flags |
| `q.document.scope-projections.v1` | `document-service` | `request.case.{created,updated,reassigned,status_changed}.v1` | Maintain local RLS-protected `resource_scope_projections` & denormalized ownership (zero sync HTTP to `request-service`) |
| `q.notification.all-events.v1` | `notification-service` | `request.#`, `workflow.#`, `document.#` | Create tenant-scoped in-app notifications & publish to Redis SSE channel `srt:sse:events` |
| `q.audit.all-events.v1` | `audit-service` | `#` (all domain & security events) | Append-only per-tenant hash-chained audit log |
| `q.entitlement.invalidation.v1` | `org-entitlement-service` | `entitlement.policy.#`, `entitlement.membership.#`, `entitlement.barrier.#` | Evict tenant-prefixed Redis L2 PDP keys (`srt:ent:{tenant_id}:u:{user_id}`) |
| `q.dlq.srt.v1` | Ops / Alerting | `#` on `srt.dlx.v1` | Poison messages (incl. invalid signatures or tenant mismatches) inspected & replayed |

---

## 2. Routing Key & CloudEvents Contract

### Routing Key Convention
`<domain>.<aggregate>.<action>.v<major>` — lowercase, dot-delimited, immutable once published.

Examples:
- `request.case.created.v1`
- `request.case.updated.v1`
- `request.case.status_changed.v1`
- `request.case.reassigned.v1`
- `request.case.sla_warning.v1`
- `request.case.sla_breached.v1`
- `request.case.ping_pong_alert.v1`
- `workflow.instance.started.v1`
- `workflow.sla.warning.v1`
- `workflow.sla.breached.v1`
- `workflow.task.status_changed.v1`
- `workflow.task.completed.v1`
- `workflow.task.approved.v1`
- `workflow.task.rejected.v1`
- `workflow.task.reassigned.v1`
- `document.file.upload_completed.v1`
- `document.file.scan_completed.v1`
- `document.file.verified.v1`
- `document.file.rejected.v1`
- `document.file.quarantined.v1`
- `catalog.form_schema.published.v1`
- `catalog.workflow_template.published.v1`
- `entitlement.policy.changed.v1`
- `entitlement.membership.changed.v1`
- `entitlement.barrier.revoked.v1`
- `entitlement.authz.denied.v1` *(security surveillance!)*

### Standard Signed Envelope (CloudEvents v1.0 — Implemented)
```json
{
  "specversion": "1.0",
  "id": "0194b8e2-7c4d-7000-8a1e-9d1234567890",
  "source": "urn:srt:request-service",
  "type": "request.case.reassigned.v1",
  "subject": "request/0194b8e2-1111-7000-8000-000000000001",
  "time": "2026-12-29T13:15:42.120Z",
  "datacontenttype": "application/json",
  "srtcorrelationid": "f4c12b9e-...",
  "srttraceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
  "srtactorid": "usr_01J9X7A2K5",
  "srtonbehalfof": null,
  "srtorgid": "org_emea_fi_ts",
  "srttenantid": "00000000-0000-4000-9000-000000000001",
  "srtsensitivity": "PUBLIC_INTERNAL",
  "srtbarriertags": [],
  "srtaggregateversion": 2,
  "srtsigkid": "srt-hmac-v1",
  "srtsig": "<64-hex HMAC-SHA256 over canonical unsigned envelope>",
  "data": { "...domain payload (no raw PII/MNPI dumps)..." }
}
```
> **Integrity & Tenant Assertions:** `build_cloudevent()` signs every envelope with HMAC-SHA256 (`srtsig`/`srtsigkid`). `run_rmq_consumer()` fails closed when `EVENTS_SIGNING_REQUIRED=true` if the signature is missing/invalid or if AMQP header `srt_tenant_id` disagrees with `envelope.srttenantid`. `inbox_processed_events` deduplicates by `(tenant_id, consumer_name, event_id)`.

---

## 3. Standalone `outbox-relay` Workers & Idempotent Inbox Flow

Rather than embedding polling relays inside HTTP API processes, SRT deploys **7 standalone `outbox-relay` instances** (`services/outbox-relay`, one per event-producing DB: `entitlement`, `catalog`, `request`, `workflow`, `document`, `customer`, `product`). Each worker holds **only** its owning service's `DATABASE_URL` and polls the intentionally non-RLS, UUID-only `outbox_tenant_signals` table before opening a `FORCE RLS` `tenant_session(SessionLocal, tenant_id)` transaction.

```mermaid
sequenceDiagram
    participant API as request-service API
    participant DB as request_db (Postgres, FORCE RLS)
    participant RELAY as outbox-relay-request
    participant RMQ as RabbitMQ (srt.events.v1)
    participant CONS as workflow-task-service Consumer
    participant WDB as workflow_db (Postgres, FORCE RLS)

    API->>DB: BEGIN TX (tenant_session)
    API->>DB: INSERT service_requests (tenant_id=T)
    API->>DB: INSERT outbox_events (HMAC signed, tenant_id=T) + outbox_tenant_signals (T)
    API->>DB: COMMIT TX

    loop Every 500ms (SELECT ... FOR UPDATE SKIP LOCKED)
        RELAY->>DB: Discover tenant_ids in outbox_tenant_signals
        RELAY->>DB: Open tenant_session(T), assert row.tenant_id == envelope.srttenantid
        RELAY->>RMQ: Publish persistent + srt_tenant_id/srt_sig_kid headers (confirm)
        RMQ-->>RELAY: Basic.Ack
        RELAY->>DB: Mark PUBLISHED; delete signal row when none PENDING
    end

    RMQ->>CONS: Deliver message (manual ack)
    CONS->>CONS: Verify HMAC srtsig + header srt_tenant_id == srttenantid
    CONS->>WDB: BEGIN TX (tenant_session(T))
    CONS->>WDB: INSERT inbox_processed_events (tenant_id, consumer_name, event_id) ON CONFLICT DO NOTHING
    alt Already processed
        CONS->>RMQ: Basic.Ack (skip duplicate)
    else New event
        CONS->>WDB: Process event + enqueue downstream outbox event
        CONS->>WDB: COMMIT TX
        CONS->>RMQ: Basic.Ack
    end
```

### Retry & Dead-Letter Policy
- Transient failures (DB timeout, downstream 503): Exponential backoff via TTL retry queues: `5s → 30s → 2m → 10m → 30m` (max 5 attempts tracked in `x-death` / `srt_retry_count`).
- Poison / schema-invalid messages: Route immediately to `srt.dlx.v1` → `q.dlq.srt.v1` and fire Prometheus alert (`srt_dlq_messages > 0`).
- **Controlled Replay:** Ops tooling inspects DLQ message, fixes root cause, and republishes with original `event_id` (safe because consumers are idempotent!).

---

## 4. Ordering & Consistency Considerations

- **Per-Aggregate Ordering:** Consumers tolerate out-of-order delivery by carrying `aggregate_version` (`row_version`) on state events and ignoring stale versions (`IF event.aggregate_version <= current_seen_version THEN ignore`).
- **Single-Active-Consumer** (optional quorum queue feature) only where strict serialization matters (e.g., SLA counter aggregation), keeping parallel throughput high elsewhere.
- **Broker Swap-Out (RabbitMQ → Kafka / Redpanda):**
  - Keep `outbox_events` table, `inbox_processed_events` table, `EventPublisher` / `EventConsumer` Python protocols, and CloudEvents JSON schema identical.
  - Partition key on Kafka maps cleanly from `subject` (e.g., `request_id`), giving strict per-request ordering and long-term replay if required in the future.
