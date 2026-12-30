# 03 — RabbitMQ with Transactional Outbox and Idempotent Inbox

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
Creating a service request, orchestrating multi-task DAGs, scanning/verifying client documents, pushing notifications, and logging immutable compliance audit entries span multiple services. Distributed two-phase commits (2PC) are brittle and hurt availability; naive dual-writes (commit DB, then publish message) risk silent event loss during crashes.

## Decision
- Use **RabbitMQ 3.13+** with durable topic exchange `srt.events.v1`, quorum queues, dead-letter exchange `srt.dlx.v1`, and CloudEvents v1.0 JSON envelopes.
- Every event-producing service uses the **Transactional Outbox** pattern: business state change + row in `outbox_events` commit atomically in PostgreSQL; an async relay publishes pending rows with publisher confirms and marks them published.
- Every event-consuming service uses the **Idempotent Inbox** pattern: `inbox_processed_events` deduplicates by `event_id` inside the consumer's DB transaction.

## Rationale
- Guarantees **at-least-once delivery** and **effectively-once processing** without 2PC.
- RabbitMQ excels at low-latency work/event routing, topic wildcards (`request.#`, `audit.#`), dead-letter handling, and manageable operational footprint for 5k–6k users.
- The `EventPublisher` port abstracts the broker so migrating to **Kafka / Redpanda** later (e.g., for multi-year event replay or high-volume analytics) is isolated to the relay/consumer adapters.

## Consequences
- **Positive:** Resilient to transient broker outages; zero lost audit/workflow events; simple local Docker footprint.
- **Negative / Mitigations:** Eventual consistency (sub-second to ~2s) between request creation and task materialization; UI handles pending workflow materialization gracefully (e.g., `"Tasks initializing…"` updated via SSE). Relay polling lag and DLQ depth are alerted via Prometheus.

## Implementation Update (2026-12-29)
- Outbox polling is extracted into **7 standalone `outbox-relay` workers** (`services/outbox-relay`, one container & single DB credential per event-producing DB), polling the non-RLS UUID-only `outbox_tenant_signals` table and opening `FORCE RLS` `tenant_session` transactions.
- Every CloudEvent envelope is **HMAC-SHA256 signed** (`srtsig`/`srtsigkid`, `EVENTS_SIGNING_REQUIRED=true`) and requires `srttenantid`; consumers verify both the signature and AMQP header `srt_tenant_id` equality fail-closed before recording in tenant-scoped `inbox_processed_events (tenant_id, consumer_name, event_id)`.
