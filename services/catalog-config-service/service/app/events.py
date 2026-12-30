"""CloudEvents outbox helper for catalog-config-service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import SERVICE_NAME


async def emit_catalog_event(
    session: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    subject_code: str,
    actor_user_id: str,
    correlation_id: str,
    tenant_id: str,
    aggregate_version: int = 1,
    data: dict[str, Any],
) -> None:
    env = build_cloudevent(
        source_service=SERVICE_NAME,
        event_type=event_type,
        subject=f"catalog/{subject_code}",
        actor_user_id=actor_user_id,
        correlation_id=correlation_id,
        tenant_id=tenant_id,
        aggregate_version=aggregate_version,
        data=data,
    )
    await enqueue_outbox_event(
        session,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_version=aggregate_version,
        envelope=env,
    )
