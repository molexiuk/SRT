# 05 — Immutable Versioned Metadata for Dynamic Forms and Workflows

- **Status:** Accepted
- **Date:** 2026-12-28

## Context
The tool supports a very broad and constantly evolving set of CIB and Capital Markets products (trade settlement, SSI updates, clearing breaks, corporate actions, collateral, lending, KYC doc refresh). Hard-coding form fields or task flows per product does not scale to hundreds of teams and request types.

## Decision
Model dynamic request forms, conditional visibility/validation rules, routing rules, and multi-task workflow DAG templates as **immutable, versioned JSON metadata** in `catalog-config-service` governed by JSON Schema 2020-12 meta-schemas:
- Lifecycle: `DRAFT` → `REVIEW` → `PUBLISHED` (immutable forever) → `DEPRECATED`.
- Every submitted service request **pins** `form_schema_version_id` and every workflow instance **pins** `workflow_template_version_id`.
- Dynamic payload data lives in `payload_jsonb` validated server-side against the pinned schema, while high-frequency filter/sort attributes (`trade_id`, `isin`, `cusip`, `counterparty_id`, `settlement_date`, `currency`, `notional_amount`) are extracted into indexed **promoted typed columns**.

## Rationale
- Enables rapid onboarding of new products and fields without frontend or request-service code deployments.
- Guarantees historical accuracy and regulatory defensibility: opening a 2-year-old trade settlement break renders the exact fields, labels, and rules that applied when it was submitted.
- Promoted columns preserve crisp PostgreSQL B-tree indexing for operational queue views across millions of rows.

## Consequences
- **Positive:** Zero-downtime catalog evolution; clean auditability; uniform dynamic UI rendering engine.
- **Negative / Mitigations:** Form/workflow authors must follow governance (maker-checker publish, schema diff warnings). Automated breaking-change checks prevent removing promoted-column mappings silently.
