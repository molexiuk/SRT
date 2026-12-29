"""Configuration and domain constants for request-service."""

from __future__ import annotations

import os

SERVICE_NAME = "request-service"
SERVICE_TITLE = "SRT Request Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_request:dev_request_pw@postgres:5432/request_db"
)
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-config-service:8103").rstrip("/")
CUSTOMER_URL = os.getenv("CUSTOMER_URL", "http://customer-service:8109").rstrip("/")
TRADING_REQUEST_TYPES = frozenset({"CM.SETTLEMENT_FAIL", "CM.CLEARING_BREAK"})
RMQ_QUEUE = "q.request.workflow-events.v1"
RMQ_BINDING_KEYS = ["workflow.instance.#", "workflow.task.#", "workflow.sla.#"]

ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"SUBMITTED", "CANCELLED"},
    "SUBMITTED": {"TRIAGED", "IN_PROGRESS", "AWAITING_CLIENT", "AWAITING_VERIFICATION", "ON_HOLD", "CANCELLED"},
    "TRIAGED": {"IN_PROGRESS", "AWAITING_CLIENT", "AWAITING_VERIFICATION", "ON_HOLD", "CANCELLED"},
    "IN_PROGRESS": {"AWAITING_CLIENT", "AWAITING_VERIFICATION", "ON_HOLD", "RESOLVED", "CANCELLED"},
    "AWAITING_CLIENT": {"IN_PROGRESS", "AWAITING_VERIFICATION", "ON_HOLD", "CANCELLED"},
    "AWAITING_VERIFICATION": {"IN_PROGRESS", "AWAITING_CLIENT", "RESOLVED", "REJECTED"},
    "ON_HOLD": {"IN_PROGRESS", "AWAITING_CLIENT", "CANCELLED"},
    "RESOLVED": {"CLOSED", "IN_PROGRESS"},
    "CLOSED": {"IN_PROGRESS"},
    "REJECTED": {"IN_PROGRESS", "CANCELLED"},
    "CANCELLED": set(),
}
