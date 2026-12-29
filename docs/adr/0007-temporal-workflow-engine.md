# 0007 — Temporal as the Workflow Orchestration Engine

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
Middle and back office service requests involve long-running, multi-step operational processes spanning hours to weeks: parallel client document collection, one-time upload link expiry timers, document verification rejection/rework loops, independent four-eyes approvals, SLA/escalation timers, and external system updates (with future automated adapters to SSI golden sources, CSDs, and CCPs). Maintaining durable retries, timers, signals, and rework semantics in a home-grown Python DAG runner adds avoidable state-machine fragility.

## Decision
Adopt **Temporal** from the start as the durable workflow orchestration engine behind `workflow-task-service`:
- Run Temporal Server (`temporalio/auto-setup` locally; Temporal Server cluster or Temporal Cloud in prod) backed by isolated databases `temporal_db` and `temporal_visibility_db`.
- `workflow-task-service` serves two roles:
  1. **FastAPI REST API + Event Bridge** — starts workflows via Temporal Client, sends **Temporal Signals** (`document_verified`, `document_rejected`, `task_completed`, `task_approved`, `task_rejected`, `task_reassigned`, `request_cancelled`, `adhoc_task_added`), and serves entitlement-scoped task workbench queries from PostgreSQL projection `workflow_db`.
  2. **Temporal Python Worker (`temporalio` SDK)** — executes deterministic workflows (`ServiceRequestWorkflow`) built from the pinned immutable `workflow_template_version` JSON, schedules durable SLA/expiry timers, and runs idempotent activities that update `workflow_db` + `outbox_events` (publishing `workflow.*` events to RabbitMQ).

## Rationale
- **Durable Execution Out of the Box:** Server crashes, deployments, and pod restarts never lose task state, pending document gates, or reminder timers.
- **Native Rework Loops & Signals:** Document rejection or four-eyes rejection loops cleanly back to `CLIENT_DOC_COLLECTION` via deterministic workflow code and signals.
- **Preserves Swappability & Security Boundaries:** Callers (`bff-web`, `request-service`, `document-service`, `web-spa`) never talk to Temporal directly — only through `workflow-task-service` (with PDP entitlement checks on every API call) and RabbitMQ events.
- **Read-Model Separation:** Keeping `workflow_db` as the relational read/query projection preserves fast SQL-level queue filtering, org scoping, and Maker-Checker DB `CHECK` constraints (`task_approvals`).

## Consequences
- **Positive:** Dramatically lower risk for long-running CIB ops flows, built-in Temporal Web UI for ops diagnostics, clean path to external system saga compensations (ALERT/DTCC/CCP).
- **Negative / Mitigations:** Additional infrastructure component (Temporal Server + visibility DB). Mitigated locally via containerized `auto-setup` image and in prod via managed/HA Temporal deployment. Workflow code must stay deterministic (all I/O in activities; versioning via Temporal patching/workflow type versions).
