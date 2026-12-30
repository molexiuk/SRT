"""CloudEvents outbox helper for workflow-task-service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import SERVICE_NAME, SYSTEM_ACTOR_ID


async def emit_workflow_event(
    session: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    request_id: str,
    actor_user_id: str | None,
    correlation_id: str,
    tenant_id: str | None = None,
    aggregate_version: int = 1,
    sensitivity: str = "PUBLIC_INTERNAL",
    barrier_tags: list[str] | None = None,
    data: dict[str, Any],
) -> None:
    env = build_cloudevent(
        source_service=SERVICE_NAME,
        event_type=event_type,
        subject=f"request/{request_id}",
        actor_user_id=actor_user_id or SYSTEM_ACTOR_ID,
        correlation_id=correlation_id,
        tenant_id=tenant_id,
        aggregate_version=aggregate_version,
        sensitivity=sensitivity,
        barrier_tags=barrier_tags or [],
        data=data,
    )
    await enqueue_outbox_event(
        session,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_version=aggregate_version,
        envelope=env,
    )
