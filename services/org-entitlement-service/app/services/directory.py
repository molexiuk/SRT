"""Org units and work queues directory queries (tenant-scoped)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import DEFAULT_TENANT_ID

from app.config import SENSITIVITY_TIERS


async def list_queues(
    session: AsyncSession,
    search: str | None = None,
    *,
    include_inactive: bool = False,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT q.id, q.code, q.name, q.team_id, t.name AS team_name,
                       q.org_unit_id, o.code AS org_unit_code, q.region_code, q.legal_entity_id,
                       le.code AS legal_entity_code,
                       q.acceptance_mode, q.assignment_mode, q.business_calendar_code,
                       q.cleared_barrier_tags, q.max_sensitivity_tier, q.active
                FROM work_queues q
                JOIN teams t ON t.id = q.team_id AND t.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN org_units o ON o.id = q.org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN org_units le ON le.id = q.legal_entity_id AND le.tenant_id = CAST(:tid AS UUID)
                WHERE q.tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:inc AS BOOLEAN) = TRUE OR q.active = TRUE)
                  AND (CAST(:s AS TEXT) IS NULL OR q.name ILIKE '%' || CAST(:s AS TEXT) || '%' OR q.code ILIKE '%' || CAST(:s AS TEXT) || '%')
                ORDER BY q.code
                """
            ),
            {"s": search, "inc": include_inactive, "tid": tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "code": r["code"],
                "name": r["name"],
                "teamId": str(r["team_id"]),
                "teamName": r["team_name"],
                "orgUnitId": str(r["org_unit_id"]),
                "orgUnitCode": r["org_unit_code"],
                "regionCode": r["region_code"],
                "legalEntityId": str(r["legal_entity_id"]) if r["legal_entity_id"] else None,
                "legalEntityCode": r["legal_entity_code"],
                "acceptanceMode": r["acceptance_mode"],
                "assignmentMode": r["assignment_mode"],
                "businessCalendarCode": r["business_calendar_code"],
                "clearedBarrierTags": list(r["cleared_barrier_tags"] or []),
                "maxSensitivityTier": r["max_sensitivity_tier"],
                "active": bool(r["active"]),
            }
            for r in rows
        ]
    }


