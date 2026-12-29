# 06 — Org-Scoped Visibility and Information Barriers (Chinese Walls)

- **Status:** Accepted — **Phased Rollout** (Phase 1: org/team/queue/entity scoping + `PII_SENSITIVE` masking + Maker-Checker SoD; Phase 2: full MNPI / Chinese Wall barriers)
- **Date:** 2026-12-28

> **Phase 1 Scope Note:** Full MNPI / Chinese Wall clearance management is **deferred** from the initial build. The schema (`barrier_tags[]` defaulting to `{}`), PDP decision precedence, and RLS policy seam remain in place behind a feature flag (`ENABLE_INFORMATION_BARRIERS=false` by default) so Private-Side IB barriers can be enabled later with zero breaking API or database migrations.

## Context
In Corporate & Investment Banking and Capital Markets, a user's organizational position alone is not the only access boundary. Users also sit across **public side** (sales, trading, research) and **private side** (IB M&A, debt/equity capital markets, MNPI-exposed deal teams), legal entities across jurisdictions (GDPR / bank secrecy / cross-border rules), and client-specific walls.

## Decision
Treat **Information Barriers** and **Sensitivity Tiers** as first-class citizens in the entitlement model, evaluated as **explicit DENY overrides** that always win over RBAC/team/org ALLOW rules:
- Resource classification levels: `PUBLIC_INTERNAL`, `CONFIDENTIAL`, `RESTRICTED_MNPI`, `PII_SENSITIVE`.
- Barrier tags (e.g., `BARRIER:PRIVATE_SIDE_IB`, `BARRIER:DEAL_PROJECT_ALPHA`, `BARRIER:JURISDICTION_CH`) attach to requests, tasks, and documents.
- Only users holding an explicit active clearance / wall-crossing grant (time-boxed and audited) can view or act on barrier-tagged items — even if they sit in a parent org node or hold a general manager/admin role.
- Reassignment across a barrier boundary requires explicit warning, validation, and compliance-logged wall-crossing approval (or reassignment to an eligible cleared queue only).

## Rationale
- Prevents accidental or privileged exposure of Material Non-Public Information (MNPI) or restricted client records across 5,000–6,000 users.
- Matches real-world CIB regulatory compliance expectations from day one instead of requiring an invasive refactor later.

## Consequences
- **Positive:** Bank-grade segregation of duties and client confidentiality; safe multi-division onboarding onto a shared platform.
- **Negative / Mitigations:** Adds barrier columns to visibility predicates and UX states ("Restricted — access denied / contact Control Room"). Platform operations admins manage metadata without automatically seeing restricted request payloads.
