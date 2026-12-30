# 04 — Org Hierarchy, Work Queues, Routing & Reassignment

## 1. Organizational Hierarchy Model

To support 5,000–6,000 users across global Corporate & Investment Banking and Capital Markets teams, the org tree separates **reporting hierarchy** (`org_units`) from **operational work queues** (`work_queues`) and **logical teams** (`teams`).

```mermaid
flowchart TD
    ROOT["Global Group (GROUP)"]
    ROOT --> EMEA["EMEA (REGION)"]
    ROOT --> AMER["AMER (REGION)"]
    ROOT --> APAC["APAC (REGION)"]

    EMEA --> LE_UK["Bank PLC — UK (LEGAL_ENTITY)"]
    EMEA --> LE_DE["Bank AG — Frankfurt (LEGAL_ENTITY)"]
    AMER --> LE_US["Bank NA / Broker-Dealer (LEGAL_ENTITY)"]

    LE_UK --> DIV_MKT["Global Markets (DIVISION)"]
    LE_UK --> DIV_OPS["Operations & Client Service (DIVISION)"]
    LE_UK --> DIV_IB["Investment Banking (DIVISION)"]

    DIV_MKT --> DESK_RATES["EMEA Rates Trading (DESK)"]
    DIV_MKT --> DESK_EQ["EMEA Cash Equities (DESK)"]
    DIV_OPS --> DEPT_SETT["Settlements & Static Data (DEPARTMENT)"]
    DEPT_SETT --> TEAM_SSI["SSI Verification Team (TEAM)"]
    DEPT_SETT --> TEAM_FAILS["Trade Settlement Fails Team (TEAM)"]
    TEAM_SSI --> Q1["Queue: BO_SSI_EMEA_RATES"]
    TEAM_SSI --> Q2["Queue: BO_SSI_EMEA_EQ"]
    TEAM_SSI --> Q3["Queue: BO_SSI_ESCALATION_VP"]
```

### Node Types & Attributes
- `GROUP` → `REGION` → `LEGAL_ENTITY` → `DIVISION` → `DEPARTMENT` → `DESK` / `TEAM`
- Every `org_unit` stores: `code`, `name`, `node_type`, `parent_id`, `legal_entity_id`, `region_code`, `default_barrier_tags[]`, `timezone`, `active`.
- **Closure Table (`org_unit_closure`):** Stores `(ancestor_id, descendant_id, depth)` for O(1) indexed subtree queries (`WHERE ancestor_id = :mgr_org_id`) — avoids slow recursive CTEs on hot queue listing endpoints.

### Team vs. Work Queue
| Concept | Purpose | Example |
| --- | --- | --- |
| **Team** | Group of people with a manager, cost center, skills, and default org node. A user can belong to multiple teams (primary + secondary/cross-trained). | `EMEA SSI & Static Data` |
| **Work Queue** | Operational inbox holding unassigned or assigned requests/tasks with SLA target, business calendar, auto-assignment mode (`PULL`, `ROUND_ROBIN`, `SKILL_BASED`), and allowed request types. | `BO_SSI_EMEA_RATES`, `BO_CLEARING_AMER_LCH` |
| **Queue Memberships** | Links `team_id` (or individual `user_id`) → `queue_id` with role (`WORKER`, `CHECKER`, `LEAD`, `WATCHER`). | `Team SSI → Q1 (WORKER, CHECKER)` |

> Separating Teams from Queues allows **follow-the-sun handoffs** (EMEA queue hands off to AMER queue or shared global queue with shifting team membership), **dual-hatted specialists**, and **dedicated checker/approval queues**.

---

## 2. Data Visibility & Sharing Rules

| Viewer Relationship | Can View Request? | Can View Internal Notes? | Can View Tasks? | Can Download Docs? |
| --- | --- | --- | --- | --- |
| Submitter / Requester (FO / MO) | Yes (unless barrier revoked) | **No** | Summary / client-facing only | Own uploads + shared outputs |
| Current Owner Queue Member | Yes (if barrier allows) | Yes | Yes | Yes (tier permitting) |
| Current Individual Assignee | Yes (if barrier allows) | Yes | Yes | Yes (tier permitting) |
| Previously Assigned Team *(after reassignment)* | Configurable read-only audit/history view (default: summary + handoff note for 30 days, **no edit**, stripped if barrier changed) | Only own prior notes | Own completed tasks only | Only if still cleared |
| Team / Org Manager (Subtree) | Yes (non-barrier-blocked) | Yes | Yes | Tier permitting |
| Cross-Team Collaborator (owns a sub-task) | Scoped parent context + own task | Task-scoped notes | Own task + dependencies | Docs linked to own task |
| Explicit Watcher / Shared User | Yes (if barrier allows) | Configurable | Summary | Tier permitting |
| Unrelated Team / Wrong Desk | **No (404/filtered in SQL)** | **No** | **No** | **No** |

---

## 3. Automated Intake Routing Engine (`catalog-config-service`)

When a request is submitted, `catalog-config-service` evaluates ordered `routing_rules` bound to `request_type_code`:

