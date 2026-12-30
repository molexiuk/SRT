"""Configuration for audit-service."""

from __future__ import annotations

import os

SERVICE_NAME = "audit-service"
SERVICE_TITLE = "SRT Immutable Audit Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_audit:dev_audit_pw@postgres-audit:5432/audit_db"
)
GENESIS_HASH = "0" * 64
RMQ_QUEUE = "q.audit.all-events.v1"
RMQ_BINDING_KEYS = ["#"]
SYSTEM_ACTOR_ID = "00000000-0000-0000-0000-000000000000"
