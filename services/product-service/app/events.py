"""CloudEvents outbox helper for product-service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import SERVICE_NAME


async def emit_product_event(
    session: AsyncSession,
    *,
    event_type: str,
    product_id: str,
    actor_user_id: str,
    correlation_id: str,
    tenant_id: str,
    aggregate_version: int,
    data: dict[str, Any],
) -> None:
    env = build_cloudevent(
        source_service=SERVICE_NAME,
        event_type=event_type,
        subject=f"product/{product_id}",
        actor_user_id=actor_user_id,
        correlation_id=correlation_id,
        tenant_id=tenant_id,
        aggregate_version=aggregate_version,
        data=data,
    )
    await enqueue_outbox_event(
        session,
        aggregate_type="product",
        aggregate_id=product_id,
        aggregate_version=aggregate_version,
        envelope=env,
    )
