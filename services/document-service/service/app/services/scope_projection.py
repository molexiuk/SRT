"""Local async projection of parent resource ownership/classification scopes.

Eliminates synchronous HTTP coupling from document-service to request-service:
resource_scope_projections is maintained via RabbitMQ events and queried solely
inside document_db under PostgreSQL RLS.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.errors import ProblemError


def build_document_resource(
    scope_desc: dict[str, Any],
    *,
    doc_row: Any = None,
    maker_user_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Combine local projected scope with document-level classification and SoD metadata."""
    res: dict[str, Any] = {
        "type": "DOCUMENT",
        "requestId": str(scope_desc["requestId"]),
        "ownerOrgId": scope_desc.get("ownerOrgId"),
        "ownerTeamId": scope_desc.get("ownerTeamId"),
        "ownerQueueId": scope_desc.get("ownerQueueId"),
        "requesterUserId": scope_desc.get("requesterUserId"),
        "watcherUserIds": list(scope_desc.get("watcherUserIds") or []),
        "legalEntityId": scope_desc.get("legalEntityId"),
        "barrierTags": list(
            set(scope_desc.get("barrierTags") or [])
            | set((doc_row.get("barrier_tags") if doc_row is not None else None) or [])
        ),
        "sensitivityTier": (
            doc_row.get("sensitivity_tier")
            if doc_row is not None and doc_row.get("sensitivity_tier")
            else scope_desc.get("sensitivityTier") or "PUBLIC_INTERNAL"
        ),
    }
    if doc_row is not None:
        res["id"] = str(doc_row["id"])
    if maker_user_ids:
        res["makerUserIds"] = maker_user_ids
    return res


