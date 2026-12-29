-- =============================================================================
-- SRT PLATFORM — REFERENCE POSTGRESQL 16 DDL (BLUEPRINT ONLY, NOT EXECUTED)
-- =============================================================================
-- Architecture Rule (ADR-0002): Each section below lives in a SEPARATE logical
-- database with an isolated DB user/role (zero cross-DB grants or foreign keys).
-- Identifiers use UUIDv7 (generated in app layer); money uses NUMERIC(24,6).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- SHARED PATTERN: Transactional Outbox & Idempotent Inbox (present in each DB)
-- -----------------------------------------------------------------------------
-- CREATE TABLE outbox_events (
--     id                 UUID PRIMARY KEY,
--     event_id           UUID NOT NULL UNIQUE,
--     routing_key        VARCHAR(128) NOT NULL,
--     aggregate_type     VARCHAR(64) NOT NULL,
--     aggregate_id       UUID NOT NULL,
--     aggregate_version  INTEGER NOT NULL,
--     envelope_json      JSONB NOT NULL,
--     status             VARCHAR(20) NOT NULL DEFAULT 'PENDING'
--                        CHECK (status IN ('PENDING', 'PUBLISHED', 'FAILED')),
--     attempts           INTEGER NOT NULL DEFAULT 0,
--     last_error         TEXT,
--     created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
--     published_at       TIMESTAMPTZ
-- );
-- CREATE INDEX idx_outbox_pending ON outbox_events (created_at) WHERE status = 'PENDING';
--
-- CREATE TABLE inbox_processed_events (
--     event_id           UUID PRIMARY KEY,
--     routing_key        VARCHAR(128) NOT NULL,
--     consumer_name      VARCHAR(100) NOT NULL,
--     processed_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
-- );
--
-- CREATE TABLE idempotency_keys (
--     idempotency_key    UUID NOT NULL,
--     actor_user_id      UUID NOT NULL,
--     endpoint_key       VARCHAR(160) NOT NULL,
--     request_hash       CHAR(64) NOT NULL,
--     response_status    INTEGER NOT NULL,
--     response_body      JSONB,
--     created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
--     expires_at         TIMESTAMPTZ NOT NULL,
--     PRIMARY KEY (idempotency_key, actor_user_id, endpoint_key)
-- );

-- =============================================================================
-- DATABASE 1: entitlement_db  (Owner: org-entitlement-service, Role: svc_entitlement)
-- =============================================================================