async def list_org_units(
    session: AsyncSession,
    *,
    include_inactive: bool = False,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT o.id, o.code, o.name, o.node_type, o.parent_id, o.legal_entity_id,
                       le.code AS legal_entity_code, o.region_code, o.timezone,
                       o.default_barrier_tags, o.active
                FROM org_units o
                LEFT JOIN org_units le ON le.id = o.legal_entity_id AND le.tenant_id = CAST(:tid AS UUID)
                WHERE o.tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:inc AS BOOLEAN) = TRUE OR o.active = TRUE)
                ORDER BY o.node_type, o.code
                """
            ),
            {"inc": include_inactive, "tid": tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "code": r["code"],
                "name": r["name"],
                "nodeType": r["node_type"],
                "parentId": str(r["parent_id"]) if r["parent_id"] else None,
                "legalEntityId": str(r["legal_entity_id"]) if r["legal_entity_id"] else None,
                "legalEntityCode": r["legal_entity_code"],
                "regionCode": r["region_code"],
                "timezone": r["timezone"],
                "defaultBarrierTags": list(r["default_barrier_tags"] or []),
                "active": bool(r["active"]),
            }
            for r in rows
        ]
    }


def lookup_sensitivity_tiers(q: str | None = None, limit: int = 50) -> dict[str, Any]:
    items = [
        {
            "value": t["code"],
            "label": t["label"],
            "meta": {"rank": t["rank"]},
        }
        for t in SENSITIVITY_TIERS
    ]
    if q and q.strip():
        ql = q.strip().lower()
        items = [i for i in items if ql in i["value"].lower() or ql in i["label"].lower()]
    return {"items": items[: max(1, min(limit, 100))]}


async def lookup_org_units(
    session: AsyncSession,
    *,
    node_type: str | None = None,
    q: str | None = None,
    limit: int = 50,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> dict[str, Any]:
    nt = node_type.strip().upper() if node_type and node_type.strip() else None
    ql = q.strip() if q and q.strip() else None
    rows = (
        await session.execute(
            text(
                """
                SELECT id, code, name, node_type, region_code, legal_entity_id
                FROM org_units
                WHERE tenant_id = CAST(:tid AS UUID) AND active = TRUE
                  AND (CAST(:nt AS VARCHAR) IS NULL OR node_type = CAST(:nt AS VARCHAR))
                  AND (
                      CAST(:q AS TEXT) IS NULL
                      OR name ILIKE '%' || CAST(:q AS TEXT) || '%'
                      OR code ILIKE '%' || CAST(:q AS TEXT) || '%'
                      OR COALESCE(region_code, '') ILIKE '%' || CAST(:q AS TEXT) || '%'
                  )
                ORDER BY name, code
                LIMIT :lim
                """
            ),
            {"tid": tenant_id, "nt": nt, "q": ql, "lim": max(1, min(limit, 100))},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": str(r["id"]),
                "label": f"{r['name']} — {r['code']}",
                "meta": {
                    "code": r["code"],
                    "nodeType": r["node_type"],
                    "regionCode": r["region_code"],
                    "legalEntityId": str(r["legal_entity_id"]) if r["legal_entity_id"] else None,
                },
            }
            for r in rows
        ]
    }


async def lookup_roles(
    session: AsyncSession,
    *,
    q: str | None = None,
    limit: int = 50,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> dict[str, Any]:
    ql = q.strip() if q and q.strip() else None
    rows = (
        await session.execute(
            text(
                """
                SELECT id, code, name, permissions
                FROM roles
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND (
                      CAST(:q AS TEXT) IS NULL
                      OR name ILIKE '%' || CAST(:q AS TEXT) || '%'
                      OR code ILIKE '%' || CAST(:q AS TEXT) || '%'
                  )
                ORDER BY code
                LIMIT :lim
                """
            ),
            {"tid": tenant_id, "q": ql, "lim": max(1, min(limit, 100))},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": r["code"],
                "label": f"{r['name']} ({r['code']})",
                "meta": {
                    "id": str(r["id"]),
                    "name": r["name"],
                    "permissionCount": len(r["permissions"] or []),
                },
            }
            for r in rows
        ]
    }


async def lookup_users(
    session: AsyncSession,
    *,
    q: str | None = None,
    limit: int = 50,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> dict[str, Any]:
    ql = q.strip() if q and q.strip() else None
    rows = (
        await session.execute(
            text(
                """
                SELECT u.id, u.display_name, u.email, u.employee_id, o.code AS org_unit_code
                FROM users u
                JOIN tenant_memberships tm ON tm.user_id = u.id AND tm.tenant_id = CAST(:tid AS UUID) AND tm.active = TRUE
                JOIN org_units o ON o.id = tm.primary_org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                WHERE u.active = TRUE
                  AND (
                      CAST(:q AS TEXT) IS NULL
                      OR u.display_name ILIKE '%' || CAST(:q AS TEXT) || '%'
                      OR u.email ILIKE '%' || CAST(:q AS TEXT) || '%'
                      OR COALESCE(u.employee_id, '') ILIKE '%' || CAST(:q AS TEXT) || '%'
                  )
                ORDER BY u.display_name, u.email
                LIMIT :lim
                """
            ),
            {"tid": tenant_id, "q": ql, "lim": max(1, min(limit, 100))},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": str(r["id"]),
                "label": f"{r['display_name']} ({r['email']})",
                "meta": {
                    "email": r["email"],
                    "employeeId": r["employee_id"],
                    "orgUnitCode": r["org_unit_code"],
                },
            }
            for r in rows
        ]
    }
