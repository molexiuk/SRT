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
| `q.workflow.request-events.v1` | `workflow-task-service` | `request.case.created.v1`, `request.case.cancelled.v1`, `request.case.reassigned.v1` | Spawn DAG, cancel tasks, apply cascade reassign |
| `q.workflow.document-events.v1` | `workflow-task-service` | `document.file.verified.v1`, `document.file.rejected.v1`, `document.file.uploaded.v1`, `document.file.quarantined.v1` | Advance/block `DOC_VERIFICATION` & `CLIENT_DOC_COLLECTION` gates |
| `q.request.workflow-events.v1` | `request-service` | `workflow.instance.*`, `workflow.task.status_changed.v1`, `workflow.task.completed.v1`, `workflow.task.blocked.v1` | Update parent request rollup status & task counts |
| `q.request.document-events.v1` | `request-service` | `document.file.uploaded.v1`, `document.file.verified.v1`, `document.file.rejected.v1` | Refresh request attachment summary count/flags |
| `q.notification.all-events.v1` | `notification-service` | `request.#`, `workflow.#`, `document.#`, `entitlement.barrier.*`, `entitlement.delegation.*` | Create in-app notifications, email/Teams alerts, SSE push |
| `q.audit.all-events.v1` | `audit-service` | `#` (all domain & security events) | Append-only tamper-evident audit log |
| `q.entitlement.cache-invalidation.v1` | All services (exclusive/fanout-like queue per pod or Redis pub/sub bridge) | `entitlement.*.changed.v1`, `entitlement.barrier.revoked.v1` | Immediate L1/L2 PDP cache eviction |
| `q.catalog.cache-invalidation.v1` | `request-service`, `workflow-task-service` | `catalog.*.published.v1`, `catalog.*.deprecated.v1` | Refresh immutable schema/template caches |
| `q.document.scan-jobs.v1` | AV Scanner Worker | `document.file.scan_requested.v1` | Async malware / MIME / DLP scanning |
| `q.dlq.srt.v1` | Ops / Alerting | `#` on `srt.dlx.v1` | Poison messages inspected & replayed via controlled admin tool |

---

## 2. Routing Key & CloudEvents Contract

### Routing Key Convention
`<domain>.<aggregate>.<action>.v<major>` — lowercase, dot-delimited, immutable once published.

Examples:
- `request.case.created.v1`
- `request.case.status_changed.v1`
- `request.case.reassigned.v1`
- `request.case.sla_warning.v1`
- `request.case.sla_breached.v1`
- `request.case.ping_pong_alert.v1`
- `workflow.instance.started.v1`
- `workflow.task.ready.v1`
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

### Standard Envelope (Summary)
```json
{
  "specversion": "1.0",
  "id": "0194b8e2-7c4d-7000-8a1e-9d1234567890",
  "source": "urn:srt:request-service",
  "type": "request.case.reassigned.v1",
  "subject": "request/0194b8e2-1111-7000-8000-000000000001",
  "time": "2026-12-28T13:15:42.120Z",
  "datacontenttype": "application/json",
  "srtcorrelationid": "f4c12b9e-...",
  "srttraceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
  "srtactorid": "usr_01J9X7A2K5",
  "srtonbehalfof": null,
  "srtorgid": "org_emea_fi_ts",
  "srtsensitivity": "PUBLIC_INTERNAL",
  "srtbarriertags": [],
  "data": { "...domain payload (no raw PII/MNPI dumps)..." }
}
```
> **Thin vs. Fat Event Rule:** Events carry IDs + minimal non-sensitive state deltas needed for routing/rollup/audit. Consumers requiring full sensitive payloads call the owning service API under their own service/actor authorization context — preventing sensitive data proliferation across RabbitMQ queues.

---

## 3. Transactional Outbox & Idempotent Inbox Flow

```mermaid
sequenceDiagram
    participant API as request-service API
    participant DB as request_db (Postgres)
    participant RELAY as Outbox Relay Worker
    participant RMQ as RabbitMQ (srt.events.v1)
    participant CONS as workflow-task-service Consumer
    participant WDB as workflow_db (Postgres)

    API->>DB: BEGIN TX
    API->>DB: INSERT service_requests (...)
    API->>DB: INSERT outbox_events (status='PENDING', event_id, payload)
    API->>DB: COMMIT TX

    loop Every 250ms (SELECT ... FOR UPDATE SKIP LOCKED)
        RELAY->>DB: Fetch batch of PENDING outbox_events
        RELAY->>RMQ: Publish (persistent, mandatory) + wait publisher confirm
        RMQ-->>RELAY: Basic.Ack
        RELAY->>DB: UPDATE outbox_events SET status='PUBLISHED', published_at=NOW()
    end

    RMQ->>CONS: Deliver message (manual ack)
    CONS->>WDB: BEGIN TX
    CONS->>WDB: INSERT inbox_processed_events (event_id) ON CONFLICT DO NOTHING
    alt Already processed
        CONS->>RMQ: Basic.Ack (skip duplicate)
    else New event
        CONS->>WDB: INSERT workflow_instances + task_instances + outbox_events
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