CREATE TABLE org_units (
    id                    UUID PRIMARY KEY,
    code                  VARCHAR(64) NOT NULL UNIQUE,
    name                  VARCHAR(200) NOT NULL,
    node_type             VARCHAR(32) NOT NULL
                          CHECK (node_type IN ('GROUP','REGION','LEGAL_ENTITY','DIVISION','DEPARTMENT','DESK','TEAM')),
    parent_id             UUID REFERENCES org_units(id),
    legal_entity_id       UUID REFERENCES org_units(id),
    region_code           VARCHAR(16),
    timezone              VARCHAR(64) NOT NULL DEFAULT 'UTC',
    default_barrier_tags  TEXT[] NOT NULL DEFAULT '{}',
    active                BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Closure table for O(1) subtree visibility queries
CREATE TABLE org_unit_closure (
    ancestor_id           UUID NOT NULL REFERENCES org_units(id),
    descendant_id         UUID NOT NULL REFERENCES org_units(id),
    depth                 INTEGER NOT NULL CHECK (depth >= 0),
    PRIMARY KEY (ancestor_id, descendant_id)
);
CREATE INDEX idx_org_closure_desc ON org_unit_closure (descendant_id);

CREATE TABLE users (
    id                    UUID PRIMARY KEY,
    external_subject      VARCHAR(200) NOT NULL UNIQUE,
    employee_id           VARCHAR(64) UNIQUE,
    email                 VARCHAR(255) NOT NULL UNIQUE,
    display_name          VARCHAR(200) NOT NULL,
    primary_org_unit_id   UUID NOT NULL REFERENCES org_units(id),
    policy_epoch          BIGINT NOT NULL DEFAULT 1,
    active                BOOLEAN NOT NULL DEFAULT TRUE,
    synced_at             TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE teams (
    id                    UUID PRIMARY KEY,
    code                  VARCHAR(64) NOT NULL UNIQUE,
    name                  VARCHAR(200) NOT NULL,
    org_unit_id           UUID NOT NULL REFERENCES org_units(id),
    manager_user_id       UUID REFERENCES users(id),
    cost_center           VARCHAR(64),
    active                BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE work_queues (
    id                    UUID PRIMARY KEY,
    code                  VARCHAR(64) NOT NULL UNIQUE,
    name                  VARCHAR(200) NOT NULL,
    team_id               UUID NOT NULL REFERENCES teams(id),
    org_unit_id           UUID NOT NULL REFERENCES org_units(id),
    region_code           VARCHAR(16),
    legal_entity_id       UUID REFERENCES org_units(id),
    acceptance_mode       VARCHAR(24) NOT NULL DEFAULT 'DIRECT'
                          CHECK (acceptance_mode IN ('DIRECT','ACCEPT_REQUIRED')),
    assignment_mode       VARCHAR(24) NOT NULL DEFAULT 'PULL'
                          CHECK (assignment_mode IN ('PULL','ROUND_ROBIN','SKILL_BASED')),
    cleared_barrier_tags  TEXT[] NOT NULL DEFAULT '{}',
    max_sensitivity_tier  VARCHAR(24) NOT NULL DEFAULT 'CONFIDENTIAL',
    business_calendar_code VARCHAR(32) NOT NULL DEFAULT 'GLOBAL',
    active                BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE team_memberships (
    user_id               UUID NOT NULL REFERENCES users(id),
    team_id               UUID NOT NULL REFERENCES teams(id),
    is_primary            BOOLEAN NOT NULL DEFAULT FALSE,
    member_role           VARCHAR(24) NOT NULL CHECK (member_role IN ('MEMBER','LEAD','MANAGER')),
    PRIMARY KEY (user_id, team_id)
);

CREATE TABLE queue_access_grants (
    id                    UUID PRIMARY KEY,
    queue_id              UUID NOT NULL REFERENCES work_queues(id),
    principal_type        VARCHAR(16) NOT NULL CHECK (principal_type IN ('TEAM','USER')),
    principal_id          UUID NOT NULL,
    queue_role            VARCHAR(24) NOT NULL CHECK (queue_role IN ('WORKER','CHECKER','LEAD','WATCHER')),
    UNIQUE (queue_id, principal_type, principal_id, queue_role)
);

CREATE TABLE roles (
    id                    UUID PRIMARY KEY,
    code                  VARCHAR(64) NOT NULL UNIQUE,
    name                  VARCHAR(160) NOT NULL,
    permissions           TEXT[] NOT NULL DEFAULT '{}'
);

CREATE TABLE role_assignments (
    id                    UUID PRIMARY KEY,
    user_id               UUID NOT NULL REFERENCES users(id),
    role_id               UUID NOT NULL REFERENCES roles(id),
    scope_org_unit_id     UUID REFERENCES org_units(id),
    scope_level           VARCHAR(16) NOT NULL DEFAULT 'SELF'
                          CHECK (scope_level IN ('SELF','EXACT','SUBTREE')),
    allowed_legal_entities UUID[] NOT NULL DEFAULT '{}',
    allowed_product_codes TEXT[] NOT NULL DEFAULT '{}',
    valid_from            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_to              TIMESTAMPTZ
);
CREATE INDEX idx_role_assignments_user ON role_assignments (user_id);

CREATE TABLE information_barriers (
    code                  VARCHAR(64) PRIMARY KEY,
    name                  VARCHAR(200) NOT NULL,
    description           TEXT,
    active                BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE user_barrier_clearances (
    id                    UUID PRIMARY KEY,
    user_id               UUID NOT NULL REFERENCES users(id),
    barrier_code          VARCHAR(64) NOT NULL REFERENCES information_barriers(code),
    ticket_ref            VARCHAR(100),
    justification         TEXT NOT NULL,
    granted_by_user_id    UUID NOT NULL,
    valid_from            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    valid_until           TIMESTAMPTZ,
    revoked_at            TIMESTAMPTZ
);
CREATE INDEX idx_barrier_active ON user_barrier_clearances (user_id, barrier_code)
    WHERE revoked_at IS NULL;

CREATE TABLE delegations (
    id                    UUID PRIMARY KEY,
    delegator_user_id     UUID NOT NULL REFERENCES users(id),
    delegate_user_id      UUID NOT NULL REFERENCES users(id),
    scope_queue_ids       UUID[] NOT NULL DEFAULT '{}',
    valid_from            TIMESTAMPTZ NOT NULL,
    valid_to              TIMESTAMPTZ NOT NULL,
    revoked_at            TIMESTAMPTZ,
    CHECK (delegator_user_id <> delegate_user_id),
    CHECK (valid_to > valid_from)
);

-- =============================================================================
-- DATABASE 2: catalog_db  (Owner: catalog-config-service, Role: svc_catalog)
-- =============================================================================

CREATE TABLE request_types (
    code                             VARCHAR(64) PRIMARY KEY,
    title                            VARCHAR(200) NOT NULL,
    description                      TEXT,
    asset_class_code                 VARCHAR(48) NOT NULL,
    default_sensitivity_tier         VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    default_barrier_tags             TEXT[] NOT NULL DEFAULT '{}',
    active_form_schema_version_id    UUID,
    active_workflow_template_ver_id  UUID,
    active                           BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE form_schema_versions (
    id                    UUID PRIMARY KEY,
    request_type_code     VARCHAR(64) NOT NULL REFERENCES request_types(code),
    version_number        INTEGER NOT NULL,
    status                VARCHAR(20) NOT NULL CHECK (status IN ('DRAFT','REVIEW','PUBLISHED','DEPRECATED')),
    schema_document       JSONB NOT NULL,
    checksum_sha256       CHAR(64),
    authored_by_user_id   UUID NOT NULL,
    reviewed_by_user_id   UUID,
    published_at          TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (request_type_code, version_number),
    CHECK (status <> 'PUBLISHED' OR (reviewed_by_user_id IS NOT NULL AND reviewed_by_user_id <> authored_by_user_id))
);

CREATE TABLE workflow_template_versions (
    id                    UUID PRIMARY KEY,
    request_type_code     VARCHAR(64) NOT NULL REFERENCES request_types(code),
    version_number        INTEGER NOT NULL,
    status                VARCHAR(20) NOT NULL CHECK (status IN ('DRAFT','REVIEW','PUBLISHED','DEPRECATED')),
    template_document     JSONB NOT NULL,
    checksum_sha256       CHAR(64),
    authored_by_user_id   UUID NOT NULL,
    reviewed_by_user_id   UUID,
    published_at          TIMESTAMPTZ,
    UNIQUE (request_type_code, version_number)
);

CREATE TABLE sla_policies (
    id                    UUID PRIMARY KEY,
    code                  VARCHAR(64) NOT NULL UNIQUE,
    business_calendar_code VARCHAR(32) NOT NULL,
    priority_targets_json JSONB NOT NULL, -- e.g. {"CRITICAL":{"slaHours":2,"olaHours":1},"HIGH":{"slaHours":4}}
    pause_on_awaiting_client BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE routing_rules (
    id                    UUID PRIMARY KEY,
    request_type_code     VARCHAR(64) NOT NULL REFERENCES request_types(code),
    priority_order        INTEGER NOT NULL,
    is_catch_all          BOOLEAN NOT NULL DEFAULT FALSE,
    condition_ast         JSONB NOT NULL,
    target_queue_id       UUID NOT NULL,
    target_team_id        UUID NOT NULL,
    target_org_id         UUID NOT NULL,
    sla_policy_id         UUID NOT NULL REFERENCES sla_policies(id),
    auto_barrier_tags     TEXT[] NOT NULL DEFAULT '{}',
    auto_watcher_user_ids UUID[] NOT NULL DEFAULT '{}',
    active                BOOLEAN NOT NULL DEFAULT TRUE,
    UNIQUE (request_type_code, priority_order)
);

-- =============================================================================
-- DATABASE 3: request_db  (Owner: request-service, Role: svc_request)
-- =============================================================================

CREATE TABLE service_requests (
    id                         UUID NOT NULL,
    request_number             VARCHAR(32) NOT NULL,
    request_type_code          VARCHAR(64) NOT NULL,
    asset_class_code           VARCHAR(48) NOT NULL,
    form_schema_version_id     UUID NOT NULL,
    workflow_template_ver_id   UUID,
    title                      VARCHAR(240) NOT NULL,
    status                     VARCHAR(32) NOT NULL
                               CHECK (status IN ('DRAFT','SUBMITTED','TRIAGED','IN_PROGRESS','AWAITING_CLIENT','AWAITING_VERIFICATION','ON_HOLD','RESOLVED','CLOSED','CANCELLED','REJECTED')),
    acceptance_status          VARCHAR(24) NOT NULL DEFAULT 'NONE'
                               CHECK (acceptance_status IN ('NONE','PENDING_ACCEPTANCE','ACCEPTED')),
    priority                   VARCHAR(16) NOT NULL CHECK (priority IN ('LOW','MEDIUM','HIGH','CRITICAL')),
    requester_user_id          UUID NOT NULL,
    requester_org_id           UUID NOT NULL,
    owner_org_id               UUID NOT NULL,
    owner_team_id              UUID NOT NULL,
    owner_queue_id             UUID NOT NULL,
    assignee_user_id           UUID,
    previous_owner_team_ids    UUID[] NOT NULL DEFAULT '{}',
    visited_queue_ids          UUID[] NOT NULL DEFAULT '{}',
    matched_routing_rule_id    UUID,
    -- Promoted financial-services columns for fast indexed queue filtering
    legal_entity_id            UUID NOT NULL,
    region_code                VARCHAR(16),
    counterparty_id            VARCHAR(128),
    trade_id                   VARCHAR(128),
    isin                       VARCHAR(32),
    cusip                      VARCHAR(32),
    settlement_date            DATE,
    value_date                 DATE,
    currency                   CHAR(3),
    notional_amount            NUMERIC(24,6),
    settlement_venue           VARCHAR(32),
    ccp_venue                  VARCHAR(32),
    -- Dynamic product payload validated against pinned form_schema_version_id
    payload_jsonb              JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- Security & barriers
    sensitivity_tier           VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags               TEXT[] NOT NULL DEFAULT '{}',
    -- Reassignment & SLA tracking
    reassignment_count         INTEGER NOT NULL DEFAULT 0,
    ping_pong_alert            BOOLEAN NOT NULL DEFAULT FALSE,
    escalated                  BOOLEAN NOT NULL DEFAULT FALSE,
    sla_due_at                 TIMESTAMPTZ,
    ola_due_at                 TIMESTAMPTZ,
    resolved_at                TIMESTAMPTZ,
    closed_at                  TIMESTAMPTZ,
    row_version                INTEGER NOT NULL DEFAULT 1,
    created_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

CREATE INDEX idx_sr_queue_status_sla ON service_requests (owner_queue_id, status, sla_due_at);
CREATE INDEX idx_sr_assignee ON service_requests (assignee_user_id, status) WHERE assignee_user_id IS NOT NULL;
CREATE INDEX idx_sr_trade_id ON service_requests (trade_id) WHERE trade_id IS NOT NULL;
CREATE INDEX idx_sr_isin ON service_requests (isin) WHERE isin IS NOT NULL;
CREATE INDEX idx_sr_barriers_gin ON service_requests USING GIN (barrier_tags);
CREATE INDEX idx_sr_payload_gin ON service_requests USING GIN (payload_jsonb jsonb_path_ops);

-- Defense-in-depth Row-Level Security template (activated when app sets session GUCs)
ALTER TABLE service_requests ENABLE ROW LEVEL SECURITY;
CREATE POLICY sr_barrier_isolation ON service_requests
    USING (
        current_setting('app.compliance_override', true) = 'true'
        OR barrier_tags <@ COALESCE(string_to_array(NULLIF(current_setting('app.cleared_barriers', true), ''), ','), '{}'::text[])
    );

CREATE TABLE request_assignment_history (
    id                    UUID PRIMARY KEY,
    request_id            UUID NOT NULL,
    event_kind            VARCHAR(24) NOT NULL CHECK (event_kind IN ('INITIAL_ROUTE','CLAIM','RELEASE','REASSIGN','ACCEPT_HANDOFF')),
    from_queue_id         UUID,
    from_team_id          UUID,
    from_assignee_id      UUID,
    to_queue_id           UUID NOT NULL,
    to_team_id            UUID NOT NULL,
    to_assignee_id        UUID,
    reason_code           VARCHAR(48),
    handoff_note          TEXT,
    task_cascade_policy   VARCHAR(32),
    actor_user_id         UUID NOT NULL,
    on_behalf_of_user_id  UUID,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_rah_request ON request_assignment_history (request_id, created_at DESC);

CREATE TABLE request_comments (
    id                    UUID PRIMARY KEY,
    request_id            UUID NOT NULL,
    author_user_id        UUID NOT NULL,
    visibility            VARCHAR(20) NOT NULL CHECK (visibility IN ('PUBLIC','INTERNAL_OPS')),
    body                  TEXT NOT NULL,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =============================================================================
-- DATABASE 4: workflow_db  (Owner: workflow-task-service, Role: svc_workflow)
-- =============================================================================

CREATE TABLE workflow_instances (
    id                       UUID PRIMARY KEY,
    request_id               UUID NOT NULL UNIQUE,
    template_version_id      UUID NOT NULL,
    temporal_workflow_id     VARCHAR(160) NOT NULL UNIQUE,
    temporal_run_id          VARCHAR(160),
    status                   VARCHAR(24) NOT NULL CHECK (status IN ('ACTIVE','WAITING_EXTERNAL','COMPLETED','CANCELLED','FAILED')),
    started_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at             TIMESTAMPTZ
);

CREATE TABLE task_instances (
    id                        UUID PRIMARY KEY,
    task_number               VARCHAR(32) NOT NULL UNIQUE,
    workflow_id               UUID NOT NULL REFERENCES workflow_instances(id),
    request_id                UUID NOT NULL,
    task_code                 VARCHAR(64) NOT NULL,
    title                     VARCHAR(240) NOT NULL,
    task_type                 VARCHAR(32) NOT NULL
                              CHECK (task_type IN ('ACTION','CLIENT_DOC_COLLECTION','DOC_VERIFICATION','FOUR_EYES_APPROVAL','EXTERNAL_SYSTEM_UPDATE','RECONCILIATION','NOTIFICATION_STEP')),
    status                    VARCHAR(24) NOT NULL
                              CHECK (status IN ('PENDING_DEPS','READY','IN_PROGRESS','WAITING_EXTERNAL','BLOCKED','COMPLETED','REJECTED','SKIPPED','CANCELLED')),
    owner_org_id              UUID NOT NULL,
    owner_team_id             UUID NOT NULL,
    owner_queue_id            UUID NOT NULL,
    assignee_user_id          UUID,
    completed_by_user_id      UUID,
    completed_on_behalf_of    UUID,
    distinct_from_task_codes  TEXT[] NOT NULL DEFAULT '{}',
    required_document_types   TEXT[] NOT NULL DEFAULT '{}',
    barrier_tags              TEXT[] NOT NULL DEFAULT '{}',
    external_confirmation_ref VARCHAR(128),
    output_payload            JSONB NOT NULL DEFAULT '{}'::jsonb,
    attempt_number            INTEGER NOT NULL DEFAULT 1,
    required_before_closure   BOOLEAN NOT NULL DEFAULT TRUE,
    due_at                    TIMESTAMPTZ,
    completed_at              TIMESTAMPTZ,
    row_version               INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_task_queue_status ON task_instances (owner_queue_id, status, due_at);
CREATE INDEX idx_task_request ON task_instances (request_id);

CREATE TABLE task_dependencies (
    predecessor_task_id       UUID NOT NULL REFERENCES task_instances(id),
    successor_task_id         UUID NOT NULL REFERENCES task_instances(id),
    PRIMARY KEY (predecessor_task_id, successor_task_id),
    CHECK (predecessor_task_id <> successor_task_id)
);

CREATE TABLE task_approvals (
    id                        UUID PRIMARY KEY,
    task_id                   UUID NOT NULL REFERENCES task_instances(id),
    decision                  VARCHAR(16) NOT NULL CHECK (decision IN ('APPROVED','REJECTED')),
    maker_user_ids            UUID[] NOT NULL DEFAULT '{}',
    checker_user_id           UUID NOT NULL,
    checker_on_behalf_of      UUID,
    reason_code               VARCHAR(64),
    note                      TEXT,
    decided_at                TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- Hard DB-layer Segregation of Duties guard
    CHECK (NOT (checker_user_id = ANY(maker_user_ids))),
    CHECK (checker_on_behalf_of IS NULL OR NOT (checker_on_behalf_of = ANY(maker_user_ids)))
);

-- =============================================================================
-- DATABASE 5: document_db  (Owner: document-service, Role: svc_document)
-- =============================================================================

CREATE TABLE documents (
    id                        UUID PRIMARY KEY,
    request_id                UUID NOT NULL,
    task_id                   UUID,
    source_channel            VARCHAR(32) NOT NULL DEFAULT 'INTERNAL_UI'
                              CHECK (source_channel IN ('INTERNAL_UI','CLIENT_ONETIME_LINK','EMAIL_INTAKE')),
    upload_link_id            UUID,
    document_type             VARCHAR(64) NOT NULL,
    file_name                 VARCHAR(255) NOT NULL,
    content_type              VARCHAR(128) NOT NULL,
    size_bytes                BIGINT NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 52428800),
    sha256_hex                CHAR(64) NOT NULL,
    object_key                VARCHAR(512) NOT NULL UNIQUE,
    version_number            INTEGER NOT NULL DEFAULT 1,
    supersedes_document_id    UUID REFERENCES documents(id),
    scan_status               VARCHAR(24) NOT NULL
                              CHECK (scan_status IN ('UPLOAD_INTENT','PENDING_SCAN','CLEAN','QUARANTINED','SCAN_FAILED','EXPIRED')),
    verification_status       VARCHAR(24) NOT NULL DEFAULT 'PENDING'
                              CHECK (verification_status IN ('NOT_REQUIRED','PENDING','VERIFIED','REJECTED','SUPERSEDED')),
    verification_checklist    JSONB,
    verified_by_user_id       UUID,
    verified_at               TIMESTAMPTZ,
    rejection_reason          TEXT,
    sensitivity_tier          VARCHAR(24) NOT NULL DEFAULT 'PUBLIC_INTERNAL',
    barrier_tags              TEXT[] NOT NULL DEFAULT '{}',
    legal_hold                BOOLEAN NOT NULL DEFAULT FALSE,
    retention_until           DATE,
    uploaded_by_user_id       UUID,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_docs_request ON documents (request_id, verification_status);

CREATE TABLE client_upload_links (
    id                        UUID PRIMARY KEY,
    token_hash                CHAR(64) NOT NULL UNIQUE, -- SHA-256 of raw 256-bit capability token
    request_id                UUID NOT NULL,
    request_number_label      VARCHAR(32) NOT NULL,     -- minimal safe label shown on public upload page
    task_id                   UUID,
    allowed_document_types    TEXT[] NOT NULL,
    max_files                 INTEGER NOT NULL DEFAULT 1 CHECK (max_files BETWEEN 1 AND 5),
    used_count                INTEGER NOT NULL DEFAULT 0,
    recipient_hint            VARCHAR(160),
    created_by_user_id        UUID NOT NULL,
    expires_at                TIMESTAMPTZ NOT NULL,
    revoked_at                TIMESTAMPTZ,
    consumed_at               TIMESTAMPTZ,
    created_at                TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (used_count <= max_files)
);
CREATE INDEX idx_upload_links_request ON client_upload_links (request_id);

-- =============================================================================
-- DATABASE 6: notification_db  (Owner: notification-service, Role: svc_notification)
-- =============================================================================

CREATE TABLE notifications (
    id                    UUID NOT NULL,
    recipient_user_id     UUID NOT NULL,
    event_id              UUID NOT NULL,
    event_type            VARCHAR(96) NOT NULL,
    severity              VARCHAR(16) NOT NULL CHECK (severity IN ('INFO','WARNING','CRITICAL')),
    title                 VARCHAR(240) NOT NULL,
    body                  TEXT NOT NULL,
    resource_type         VARCHAR(32),
    resource_id           UUID,
    is_read               BOOLEAN NOT NULL DEFAULT FALSE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);
CREATE INDEX idx_notif_user_unread ON notifications (recipient_user_id, created_at DESC) WHERE is_read = FALSE;

-- =============================================================================
-- DATABASE 7: audit_db  (Owner: audit-service, Role: svc_audit — INSERT/SELECT ONLY!)
-- =============================================================================

CREATE TABLE audit_events (
    id                    UUID NOT NULL,
    partition_month       CHAR(7) NOT NULL, -- e.g. '2026-12'
    sequence_no           BIGINT NOT NULL,
    event_id              UUID NOT NULL,
    event_type            VARCHAR(96) NOT NULL,
    source_service        VARCHAR(64) NOT NULL,
    actor_user_id         UUID NOT NULL,
    on_behalf_of_user_id  UUID,
    actor_org_id          UUID,
    resource_type         VARCHAR(48) NOT NULL,
    resource_id           VARCHAR(128),
    outcome               VARCHAR(16) NOT NULL CHECK (outcome IN ('ALLOW','DENY','SUCCESS','FAILURE')),
    sensitivity_tier      VARCHAR(24) NOT NULL,
    barrier_tags          TEXT[] NOT NULL DEFAULT '{}',
    diff_summary          JSONB, -- PII/MNPI masked or hashed
    correlation_id        UUID NOT NULL,
    occurred_at           TIMESTAMPTZ NOT NULL,
    prev_entry_hash       CHAR(64) NOT NULL,
    entry_hash            CHAR(64) NOT NULL,
    PRIMARY KEY (id, occurred_at),
    UNIQUE (partition_month, sequence_no, occurred_at)
) PARTITION BY RANGE (occurred_at);

CREATE INDEX idx_audit_resource ON audit_events (resource_type, resource_id, occurred_at DESC);
CREATE INDEX idx_audit_actor ON audit_events (actor_user_id, occurred_at DESC);
CREATE INDEX idx_audit_denials ON audit_events (occurred_at DESC) WHERE outcome = 'DENY';

-- Append-only DB role enforcement:
-- REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM svc_audit;
-- GRANT SELECT, INSERT ON audit_events TO svc_audit;

-- =============================================================================
-- DATABASE 8: identity_db  (Owner: identity-auth-service, Role: svc_identity)
-- Dev/local OIDC provider state only — replaced completely by Corp SSO in prod.
-- =============================================================================

CREATE TABLE oauth_clients (
    client_id             VARCHAR(100) PRIMARY KEY,
    client_secret_hash    VARCHAR(255),
    redirect_uris         TEXT[] NOT NULL,
    allowed_grants        TEXT[] NOT NULL,
    allowed_scopes        TEXT[] NOT NULL,
    active                BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE signing_keys (
    kid                   VARCHAR(64) PRIMARY KEY,
    alg                   VARCHAR(16) NOT NULL DEFAULT 'RS256',
    public_jwk            JSONB NOT NULL,
    private_key_encrypted BYTEA NOT NULL,
    active                BOOLEAN NOT NULL DEFAULT TRUE,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    retires_at            TIMESTAMPTZ
);

CREATE TABLE refresh_tokens (
    token_hash            CHAR(64) PRIMARY KEY,
    subject               VARCHAR(200) NOT NULL,
    client_id             VARCHAR(100) NOT NULL REFERENCES oauth_clients(client_id),
    session_id            UUID NOT NULL,
    expires_at            TIMESTAMPTZ NOT NULL,
    revoked_at            TIMESTAMPTZ
);

CREATE TABLE dev_personas (
    persona_id            VARCHAR(64) PRIMARY KEY,
    subject               VARCHAR(200) NOT NULL UNIQUE,
    employee_id           VARCHAR(64) NOT NULL,
    email                 VARCHAR(255) NOT NULL,
    display_name          VARCHAR(200) NOT NULL,
    idp_groups            TEXT[] NOT NULL DEFAULT '{}',
    description           TEXT
);