- **Match Inputs:** `legal_entity_id`, `region_code`, `asset_class`, `product_code`, `counterparty_tier`, `currency`, `settlement_venue` / `ccp`, `notional_usd_equiv`, `priority`, `urgency`, `client_segment`, `requester_org_id`, plus any safe field expression from the pinned dynamic form payload.
- **Deterministic Evaluation:** First-match-wins ordered by `priority_order ASC`, with a mandatory **catch-all fallback queue** per request type (e.g., `MO_GENERAL_TRIAGE_GLOBAL`) so no submission ever fails to route.
- **Outputs:**
  - `target_queue_id` & `target_team_id`
  - `sla_policy_id` & `business_calendar_code`
  - `workflow_template_version_id`
  - `auto_barrier_tags[]` (e.g., IB product automatically stamps `BARRIER:PRIVATE_SIDE_IB`)
  - `auto_watchers[]` (e.g., desk COO for notional > \$50M)
  - `matched_rule_id` + `matched_rule_version` (stored on the request for explainability: *"Why did this land in my queue?"*)

---

## 4. Reassignment & Misrouting Handling

Misrouting happens frequently in Capital Markets (e.g., an equity settlement fail logged as a corporate bond fail, or a clearing break caused by an SSI mismatch rather than CCP margin). Reassignment is a **first-class audited workflow**, not a raw field overwrite.

### Reassignment Modes
1. **Intra-Team Pickup / Claim / Unassign:** Member pulls an unassigned item from queue (`POST /v1/requests/{id}/claim`) or returns it to queue pool (`release`).
2. **Intra-Team Reassign to Peer:** Team lead or peer hands off to another user within the same queue/team.
3. **Cross-Team / Cross-Queue Reassign (Misrouted Case):**
   - Requires structured **Reason Code**: `MISROUTED_PRODUCT`, `MISROUTED_REGION`, `MISROUTED_LEGAL_ENTITY`, `UPSTREAM_CAUSE_FOUND`, `SPECIALIST_ESCALATION`, `FOLLOW_THE_SUN_HANDOFF`, `CAPACITY_BALANCE`, `CONFLICT_OF_INTEREST`.
   - Requires mandatory **Handoff Note** (min length configurable, e.g. 15 chars) summarizing findings so receiving team does not restart from zero.
   - **Barrier Compatibility Check:** Target queue must carry clearances compatible with the request's `barrier_tags`; otherwise blocked with `ERR_TARGET_QUEUE_BARRIER_MISMATCH` unless Control Room overrides.
   - **Acceptance / Handshake Option:** Configurable per target queue:
     - `DIRECT`: Immediately moves into target queue.
     - `ACCEPT_REQUIRED`: Enters `PENDING_ACCEPTANCE` sub-state on target queue (source team remains accountable until acknowledged or auto-accepted after X minutes).
   - **Task Cascade Policy (explicit choice in UI & API):**
     - `REASSIGN_REQUEST_ONLY` (keep existing sub-tasks with current specialist teams)
     - `REASSIGN_OPEN_TASKS` (move unassigned/open tasks in source team to target team)
     - `CANCEL_AND_RETEMPLATE` (rare; only if wrong request type altogether — records linked successor request)
   - **Bounce-Back Loop Detection:** Tracks `reassignment_count` and `visited_queue_ids`. If a request bounces `>= 3` times (or returns to a previously visited queue), automatically flags `PING_PONG_ALERT`, sets `escalated = true`, and notifies the Operations Escalation Lead / MO Triage Manager.
   - **SLA Handling:** Configurable per reason code — `PRESERVE_CLOCK` (default for misroutes so client SLAs aren't gamed!), `PAUSE_UNTIL_ACCEPTED`, or `RESET_INTERNAL_OLA` (resets Operational Level Agreement for the new team while keeping the outer client SLA clock intact!).

### Two-Tier Clocks: SLA vs. OLA
- **Client / Request SLA Clock:** Measures end-to-end commitment from submission to resolution (never reset on cross-team reassign).
- **Team OLA Clock:** Measures how long the *currently owning team/queue* has held the request. Resets cleanly on reassignment to track true team responsiveness and misroute cost.
- **Business-Day Calendars:** Market-aware (US SIFMA / NYSE, UK LSE, TARGET2 EU, JP, APAC), supports cutoffs (e.g., T+1 Fedwire cutoff 18:00 ET, Euroclear bridge cutoff), and pauses during `AWAITING_CLIENT` only when configured by policy.
- **Breach Notifications:** Implemented as **Temporal durable SLA warning timers** (`workflow.patched("sla-warning-timers-v1")`) firing at `75%`, `90%`, and `100%`, emitting `workflow.sla.warning.v1` and `workflow.sla.breached.v1` into `request-service`, `notification-service`, and `audit-service`.
- **Business-Day Calendars (Implemented):** `TARGET2`, `US_SIFMA`, and `GLOBAL` with DST-aware `tzdata` math via `GET /v1/business-calendars/{code}/add-hours`.
- **Reassignment Reason Codes & Admin Self-Service:** Reassignment reason codes are validated against the tenant-scoped `reassignment_reason_codes` table; org units, closure rebuild, teams, queues, roles, delegations, and barrier clearances are managed via the standalone **Org & Entitlement Admin UI** (`/entitlement-admin/`, `<srt-org-entitlement-admin>`).

---

## 5. Multi-Region Bulk & Triage Features

Because Middle/Back Office queues surge during market stress or T+1 settlement cutoffs:
- **Queue Views:** `My Assigned`, `My Team Unassigned`, `My Queues All`, `Awaiting Client`, `Awaiting My Verification (Checker)`, `Pending Acceptance`, `SLA At Risk`, `Submitted By Me`, `Watched`.
- **Bulk Actions** (implemented in `bff-web` / workbench UI): Bulk claim and bulk reassign to queue with a single reason code, plus `Account` column & search filtering.
