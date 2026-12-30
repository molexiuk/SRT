"""CloudEvents outbox helper and shared crosswalk repository functions (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import SERVICE_NAME
from app.schemas import ExternalRefInput
from app.serializers import serialize_ext_ref


def is_uuid(val: str) -> bool:
    try:
        uuid.UUID(val)
        return True
    except ValueError:
        return False


async def emit_customer_event(
    session: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    actor_user_id: str,
    correlation_id: str,
    tenant_id: str,
    aggregate_version: int,
    data: dict[str, Any],
) -> None:
    env = build_cloudevent(
        source_service=SERVICE_NAME,
        event_type=event_type,
        subject=f"{aggregate_type}/{aggregate_id}",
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


async def load_ext_refs(
    session: AsyncSession, entity_kind: str, entity_id: str, *, tenant_id: str
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM customer_external_refs "
                "WHERE tenant_id = CAST(:tid AS UUID) AND entity_kind = :ek AND entity_id = :eid "
                "ORDER BY master_system, external_id"
            ),
            {"tid": tenant_id, "ek": entity_kind, "eid": entity_id},
        )
    ).mappings().all()
    return [serialize_ext_ref(r) for r in rows]


async def insert_ext_ref(
    session: AsyncSession, *, tenant_id: str, entity_kind: str, entity_id: str, ref: ExternalRefInput
) -> dict[str, Any]:
    rrow = (
        await session.execute(
            text(
                """
                INSERT INTO customer_external_refs (
                    tenant_id, id, entity_kind, entity_id, master_system, external_id,
                    sync_status, master_deep_link, metadata_json
                ) VALUES (CAST(:tid AS UUID), :id, :ek, :eid, :msys, :ext_id, :sstat, :dlink, CAST(:meta AS JSONB))
                RETURNING *
                """
            ),
            {
                "tid": tenant_id,
                "id": str(uuid.uuid4()),
                "ek": entity_kind,
                "eid": entity_id,
                "msys": ref.masterSystem.upper(),
                "ext_id": ref.externalId,
                "sstat": ref.syncStatus,
                "dlink": ref.masterDeepLink,
                "meta": json.dumps(ref.metadata),
            },
        )
    ).mappings().one()
    return serialize_ext_ref(rrow)
