"""Configuration for workflow-task-service."""

from __future__ import annotations

import os

SERVICE_NAME = "workflow-task-service"
SERVICE_TITLE = "SRT Workflow & Task Service (Temporal)"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_workflow:dev_workflow_pw@postgres:5432/workflow_db"
)
CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-config-service:8103").rstrip("/")
OIDC_ISSUER = os.getenv("OIDC_ISSUER", "http://identity-auth-service:8101").rstrip("/")
TEMPORAL_HOST = os.getenv("TEMPORAL_HOST", "temporal:7233")
TEMPORAL_NAMESPACE = os.getenv("TEMPORAL_NAMESPACE", "default")
TEMPORAL_TASK_QUEUE = os.getenv("TEMPORAL_TASK_QUEUE", "srt-workflow-tasks")
RMQ_QUEUE = "q.workflow.domain-events.v1"
RMQ_BINDING_KEYS = [
    "request.case.created.v1",
    "request.case.reassigned.v1",
    "document.file.verified.v1",
    "document.file.rejected.v1",
]
SYSTEM_ACTOR_ID = "00000000-0000-0000-0000-000000000000"
