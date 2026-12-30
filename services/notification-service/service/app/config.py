"""Configuration for notification-service."""

from __future__ import annotations

import os

SERVICE_NAME = "notification-service"
SERVICE_TITLE = "SRT Notification Service"
SERVICE_VERSION = "1.1.0"

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql+asyncpg://svc_notification:dev_notification_pw@postgres-notification:5432/notification_db"
)
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
SSE_CHANNEL = os.getenv("SSE_CHANNEL", "srt:sse:events")
RMQ_QUEUE = "q.notification.all-events.v1"
RMQ_BINDING_KEYS = ["request.#", "workflow.#", "document.#"]
SYSTEM_ACTOR_ID = "00000000-0000-0000-0000-000000000000"