async def fetch_local_scope_descriptor(
    session: AsyncSession,
    tenant_id: str,
    request_id: str,
    *,
    resource_type: str = "REQUEST",
) -> dict[str, Any]:
    """Load parent resource scope from document_db without calling any peer service."""
    row = (
        await session.execute(
            text(
                """
                SELECT * FROM resource_scope_projections
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND resource_type = :rtype
                  AND resource_id = CAST(:rid AS UUID)
                """
            ),
            {"tid": tenant_id, "rtype": resource_type, "rid": request_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(
            409,
            "ERR_RESOURCE_SCOPE_PENDING",
            "Resource scope not yet available",
            "Parent resource scope has not synchronized yet; retry shortly.",
        )
    return {
        "requestId": str(row["resource_id"]),
        "ownerOrgId": str(row["owner_org_id"]) if row["owner_org_id"] else None,
        "ownerTeamId": str(row["owner_team_id"]) if row["owner_team_id"] else None,
        "ownerQueueId": str(row["owner_queue_id"]) if row["owner_queue_id"] else None,
        "requesterUserId": str(row["requester_user_id"]) if row["requester_user_id"] else None,
        "watcherUserIds": [str(x) for x in (row["watcher_user_ids"] or [])],
        "legalEntityId": str(row["legal_entity_id"]) if row["legal_entity_id"] else None,
        "barrierTags": list(row["barrier_tags"] or []),
        "sensitivityTier": row["sensitivity_tier"] or "PUBLIC_INTERNAL",
        "status": row["status"],
    }


def _safe_uuid(val: Any) -> str | None:
    if not val:
        return None
    return str(uuid.UUID(str(val)))


async def handle_scope_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    """Idempotently project request.case.* events into resource_scope_projections."""
    etype = str(envelope.get("type") or "")
    tenant_id = envelope.get("srttenantid")
    if not tenant_id:
        raise ValueError("Scope projection event missing required srttenantid")
    tenant_uuid = str(uuid.UUID(str(tenant_id)))
    data = envelope.get("data") or {}
    req_id = _safe_uuid(data.get("requestId"))
    if not req_id:
        return
    src_ver = int(envelope.get("srtaggregateversion") or data.get("rowVersion") or 1)
    sensitivity = str(envelope.get("srtsensitivity") or data.get("sensitivityTier") or "PUBLIC_INTERNAL")
    barriers = list(envelope.get("srtbarriertags") or data.get("barrierTags") or [])

    if etype == "request.case.created.v1":
        watchers = [str(uuid.UUID(str(w))) for w in (data.get("watcherUserIds") or []) if w]
        await session.execute(
            text(
                """
                INSERT INTO resource_scope_projections (
                    tenant_id, resource_type, resource_id,
                    owner_org_id, owner_team_id, owner_queue_id,
                    requester_user_id, watcher_user_ids, legal_entity_id,
                    sensitivity_tier, barrier_tags, status, source_version, updated_at
                ) VALUES (
                    CAST(:tid AS UUID), 'REQUEST', CAST(:rid AS UUID),
                    CAST(:org AS UUID), CAST(:team AS UUID), CAST(:queue AS UUID),
                    CAST(:req_u AS UUID), CAST(:watchers AS UUID[]), CAST(:le AS UUID),
                    :sens, CAST(:barriers AS TEXT[]), 'OPEN', :ver, NOW()
                )
                ON CONFLICT (tenant_id, resource_type, resource_id) DO UPDATE SET
                    owner_org_id = COALESCE(EXCLUDED.owner_org_id, resource_scope_projections.owner_org_id),
                    owner_team_id = COALESCE(EXCLUDED.owner_team_id, resource_scope_projections.owner_team_id),
                    owner_queue_id = COALESCE(EXCLUDED.owner_queue_id, resource_scope_projections.owner_queue_id),
                    requester_user_id = COALESCE(EXCLUDED.requester_user_id, resource_scope_projections.requester_user_id),
                    watcher_user_ids = EXCLUDED.watcher_user_ids,
                    legal_entity_id = COALESCE(EXCLUDED.legal_entity_id, resource_scope_projections.legal_entity_id),
                    sensitivity_tier = EXCLUDED.sensitivity_tier,
                    barrier_tags = EXCLUDED.barrier_tags,
                    source_version = EXCLUDED.source_version,
                    updated_at = NOW()
                WHERE resource_scope_projections.source_version <= EXCLUDED.source_version
                """
            ),
            {
                "tid": tenant_uuid,
                "rid": req_id,
                "org": _safe_uuid(data.get("ownerOrgId")),
                "team": _safe_uuid(data.get("ownerTeamId")),
                "queue": _safe_uuid(data.get("ownerQueueId")),
                "req_u": _safe_uuid(data.get("requesterUserId") or envelope.get("srtactorid")),
                "watchers": watchers,
                "le": _safe_uuid(data.get("legalEntityId")),
                "sens": sensitivity,
                "barriers": barriers,
                "ver": src_ver,
            },
        )
    elif etype == "request.case.reassigned.v1":
        to_org = _safe_uuid(data.get("toOrgId"))
        to_team = _safe_uuid(data.get("toTeamId"))
        to_queue = _safe_uuid(data.get("toQueueId"))
        await session.execute(
            text(
                """
                UPDATE resource_scope_projections
                SET owner_org_id = COALESCE(CAST(:org AS UUID), owner_org_id),
                    owner_team_id = COALESCE(CAST(:team AS UUID), owner_team_id),
                    owner_queue_id = COALESCE(CAST(:queue AS UUID), owner_queue_id),
                    sensitivity_tier = :sens,
                    barrier_tags = CAST(:barriers AS TEXT[]),
                    source_version = :ver,
                    updated_at = NOW()
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND resource_type = 'REQUEST'
                  AND resource_id = CAST(:rid AS UUID)
                  AND source_version <= :ver
                """
            ),
            {
                "tid": tenant_uuid,
                "rid": req_id,
                "org": to_org,
                "team": to_team,
                "queue": to_queue,
                "sens": sensitivity,
                "barriers": barriers,
                "ver": src_ver,
            },
        )
        # Keep denormalized document & link ownership columns aligned for SQL list queries
        await session.execute(
            text(
                """
                UPDATE documents
                SET owner_org_id = COALESCE(CAST(:org AS UUID), owner_org_id),
                    owner_team_id = COALESCE(CAST(:team AS UUID), owner_team_id),
                    owner_queue_id = COALESCE(CAST(:queue AS UUID), owner_queue_id)
                WHERE tenant_id = CAST(:tid AS UUID) AND request_id = CAST(:rid AS UUID)
                """
            ),
            {"tid": tenant_uuid, "rid": req_id, "org": to_org, "team": to_team, "queue": to_queue},
        )
        await session.execute(
            text(
                """
                UPDATE client_upload_links
                SET owner_org_id = COALESCE(CAST(:org AS UUID), owner_org_id),
                    owner_team_id = COALESCE(CAST(:team AS UUID), owner_team_id),
                    owner_queue_id = COALESCE(CAST(:queue AS UUID), owner_queue_id)
                WHERE tenant_id = CAST(:tid AS UUID) AND request_id = CAST(:rid AS UUID)
                """
            ),
            {"tid": tenant_uuid, "rid": req_id, "org": to_org, "team": to_team, "queue": to_queue},
        )
    elif etype == "request.case.updated.v1":
        watchers = (
            [str(uuid.UUID(str(w))) for w in data["watcherUserIds"] if w]
            if isinstance(data.get("watcherUserIds"), list)
            else None
        )
        await session.execute(
            text(
                """
                UPDATE resource_scope_projections
                SET owner_org_id = COALESCE(CAST(:org AS UUID), owner_org_id),
                    owner_team_id = COALESCE(CAST(:team AS UUID), owner_team_id),
                    owner_queue_id = COALESCE(CAST(:queue AS UUID), owner_queue_id),
                    watcher_user_ids = COALESCE(CAST(:watchers AS UUID[]), watcher_user_ids),
                    sensitivity_tier = :sens,
                    barrier_tags = CAST(:barriers AS TEXT[]),
                    source_version = :ver,
                    updated_at = NOW()
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND resource_type = 'REQUEST'
                  AND resource_id = CAST(:rid AS UUID)
                  AND source_version <= :ver
                """
            ),
            {
                "tid": tenant_uuid,
                "rid": req_id,
                "org": _safe_uuid(data.get("ownerOrgId")),
                "team": _safe_uuid(data.get("ownerTeamId")),
                "queue": _safe_uuid(data.get("ownerQueueId")),
                "watchers": watchers,
                "sens": sensitivity,
                "barriers": barriers,
                "ver": src_ver,
            },
        )
    elif etype == "request.case.status_changed.v1":
        new_status = str(data.get("newStatus") or "OPEN")[:32]
        await session.execute(
            text(
                """
                UPDATE resource_scope_projections
                SET status = :st,
                    sensitivity_tier = :sens,
                    barrier_tags = CAST(:barriers AS TEXT[]),
                    source_version = :ver,
                    updated_at = NOW()
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND resource_type = 'REQUEST'
                  AND resource_id = CAST(:rid AS UUID)
                  AND source_version <= :ver
                """
            ),
            {
                "tid": tenant_uuid,
                "rid": req_id,
                "st": new_status,
                "sens": sensitivity,
                "barriers": barriers,
                "ver": src_ver,
            },
        )
