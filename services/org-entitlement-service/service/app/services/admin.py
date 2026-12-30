"""Admin CRUD service for org units, teams, queues, grants, roles, assignments, and delegations."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError
from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import SERVICE_NAME
from app.db import invalidate_pdp_cache
from app.schemas import (
    CreateBarrierClearanceReq,
    CreateDelegationReq,
    CreateOrgUnitReq,
    CreateQueueReq,
    CreateRoleReq,
    CreateTeamReq,
    CreateUserReq,
    QueueGrantReq,
    RoleAssignmentReq,
    TeamMemberReq,
    UpdateOrgUnitReq,
    UpdateQueueReq,
    UpdateRoleReq,
    UpdateTeamReq,
    UpdateUserReq,
)
from app.seed import ALL_PERMISSIONS


async def _emit_admin_event(
    session: AsyncSession,
    *,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    ctx: AuthContext,
    data: dict[str, Any],
) -> None:
    env = build_cloudevent(
        source_service=SERVICE_NAME,
        event_type=event_type,
        subject=f"{aggregate_type}/{aggregate_id}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=1,
        data=data,
    )
    await enqueue_outbox_event(
        session,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        aggregate_version=1,
        envelope=env,
    )


async def _rebuild_org_closure(session: AsyncSession, tenant_id: str) -> None:
    rows = (
        await session.execute(
            text("SELECT id, parent_id FROM org_units WHERE tenant_id = CAST(:tid AS UUID)"),
            {"tid": tenant_id},
        )
    ).mappings().all()
    parent_map = {str(r["id"]): (str(r["parent_id"]) if r["parent_id"] else None) for r in rows}

    # Detect cycles before writing closure table
    for oid in parent_map:
        seen: set[str] = set()
        cur: str | None = oid
        while cur is not None:
            if cur in seen:
                raise ProblemError(400, "ERR_ORG_CYCLE", "Org hierarchy cycle detected; parent cannot be a descendant.")
            seen.add(cur)
            cur = parent_map.get(cur)

    await session.execute(text("DELETE FROM org_unit_closure WHERE tenant_id = CAST(:tid AS UUID)"), {"tid": tenant_id})
    for oid in parent_map:
        cur, depth = oid, 0
        while cur is not None:
            await session.execute(
                text(
                    "INSERT INTO org_unit_closure (tenant_id, ancestor_id, descendant_id, depth) "
                    "VALUES (CAST(:tid AS UUID), :a, :d, :dep)"
                ),
                {"tid": tenant_id, "a": cur, "d": oid, "dep": depth},
            )
            cur = parent_map.get(cur)
            depth += 1


async def _bump_policy_epoch_all(session: AsyncSession, tenant_id: str) -> None:
    await session.execute(
        text("UPDATE tenant_memberships SET policy_epoch = policy_epoch + 1 WHERE tenant_id = CAST(:tid AS UUID)"),
        {"tid": tenant_id},
    )


async def _bump_policy_epoch_user(session: AsyncSession, user_id: str, tenant_id: str) -> None:
    await session.execute(
        text(
            "UPDATE tenant_memberships SET policy_epoch = policy_epoch + 1 "
            "WHERE user_id = :uid AND tenant_id = CAST(:tid AS UUID)"
        ),
        {"uid": user_id, "tid": tenant_id},
    )


def _clean_tags(tags: list[str] | None) -> list[str]:
    return sorted({t.strip().upper() for t in (tags or []) if t and t.strip()})


# ---------------------------------------------------------------------------
# Org Units
# ---------------------------------------------------------------------------
async def create_org_unit(session: AsyncSession, body: CreateOrgUnitReq, ctx: AuthContext) -> dict[str, Any]:
    oid = str(uuid.uuid4())
    code = body.code.strip().upper()
    if body.parentId:
        if not (
            await session.execute(
                text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": body.parentId, "tid": ctx.tenant_id},
            )
        ).scalar():
            raise ProblemError(400, "ERR_ORG_PARENT_NOT_FOUND", "Parent org unit not found.")
    tags = _clean_tags(body.defaultBarrierTags)
    try:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO org_units (tenant_id, id, code, name, node_type, parent_id, legal_entity_id, region_code, timezone, default_barrier_tags, active)
                    VALUES (CAST(:tid AS UUID), :id, :code, :name, :nt, :pid, :leid, :reg, :tz, CAST(:tags AS TEXT[]), TRUE)
                    RETURNING id, code, name, node_type, parent_id, legal_entity_id, region_code, timezone, default_barrier_tags, active
                    """
                ),
                {
                    "tid": ctx.tenant_id,
                    "id": oid,
                    "code": code,
                    "name": body.name.strip(),
                    "nt": body.nodeType,
                    "pid": body.parentId,
                    "leid": body.legalEntityId or (oid if body.nodeType == "LEGAL_ENTITY" else None),
                    "reg": body.regionCode.strip().upper() if body.regionCode else None,
                    "tz": body.timezone.strip() or "UTC",
                    "tags": tags,
                },
            )
        ).mappings().one()
        await _rebuild_org_closure(session, ctx.tenant_id)
        await _bump_policy_epoch_all(session, ctx.tenant_id)
        await _emit_admin_event(
            session,
            event_type="entitlement.policy.org_unit_created.v1",
            aggregate_type="org_unit",
            aggregate_id=oid,
            ctx=ctx,
            data={"orgUnitId": oid, "code": code, "nodeType": body.nodeType},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_ORG_UNIT_EXISTS", f"Org unit code {code} already exists.") from exc
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "name": row["name"],
        "nodeType": row["node_type"],
        "parentId": str(row["parent_id"]) if row["parent_id"] else None,
        "legalEntityId": str(row["legal_entity_id"]) if row["legal_entity_id"] else None,
        "regionCode": row["region_code"],
        "timezone": row["timezone"],
        "defaultBarrierTags": list(row["default_barrier_tags"] or []),
        "active": bool(row["active"]),
    }


async def update_org_unit(
    session: AsyncSession, org_unit_id: str, body: UpdateOrgUnitReq, ctx: AuthContext
) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": org_unit_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_ORG_UNIT_NOT_FOUND", "Org unit not found.")
    if body.parentId is not None:
        if body.parentId == org_unit_id:
            raise ProblemError(400, "ERR_ORG_CYCLE", "Org unit cannot be its own parent.")
        if body.parentId and not (
            await session.execute(
                text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": body.parentId, "tid": ctx.tenant_id},
            )
        ).scalar():
            raise ProblemError(400, "ERR_ORG_PARENT_NOT_FOUND", "Parent org unit not found.")
    raw = body.model_dump(exclude_unset=True)
    new_parent = raw["parentId"] if "parentId" in raw else cur["parent_id"]
    new_le = raw["legalEntityId"] if "legalEntityId" in raw else cur["legal_entity_id"]
    new_reg = (body.regionCode.strip().upper() if body.regionCode else None) if "regionCode" in raw else cur["region_code"]
    new_tags = _clean_tags(body.defaultBarrierTags) if "defaultBarrierTags" in raw else list(cur["default_barrier_tags"] or [])
    row = (
        await session.execute(
            text(
                """
                UPDATE org_units
                SET name = COALESCE(CAST(:name AS VARCHAR), name),
                    parent_id = :pid,
                    legal_entity_id = :leid,
                    region_code = :reg,
                    timezone = COALESCE(CAST(:tz AS VARCHAR), timezone),
                    default_barrier_tags = CAST(:tags AS TEXT[]),
                    active = COALESCE(CAST(:act AS BOOLEAN), active)
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID)
                RETURNING id, code, name, node_type, parent_id, legal_entity_id, region_code, timezone, default_barrier_tags, active
                """
            ),
            {
                "id": org_unit_id,
                "tid": ctx.tenant_id,
                "name": body.name.strip() if body.name else None,
                "pid": new_parent,
                "leid": new_le,
                "reg": new_reg,
                "tz": body.timezone.strip() if body.timezone else None,
                "tags": new_tags,
                "act": body.active,
            },
        )
    ).mappings().one()
    if "parentId" in raw:
        await _rebuild_org_closure(session, ctx.tenant_id)
    await _bump_policy_epoch_all(session, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.org_unit_updated.v1",
        aggregate_type="org_unit",
        aggregate_id=org_unit_id,
        ctx=ctx,
        data={"orgUnitId": org_unit_id, "code": row["code"], "changedFields": sorted(raw.keys())},
    )
    await session.commit()
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "name": row["name"],
        "nodeType": row["node_type"],
        "parentId": str(row["parent_id"]) if row["parent_id"] else None,
        "legalEntityId": str(row["legal_entity_id"]) if row["legal_entity_id"] else None,
        "regionCode": row["region_code"],
        "timezone": row["timezone"],
        "defaultBarrierTags": list(row["default_barrier_tags"] or []),
        "active": bool(row["active"]),
    }


# ---------------------------------------------------------------------------
# Teams & Memberships
# ---------------------------------------------------------------------------
async def list_teams(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    teams = (
        await session.execute(
            text(
                """
                SELECT t.id, t.code, t.name, t.org_unit_id, o.code AS org_unit_code, o.name AS org_unit_name,
                       t.manager_user_id, mu.display_name AS manager_name, t.active
                FROM teams t
                JOIN org_units o ON o.id = t.org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN tenant_memberships m_tm ON m_tm.user_id = t.manager_user_id AND m_tm.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN users mu ON mu.id = m_tm.user_id
                WHERE t.tenant_id = CAST(:tid AS UUID)
                ORDER BY t.code
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    members = (
        await session.execute(
            text(
                """
                SELECT tm.team_id, tm.user_id, tm.is_primary, tm.member_role, u.display_name, u.email
                FROM team_memberships tm
                JOIN tenant_memberships tenm ON tenm.user_id = tm.user_id AND tenm.tenant_id = CAST(:tid AS UUID)
                JOIN users u ON u.id = tenm.user_id
                WHERE tm.tenant_id = CAST(:tid AS UUID)
                ORDER BY u.display_name
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    by_team: dict[str, list[dict[str, Any]]] = {}
    for m in members:
        by_team.setdefault(str(m["team_id"]), []).append(
            {
                "userId": str(m["user_id"]),
                "displayName": m["display_name"],
                "email": m["email"],
                "memberRole": m["member_role"],
                "isPrimary": bool(m["is_primary"]),
            }
        )
    return {
        "items": [
            {
                "id": str(t["id"]),
                "code": t["code"],
                "name": t["name"],
                "orgUnitId": str(t["org_unit_id"]),
                "orgUnitCode": t["org_unit_code"],
                "orgUnitName": t["org_unit_name"],
                "managerUserId": str(t["manager_user_id"]) if t["manager_user_id"] else None,
                "managerName": t["manager_name"],
                "active": bool(t["active"]),
                "members": by_team.get(str(t["id"]), []),
            }
            for t in teams
        ]
    }


async def create_team(session: AsyncSession, body: CreateTeamReq, ctx: AuthContext) -> dict[str, Any]:
    tid = str(uuid.uuid4())
    code = body.code.strip().upper()
    if not (
        await session.execute(
            text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.orgUnitId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_ORG_UNIT_NOT_FOUND", "Org unit not found.")
    try:
        await session.execute(
            text(
                "INSERT INTO teams (tenant_id, id, code, name, org_unit_id, manager_user_id, active) "
                "VALUES (CAST(:tid AS UUID), :id, :c, :n, :o, :m, TRUE)"
            ),
            {"tid": ctx.tenant_id, "id": tid, "c": code, "n": body.name.strip(), "o": body.orgUnitId, "m": body.managerUserId},
        )
        await _emit_admin_event(
            session,
            event_type="entitlement.membership.team_created.v1",
            aggregate_type="team",
            aggregate_id=tid,
            ctx=ctx,
            data={"teamId": tid, "code": code, "orgUnitId": body.orgUnitId},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_TEAM_EXISTS", f"Team code {code} already exists.") from exc
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {"id": tid, "code": code, "name": body.name.strip(), "orgUnitId": body.orgUnitId, "managerUserId": body.managerUserId, "active": True}


async def update_team(session: AsyncSession, team_id: str, body: UpdateTeamReq, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM teams WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": team_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_TEAM_NOT_FOUND", "Team not found.")
    raw = body.model_dump(exclude_unset=True)
    new_mgr = raw["managerUserId"] if "managerUserId" in raw else cur["manager_user_id"]
    row = (
        await session.execute(
            text(
                """
                UPDATE teams
                SET name = COALESCE(CAST(:n AS VARCHAR), name),
                    org_unit_id = COALESCE(CAST(:o AS UUID), org_unit_id),
                    manager_user_id = :m,
                    active = COALESCE(CAST(:act AS BOOLEAN), active)
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *
                """
            ),
            {"id": team_id, "tid": ctx.tenant_id, "n": body.name.strip() if body.name else None, "o": body.orgUnitId, "m": new_mgr, "act": body.active},
        )
    ).mappings().one()
    await _bump_policy_epoch_all(session, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.membership.team_updated.v1",
        aggregate_type="team",
        aggregate_id=team_id,
        ctx=ctx,
        data={"teamId": team_id, "code": row["code"], "changedFields": sorted(raw.keys())},
    )
    await session.commit()
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "name": row["name"],
        "orgUnitId": str(row["org_unit_id"]),
        "managerUserId": str(row["manager_user_id"]) if row["manager_user_id"] else None,
        "active": bool(row["active"]),
    }


async def upsert_team_member(
    session: AsyncSession, team_id: str, body: TeamMemberReq, ctx: AuthContext
) -> dict[str, Any]:
    if not (
        await session.execute(
            text("SELECT 1 FROM teams WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": team_id, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_TEAM_NOT_FOUND", "Team not found.")
    if not (
        await session.execute(
            text("SELECT 1 FROM tenant_memberships WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.userId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_USER_NOT_FOUND", "User not found in tenant.")
    await session.execute(
        text(
            """
            INSERT INTO team_memberships (tenant_id, user_id, team_id, is_primary, member_role)
            VALUES (CAST(:ten_id AS UUID), :uid, :tid, :prim, :role)
            ON CONFLICT (user_id, team_id)
            DO UPDATE SET is_primary = EXCLUDED.is_primary, member_role = EXCLUDED.member_role
            """
        ),
        {"ten_id": ctx.tenant_id, "uid": body.userId, "tid": team_id, "prim": body.isPrimary, "role": body.memberRole},
    )
    await _bump_policy_epoch_user(session, body.userId, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.membership.member_saved.v1",
        aggregate_type="team",
        aggregate_id=team_id,
        ctx=ctx,
        data={"teamId": team_id, "userId": body.userId, "memberRole": body.memberRole},
    )
    await session.commit()
    await invalidate_pdp_cache(body.userId, tenant_id=ctx.tenant_id)
    return {"teamId": team_id, "userId": body.userId, "memberRole": body.memberRole, "isPrimary": body.isPrimary}


async def remove_team_member(session: AsyncSession, team_id: str, user_id: str, ctx: AuthContext) -> dict[str, Any]:
    deleted = (
        await session.execute(
            text(
                "DELETE FROM team_memberships WHERE team_id = :tid AND user_id = :uid "
                "AND tenant_id = CAST(:ten_id AS UUID) RETURNING user_id"
            ),
            {"tid": team_id, "uid": user_id, "ten_id": ctx.tenant_id},
        )
    ).scalar()
    if not deleted:
        raise ProblemError(404, "ERR_MEMBERSHIP_NOT_FOUND", "Team membership not found.")
    await _bump_policy_epoch_user(session, user_id, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.membership.member_removed.v1",
        aggregate_type="team",
        aggregate_id=team_id,
        ctx=ctx,
        data={"teamId": team_id, "userId": user_id},
    )
    await session.commit()
    await invalidate_pdp_cache(user_id, tenant_id=ctx.tenant_id)
    return {"deleted": True, "teamId": team_id, "userId": user_id}


# ---------------------------------------------------------------------------
# Work Queues & Access Grants
# ---------------------------------------------------------------------------
async def create_queue(session: AsyncSession, body: CreateQueueReq, ctx: AuthContext) -> dict[str, Any]:
    qid = str(uuid.uuid4())
    code = body.code.strip().upper()
    if not (
        await session.execute(
            text("SELECT 1 FROM teams WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.teamId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_TEAM_NOT_FOUND", "Team not found.")
    if not (
        await session.execute(
            text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.orgUnitId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_ORG_UNIT_NOT_FOUND", "Org unit not found.")
    tags = _clean_tags(body.clearedBarrierTags)
    try:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO work_queues (
                        tenant_id, id, code, name, team_id, org_unit_id, region_code, legal_entity_id,
                        acceptance_mode, assignment_mode, business_calendar_code,
                        cleared_barrier_tags, max_sensitivity_tier, active
                    ) VALUES (
                        CAST(:ten_id AS UUID), :id, :c, :n, :tid, :oid, :reg, :leid, :am, :asm, :cal,
                        CAST(:tags AS TEXT[]), :sens, TRUE
                    ) RETURNING *
                    """
                ),
                {
                    "ten_id": ctx.tenant_id,
                    "id": qid,
                    "c": code,
                    "n": body.name.strip(),
                    "tid": body.teamId,
                    "oid": body.orgUnitId,
                    "reg": body.regionCode.strip().upper() if body.regionCode else None,
                    "leid": body.legalEntityId,
                    "am": body.acceptanceMode,
                    "asm": body.assignmentMode,
                    "cal": body.businessCalendarCode.strip().upper(),
                    "tags": tags,
                    "sens": body.maxSensitivityTier,
                },
            )
        ).mappings().one()
        await _emit_admin_event(
            session,
            event_type="entitlement.policy.queue_created.v1",
            aggregate_type="queue",
            aggregate_id=qid,
            ctx=ctx,
            data={"queueId": qid, "code": code, "teamId": body.teamId},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_QUEUE_EXISTS", f"Queue code {code} already exists.") from exc
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "name": row["name"],
        "teamId": str(row["team_id"]),
        "orgUnitId": str(row["org_unit_id"]),
        "regionCode": row["region_code"],
        "legalEntityId": str(row["legal_entity_id"]) if row["legal_entity_id"] else None,
        "acceptanceMode": row["acceptance_mode"],
        "assignmentMode": row["assignment_mode"],
        "businessCalendarCode": row["business_calendar_code"],
        "clearedBarrierTags": list(row["cleared_barrier_tags"] or []),
        "maxSensitivityTier": row["max_sensitivity_tier"],
        "active": bool(row["active"]),
    }


async def update_queue(session: AsyncSession, queue_id: str, body: UpdateQueueReq, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM work_queues WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": queue_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_QUEUE_NOT_FOUND", "Queue not found.")
    raw = body.model_dump(exclude_unset=True)
    if body.teamId and not (
        await session.execute(
            text("SELECT 1 FROM teams WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.teamId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_TEAM_NOT_FOUND", "Team not found.")
    if body.orgUnitId and not (
        await session.execute(
            text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.orgUnitId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_ORG_UNIT_NOT_FOUND", "Org unit not found.")
    new_reg = (body.regionCode.strip().upper() if body.regionCode else None) if "regionCode" in raw else cur["region_code"]
    new_le = raw["legalEntityId"] if "legalEntityId" in raw else cur["legal_entity_id"]
    new_tags = _clean_tags(body.clearedBarrierTags) if "clearedBarrierTags" in raw else list(cur["cleared_barrier_tags"] or [])
    row = (
        await session.execute(
            text(
                """
                UPDATE work_queues
                SET name = COALESCE(CAST(:n AS VARCHAR), name),
                    team_id = COALESCE(CAST(:tid AS UUID), team_id),
                    org_unit_id = COALESCE(CAST(:oid AS UUID), org_unit_id),
                    region_code = :reg,
                    legal_entity_id = :leid,
                    acceptance_mode = COALESCE(CAST(:am AS VARCHAR), acceptance_mode),
                    assignment_mode = COALESCE(CAST(:asm AS VARCHAR), assignment_mode),
                    business_calendar_code = COALESCE(CAST(:cal AS VARCHAR), business_calendar_code),
                    cleared_barrier_tags = CAST(:tags AS TEXT[]),
                    max_sensitivity_tier = COALESCE(CAST(:sens AS VARCHAR), max_sensitivity_tier),
                    active = COALESCE(CAST(:act AS BOOLEAN), active)
                WHERE id = :id AND tenant_id = CAST(:ten_id AS UUID) RETURNING *
                """
            ),
            {
                "id": queue_id,
                "ten_id": ctx.tenant_id,
                "n": body.name.strip() if body.name else None,
                "tid": body.teamId,
                "oid": body.orgUnitId,
                "reg": new_reg,
                "leid": new_le,
                "am": body.acceptanceMode,
                "asm": body.assignmentMode,
                "cal": body.businessCalendarCode.strip().upper() if body.businessCalendarCode else None,
                "tags": new_tags,
                "sens": body.maxSensitivityTier,
                "act": body.active,
            },
        )
    ).mappings().one()
    await _bump_policy_epoch_all(session, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.queue_updated.v1",
        aggregate_type="queue",
        aggregate_id=queue_id,
        ctx=ctx,
        data={"queueId": queue_id, "code": row["code"], "active": bool(row["active"])},
    )
    await session.commit()
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {
        "id": str(row["id"]),
        "code": row["code"],
        "name": row["name"],
        "teamId": str(row["team_id"]),
        "orgUnitId": str(row["org_unit_id"]),
        "regionCode": row["region_code"],
        "legalEntityId": str(row["legal_entity_id"]) if row["legal_entity_id"] else None,
        "acceptanceMode": row["acceptance_mode"],
        "assignmentMode": row["assignment_mode"],
        "businessCalendarCode": row["business_calendar_code"],
        "clearedBarrierTags": list(row["cleared_barrier_tags"] or []),
        "maxSensitivityTier": row["max_sensitivity_tier"],
        "active": bool(row["active"]),
    }


async def list_queue_grants(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT g.id, g.queue_id, q.code AS queue_code, g.principal_type, g.principal_id, g.queue_role,
                       COALESCE(t.name, u.display_name, g.principal_id::TEXT) AS principal_name
                FROM queue_access_grants g
                JOIN work_queues q ON q.id = g.queue_id AND q.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN teams t ON g.principal_type = 'TEAM' AND t.id = g.principal_id AND t.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN tenant_memberships utm ON g.principal_type = 'USER' AND utm.user_id = g.principal_id AND utm.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN users u ON g.principal_type = 'USER' AND u.id = utm.user_id
                WHERE g.tenant_id = CAST(:tid AS UUID)
                ORDER BY q.code, g.principal_type, principal_name
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "queueId": str(r["queue_id"]),
                "queueCode": r["queue_code"],
                "principalType": r["principal_type"],
                "principalId": str(r["principal_id"]),
                "principalName": r["principal_name"],
                "queueRole": r["queue_role"],
            }
            for r in rows
        ]
    }


async def create_queue_grant(session: AsyncSession, body: QueueGrantReq, ctx: AuthContext) -> dict[str, Any]:
    if not (
        await session.execute(
            text("SELECT 1 FROM work_queues WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.queueId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_QUEUE_NOT_FOUND", "Queue not found.")
    if body.principalType == "TEAM":
        p_sql = "SELECT 1 FROM teams WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"
    else:
        p_sql = "SELECT 1 FROM tenant_memberships WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)"
    if not (await session.execute(text(p_sql), {"id": body.principalId, "tid": ctx.tenant_id})).scalar():
        raise ProblemError(404, "ERR_PRINCIPAL_NOT_FOUND", f"{body.principalType} not found in tenant.")
    gid = str(uuid.uuid4())
    try:
        await session.execute(
            text(
                "INSERT INTO queue_access_grants (tenant_id, id, queue_id, principal_type, principal_id, queue_role) "
                "VALUES (CAST(:tid AS UUID), :id, :qid, :pt, :pid, :role)"
            ),
            {"tid": ctx.tenant_id, "id": gid, "qid": body.queueId, "pt": body.principalType, "pid": body.principalId, "role": body.queueRole},
        )
        await _bump_policy_epoch_all(session, ctx.tenant_id)
        await _emit_admin_event(
            session,
            event_type="entitlement.membership.queue_grant_created.v1",
            aggregate_type="queue_grant",
            aggregate_id=gid,
            ctx=ctx,
            data={"grantId": gid, "queueId": body.queueId, "principalType": body.principalType, "principalId": body.principalId, "queueRole": body.queueRole},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_QUEUE_GRANT_EXISTS", "That queue access grant already exists.") from exc
    await invalidate_pdp_cache(body.principalId if body.principalType == "USER" else None, tenant_id=ctx.tenant_id)
    return {"id": gid, "queueId": body.queueId, "principalType": body.principalType, "principalId": body.principalId, "queueRole": body.queueRole}


async def delete_queue_grant(session: AsyncSession, grant_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "DELETE FROM queue_access_grants WHERE id = :id AND tenant_id = CAST(:tid AS UUID) "
                "RETURNING principal_type, principal_id, queue_id"
            ),
            {"id": grant_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_QUEUE_GRANT_NOT_FOUND", "Queue grant not found.")
    await _bump_policy_epoch_all(session, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.membership.queue_grant_revoked.v1",
        aggregate_type="queue_grant",
        aggregate_id=grant_id,
        ctx=ctx,
        data={"grantId": grant_id, "queueId": str(row["queue_id"])},
    )
    await session.commit()
    await invalidate_pdp_cache(str(row["principal_id"]) if row["principal_type"] == "USER" else None, tenant_id=ctx.tenant_id)
    return {"deleted": True, "id": grant_id}


# ---------------------------------------------------------------------------
# Users, Roles & Role Assignments
# ---------------------------------------------------------------------------
async def list_users(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    users = (
        await session.execute(
            text(
                """
                SELECT u.id, u.employee_id, u.email, u.display_name, tm.primary_org_unit_id,
                       o.code AS org_unit_code, o.name AS org_unit_name, tm.policy_epoch,
                       tm.active AS active
                FROM users u
                JOIN tenant_memberships tm ON tm.user_id = u.id AND tm.tenant_id = CAST(:tid AS UUID)
                JOIN org_units o ON o.id = tm.primary_org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                ORDER BY u.display_name
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    roles_rows = (
        await session.execute(
            text(
                "SELECT ra.user_id, r.code FROM role_assignments ra "
                "JOIN roles r ON r.id = ra.role_id "
                "WHERE ra.tenant_id = CAST(:tid AS UUID) AND r.tenant_id = CAST(:tid AS UUID)"
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    role_map: dict[str, list[str]] = {}
    for rr in roles_rows:
        role_map.setdefault(str(rr["user_id"]), []).append(rr["code"])
    return {
        "items": [
            {
                "id": str(u["id"]),
                "employeeId": u["employee_id"],
                "email": u["email"],
                "displayName": u["display_name"],
                "orgUnitId": str(u["primary_org_unit_id"]),
                "orgUnitCode": u["org_unit_code"],
                "orgUnitName": u["org_unit_name"],
                "roleCodes": sorted(set(role_map.get(str(u["id"]), []))),
                "policyEpoch": int(u["policy_epoch"]),
                "active": bool(u["active"]),
            }
            for u in users
        ]
    }


async def _fetch_serialized_user(session: AsyncSession, user_id: str, tenant_id: str) -> dict[str, Any]:
    u = (
        await session.execute(
            text(
                """
                SELECT u.id, u.employee_id, u.email, u.display_name, tm.primary_org_unit_id,
                       o.code AS org_unit_code, o.name AS org_unit_name, tm.policy_epoch,
                       tm.active AS active
                FROM users u
                JOIN tenant_memberships tm ON tm.user_id = u.id AND tm.tenant_id = CAST(:tid AS UUID)
                JOIN org_units o ON o.id = tm.primary_org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                WHERE u.id = :uid
                """
            ),
            {"uid": user_id, "tid": tenant_id},
        )
    ).mappings().one()
    role_rows = (
        await session.execute(
            text(
                "SELECT r.code FROM role_assignments ra JOIN roles r ON r.id = ra.role_id "
                "WHERE ra.user_id = :uid AND ra.tenant_id = CAST(:tid AS UUID) AND r.tenant_id = CAST(:tid AS UUID)"
            ),
            {"uid": user_id, "tid": tenant_id},
        )
    ).scalars().all()
    return {
        "id": str(u["id"]),
        "employeeId": u["employee_id"],
        "email": u["email"],
        "displayName": u["display_name"],
        "orgUnitId": str(u["primary_org_unit_id"]),
        "orgUnitCode": u["org_unit_code"],
        "orgUnitName": u["org_unit_name"],
        "roleCodes": sorted(set(role_rows)),
        "policyEpoch": int(u["policy_epoch"]),
        "active": bool(u["active"]),
    }


async def create_user(session: AsyncSession, body: CreateUserReq, ctx: AuthContext) -> dict[str, Any]:
    if not (
        await session.execute(
            text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.primaryOrgUnitId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_ORG_UNIT_NOT_FOUND", "Primary org unit not found.")
    uid = str(uuid.uuid4())
    email = body.email.strip().lower()
    display_name = body.displayName.strip()
    emp_id = (body.employeeId or "").strip() or None
    ext_sub = (body.externalSubject or "").strip() or f"local_{uuid.uuid4().hex[:12]}"
    try:
        await session.execute(
            text(
                """
                INSERT INTO users (id, external_subject, employee_id, email, display_name, primary_org_unit_id, policy_epoch, active)
                VALUES (:id, :ext, :emp, :email, :name, :oid, 1, TRUE)
                """
            ),
            {"id": uid, "ext": ext_sub, "emp": emp_id, "email": email, "name": display_name, "oid": body.primaryOrgUnitId},
        )
        await session.execute(
            text(
                """
                INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active)
                VALUES (CAST(:tid AS UUID), :uid, :oid, 1, TRUE)
                ON CONFLICT (tenant_id, user_id) DO NOTHING
                """
            ),
            {"tid": ctx.tenant_id, "uid": uid, "oid": body.primaryOrgUnitId},
        )
        await _emit_admin_event(
            session,
            event_type="entitlement.membership.user_created.v1",
            aggregate_type="user",
            aggregate_id=uid,
            ctx=ctx,
            data={"userId": uid, "email": email, "primaryOrgUnitId": body.primaryOrgUnitId},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_USER_EXISTS", f"A user with email {email} or external subject already exists.") from exc
    return await _fetch_serialized_user(session, uid, ctx.tenant_id)


async def update_user(session: AsyncSession, user_id: str, body: UpdateUserReq, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text(
                """
                SELECT u.*, tm.primary_org_unit_id AS tm_org_unit_id, tm.active AS tm_active
                FROM users u
                JOIN tenant_memberships tm ON tm.user_id = u.id AND tm.tenant_id = CAST(:tid AS UUID)
                WHERE u.id = :id
                """
            ),
            {"id": user_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_USER_NOT_FOUND", "User not found in tenant.")
    raw = body.model_dump(exclude_unset=True)
    global_fields_touched = {"displayName", "email", "employeeId"} & set(raw.keys())
    if global_fields_touched and not ctx.is_service_principal:
        raise ProblemError(
            403,
            "ERR_GLOBAL_USER_MUTATION_FORBIDDEN",
            "Tenant admins cannot modify global user identity attributes",
            f"Restricted field(s): {', '.join(sorted(global_fields_touched))}",
        )
    if "primaryOrgUnitId" in raw and body.primaryOrgUnitId:
        if not (
            await session.execute(
                text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": body.primaryOrgUnitId, "tid": ctx.tenant_id},
            )
        ).scalar():
            raise ProblemError(400, "ERR_ORG_UNIT_NOT_FOUND", "Primary org unit not found.")
    new_emp = ((body.employeeId or "").strip() or None) if "employeeId" in raw else cur["employee_id"]
    new_email = body.email.strip().lower() if body.email else cur["email"]
    new_name = body.displayName.strip() if body.displayName else cur["display_name"]
    new_org = body.primaryOrgUnitId if body.primaryOrgUnitId else cur["tm_org_unit_id"]
    new_active = body.active if body.active is not None else bool(cur["tm_active"])
    try:
        if ctx.is_service_principal and global_fields_touched:
            await session.execute(
                text(
                    """
                    UPDATE users
                    SET display_name = :name,
                        email = :email,
                        employee_id = :emp
                    WHERE id = :id
                    """
                ),
                {"id": user_id, "name": new_name, "email": new_email, "emp": new_emp},
            )
        await session.execute(
            text(
                """
                UPDATE tenant_memberships
                SET primary_org_unit_id = :oid,
                    active = :act,
                    policy_epoch = policy_epoch + 1
                WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)
                """
            ),
            {"id": user_id, "tid": ctx.tenant_id, "oid": new_org, "act": new_active},
        )
        await _emit_admin_event(
            session,
            event_type="entitlement.membership.user_updated.v1",
            aggregate_type="user",
            aggregate_id=user_id,
            ctx=ctx,
            data={"userId": user_id, "changedFields": sorted(raw.keys()), "active": new_active},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_USER_EXISTS", f"A user with email {new_email} already exists.") from exc
    await invalidate_pdp_cache(user_id, tenant_id=ctx.tenant_id)
    return await _fetch_serialized_user(session, user_id, ctx.tenant_id)


async def list_roles(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text("SELECT id, code, name, permissions FROM roles WHERE tenant_id = CAST(:tid AS UUID) ORDER BY code"),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {
        "availablePermissions": ALL_PERMISSIONS,
        "items": [
            {"id": str(r["id"]), "code": r["code"], "name": r["name"], "permissions": sorted(r["permissions"] or [])}
            for r in rows
        ],
    }


async def _assert_role_permissions_allowed(session: AsyncSession, perms: list[str], ctx: AuthContext) -> None:
    allowed_catalog = {p["code"] if isinstance(p, dict) else p for p in ALL_PERMISSIONS}
    unknown = sorted(set(perms) - allowed_catalog)
    if unknown:
        raise ProblemError(400, "ERR_UNKNOWN_PERMISSION", f"Unknown permission(s): {unknown}")
    prof = await load_user_entitlements(session, ctx.user_id, ctx.tenant_id)
    caller_perms = set((prof or {}).get("permissions") or [])
    elevated = sorted(set(perms) - caller_perms)
    if elevated:
        raise ProblemError(403, "ERR_PRIVILEGE_ESCALATION", f"Cannot grant permissions you do not hold: {elevated}")


async def create_role(session: AsyncSession, body: CreateRoleReq, ctx: AuthContext) -> dict[str, Any]:
    rid = str(uuid.uuid4())
    code = body.code.strip().upper()
    perms = sorted({p.strip() for p in body.permissions if p.strip()})
    await _assert_role_permissions_allowed(session, perms, ctx)
    try:
        row = (
            await session.execute(
                text(
                    "INSERT INTO roles (tenant_id, id, code, name, permissions) "
                    "VALUES (CAST(:tid AS UUID), :id, :c, :n, :p) RETURNING *"
                ),
                {"tid": ctx.tenant_id, "id": rid, "c": code, "n": body.name.strip(), "p": perms},
            )
        ).mappings().one()
        await _emit_admin_event(
            session,
            event_type="entitlement.policy.role_created.v1",
            aggregate_type="role",
            aggregate_id=rid,
            ctx=ctx,
            data={"roleId": rid, "code": code, "permissionCount": len(perms)},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_ROLE_EXISTS", f"Role code {code} already exists.") from exc
    return {"id": str(row["id"]), "code": row["code"], "name": row["name"], "permissions": sorted(row["permissions"] or [])}


async def update_role(session: AsyncSession, role_id: str, body: UpdateRoleReq, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM roles WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": role_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_ROLE_NOT_FOUND", "Role not found.")
    perms = sorted({p.strip() for p in body.permissions if p.strip()}) if body.permissions is not None else None
    if perms is not None:
        await _assert_role_permissions_allowed(session, perms, ctx)
    row = (
        await session.execute(
            text(
                """
                UPDATE roles
                SET name = COALESCE(CAST(:n AS VARCHAR), name),
                    permissions = COALESCE(CAST(:p AS TEXT[]), permissions)
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *
                """
            ),
            {"id": role_id, "tid": ctx.tenant_id, "n": body.name.strip() if body.name else None, "p": perms},
        )
    ).mappings().one()
    await _bump_policy_epoch_all(session, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.role_updated.v1",
        aggregate_type="role",
        aggregate_id=role_id,
        ctx=ctx,
        data={"roleId": role_id, "code": row["code"], "permissionCount": len(row["permissions"] or [])},
    )
    await session.commit()
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {"id": str(row["id"]), "code": row["code"], "name": row["name"], "permissions": sorted(row["permissions"] or [])}


async def delete_role(session: AsyncSession, role_id: str, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT id, code FROM roles WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": role_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_ROLE_NOT_FOUND", "Role not found.")
    in_use = (
        await session.execute(
            text("SELECT COUNT(*) FROM role_assignments WHERE role_id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": role_id, "tid": ctx.tenant_id},
        )
    ).scalar() or 0
    if in_use > 0:
        raise ProblemError(
            409,
            "ERR_ROLE_IN_USE",
            f"Role {cur['code']} still has {in_use} active assignment(s). Revoke them before deleting.",
        )
    await session.execute(
        text("DELETE FROM roles WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
        {"id": role_id, "tid": ctx.tenant_id},
    )
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.role_deleted.v1",
        aggregate_type="role",
        aggregate_id=role_id,
        ctx=ctx,
        data={"roleId": role_id, "code": cur["code"]},
    )
    await session.commit()
    await invalidate_pdp_cache(tenant_id=ctx.tenant_id)
    return {"deleted": True, "id": role_id, "code": cur["code"]}


async def list_role_assignments(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT ra.id, ra.user_id, u.display_name, u.email, ra.role_id, r.code AS role_code, r.name AS role_name,
                       ra.scope_org_unit_id, o.code AS scope_org_code, ra.scope_level, ra.allowed_legal_entities
                FROM role_assignments ra
                JOIN tenant_memberships tenm ON tenm.user_id = ra.user_id AND tenm.tenant_id = CAST(:tid AS UUID)
                JOIN users u ON u.id = tenm.user_id
                JOIN roles r ON r.id = ra.role_id AND r.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN org_units o ON o.id = ra.scope_org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                WHERE ra.tenant_id = CAST(:tid AS UUID)
                ORDER BY u.display_name, r.code
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    le_rows = (
        await session.execute(
            text("SELECT id, code FROM org_units WHERE node_type = 'LEGAL_ENTITY' AND tenant_id = CAST(:tid AS UUID)"),
            {"tid": tenant_id},
        )
    ).mappings().all()
    le_code_map = {str(x["id"]): x["code"] for x in le_rows}
    return {
        "items": [
            {
                "id": str(r["id"]),
                "userId": str(r["user_id"]),
                "displayName": r["display_name"],
                "email": r["email"],
                "roleId": str(r["role_id"]),
                "roleCode": r["role_code"],
                "roleName": r["role_name"],
                "scopeOrgUnitId": str(r["scope_org_unit_id"]) if r["scope_org_unit_id"] else None,
                "scopeOrgCode": r["scope_org_code"],
                "scopeLevel": r["scope_level"],
                "allowedLegalEntities": [str(x) for x in (r["allowed_legal_entities"] or [])],
                "allowedLegalEntityCodes": [le_code_map.get(str(x), str(x)) for x in (r["allowed_legal_entities"] or [])],
            }
            for r in rows
        ]
    }


async def create_role_assignment(
    session: AsyncSession, body: RoleAssignmentReq, ctx: AuthContext
) -> dict[str, Any]:
    if body.userId == ctx.user_id:
        raise ProblemError(403, "ERR_SELF_ROLE_ASSIGNMENT_FORBIDDEN", "Users cannot assign roles to themselves.")
    if not (
        await session.execute(
            text("SELECT 1 FROM tenant_memberships WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.userId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_USER_NOT_FOUND", "User not found in tenant.")
    if not (
        await session.execute(
            text("SELECT 1 FROM roles WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.roleId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_ROLE_NOT_FOUND", "Role not found.")
    if body.scopeOrgUnitId and not (
        await session.execute(
            text("SELECT 1 FROM org_units WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.scopeOrgUnitId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_ORG_UNIT_NOT_FOUND", "Scope org unit not found.")
    allowed_les = sorted({x.strip() for x in body.allowedLegalEntities if x and x.strip()})
    aid = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO role_assignments (tenant_id, id, user_id, role_id, scope_org_unit_id, scope_level, allowed_legal_entities) "
            "VALUES (CAST(:tid AS UUID), :id, :uid, :rid, :soid, :lvl, CAST(:les AS UUID[]))"
        ),
        {"tid": ctx.tenant_id, "id": aid, "uid": body.userId, "rid": body.roleId, "soid": body.scopeOrgUnitId, "lvl": body.scopeLevel, "les": allowed_les},
    )
    await _bump_policy_epoch_user(session, body.userId, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.role_assigned.v1",
        aggregate_type="role_assignment",
        aggregate_id=aid,
        ctx=ctx,
        data={"assignmentId": aid, "userId": body.userId, "roleId": body.roleId, "scopeLevel": body.scopeLevel, "allowedLegalEntities": allowed_les},
    )
    await session.commit()
    await invalidate_pdp_cache(body.userId, tenant_id=ctx.tenant_id)
    return {
        "id": aid,
        "userId": body.userId,
        "roleId": body.roleId,
        "scopeOrgUnitId": body.scopeOrgUnitId,
        "scopeLevel": body.scopeLevel,
        "allowedLegalEntities": allowed_les,
    }


async def delete_role_assignment(session: AsyncSession, assignment_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "DELETE FROM role_assignments WHERE id = :id AND tenant_id = CAST(:tid AS UUID) "
                "RETURNING user_id, role_id"
            ),
            {"id": assignment_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_ROLE_ASSIGNMENT_NOT_FOUND", "Role assignment not found.")
    uid = str(row["user_id"])
    await _bump_policy_epoch_user(session, uid, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.role_revoked.v1",
        aggregate_type="role_assignment",
        aggregate_id=assignment_id,
        ctx=ctx,
        data={"assignmentId": assignment_id, "userId": uid, "roleId": str(row["role_id"])},
    )
    await session.commit()
    await invalidate_pdp_cache(uid, tenant_id=ctx.tenant_id)
    return {"deleted": True, "id": assignment_id}


# ---------------------------------------------------------------------------
# Delegations (Out-of-Office / Acting-As)
# ---------------------------------------------------------------------------
def _delegation_status(r: Any) -> str:
    if r["revoked_at"] is not None:
        return "REVOKED"
    now = datetime.now(timezone.utc)
    if r["valid_until"] <= now:
        return "EXPIRED"
    if r["valid_from"] > now:
        return "SCHEDULED"
    return "ACTIVE"


async def list_delegations(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT d.*, u1.display_name AS delegator_name, u1.email AS delegator_email,
                       u2.display_name AS delegate_name, u2.email AS delegate_email
                FROM delegations d
                JOIN tenant_memberships tm1 ON tm1.user_id = d.delegator_user_id AND tm1.tenant_id = CAST(:tid AS UUID)
                JOIN users u1 ON u1.id = tm1.user_id
                JOIN tenant_memberships tm2 ON tm2.user_id = d.delegate_user_id AND tm2.tenant_id = CAST(:tid AS UUID)
                JOIN users u2 ON u2.id = tm2.user_id
                WHERE d.tenant_id = CAST(:tid AS UUID)
                ORDER BY d.created_at DESC
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "delegatorUserId": str(r["delegator_user_id"]),
                "delegatorName": r["delegator_name"],
                "delegatorEmail": r["delegator_email"],
                "delegateUserId": str(r["delegate_user_id"]),
                "delegateName": r["delegate_name"],
                "delegateEmail": r["delegate_email"],
                "scopeType": r["scope_type"],
                "reason": r["reason"],
                "validFrom": r["valid_from"].isoformat(),
                "validUntil": r["valid_until"].isoformat(),
                "revokedAt": r["revoked_at"].isoformat() if r["revoked_at"] else None,
                "status": _delegation_status(r),
                "createdAt": r["created_at"].isoformat(),
            }
            for r in rows
        ]
    }


async def create_delegation(session: AsyncSession, body: CreateDelegationReq, ctx: AuthContext) -> dict[str, Any]:
    if body.delegatorUserId == body.delegateUserId:
        raise ProblemError(400, "ERR_SELF_DELEGATION", "A user cannot delegate authority to themselves.")
    vf = body.validFrom or datetime.now(timezone.utc)
    if vf.tzinfo is None:
        vf = vf.replace(tzinfo=timezone.utc)
    vu = body.validUntil if body.validUntil.tzinfo is not None else body.validUntil.replace(tzinfo=timezone.utc)
    if vu <= vf:
        raise ProblemError(400, "ERR_INVALID_WINDOW", "validUntil must be after validFrom.")
    if (vu - vf).total_seconds() > 90 * 86400:
        raise ProblemError(400, "ERR_INVALID_WINDOW", "Delegation window cannot exceed 90 days.")
    for uid in (body.delegatorUserId, body.delegateUserId):
        if not (
            await session.execute(
                text("SELECT 1 FROM tenant_memberships WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": uid, "tid": ctx.tenant_id},
            )
        ).scalar():
            raise ProblemError(404, "ERR_USER_NOT_FOUND", f"Unknown user {uid} in tenant.")
    did = str(uuid.uuid4())
    await session.execute(
        text(
            """
            INSERT INTO delegations (
                tenant_id, id, delegator_user_id, delegate_user_id, scope_type, reason, valid_from, valid_until, created_by_user_id
            ) VALUES (CAST(:tid AS UUID), :id, :dr, :de, :sc, :rsn, :vf, :vu, :u)
            """
        ),
        {"tid": ctx.tenant_id, "id": did, "dr": body.delegatorUserId, "de": body.delegateUserId, "sc": body.scopeType, "rsn": body.reason.strip(), "vf": vf, "vu": vu, "u": ctx.user_id},
    )
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.delegation_created.v1",
        aggregate_type="delegation",
        aggregate_id=did,
        ctx=ctx,
        data={"delegationId": did, "delegatorUserId": body.delegatorUserId, "delegateUserId": body.delegateUserId, "scopeType": body.scopeType},
    )
    await session.commit()
    await invalidate_pdp_cache(body.delegateUserId, tenant_id=ctx.tenant_id)
    rows = await list_delegations(session, ctx.tenant_id)
    return next(item for item in rows["items"] if item["id"] == did)


async def revoke_delegation(session: AsyncSession, delegation_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "UPDATE delegations SET revoked_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND revoked_at IS NULL RETURNING delegate_user_id"
            ),
            {"id": delegation_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_DELEGATION_NOT_FOUND", "Active delegation not found.")
    await _emit_admin_event(
        session,
        event_type="entitlement.policy.delegation_revoked.v1",
        aggregate_type="delegation",
        aggregate_id=delegation_id,
        ctx=ctx,
        data={"delegationId": delegation_id},
    )
    await session.commit()
    await invalidate_pdp_cache(str(row["delegate_user_id"]), tenant_id=ctx.tenant_id)
    return {"id": delegation_id, "revoked": True}


# ---------------------------------------------------------------------------
# Information Barrier Clearances
# ---------------------------------------------------------------------------
def _clearance_status(r: Any) -> str:
    if r["revoked_at"] is not None:
        return "REVOKED"
    if r["valid_until"] is not None and r["valid_until"] <= datetime.now(timezone.utc):
        return "EXPIRED"
    return "ACTIVE"


async def list_barrier_clearances(session: AsyncSession, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT b.id, b.user_id, u.display_name, u.email, b.barrier_code,
                       b.justification, b.valid_until, b.revoked_at
                FROM user_barrier_clearances b
                JOIN tenant_memberships tenm ON tenm.user_id = b.user_id AND tenm.tenant_id = CAST(:tid AS UUID)
                JOIN users u ON u.id = tenm.user_id
                WHERE b.tenant_id = CAST(:tid AS UUID)
                ORDER BY b.revoked_at NULLS FIRST, b.barrier_code, u.display_name
                """
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(r["id"]),
                "userId": str(r["user_id"]),
                "displayName": r["display_name"],
                "email": r["email"],
                "barrierCode": r["barrier_code"],
                "justification": r["justification"],
                "validUntil": r["valid_until"].isoformat() if r["valid_until"] else None,
                "revokedAt": r["revoked_at"].isoformat() if r["revoked_at"] else None,
                "status": _clearance_status(r),
            }
            for r in rows
        ]
    }


async def create_barrier_clearance(
    session: AsyncSession, body: CreateBarrierClearanceReq, ctx: AuthContext
) -> dict[str, Any]:
    if body.userId == ctx.user_id:
        raise ProblemError(403, "ERR_SELF_CLEARANCE_FORBIDDEN", "Users cannot grant barrier clearances to themselves.")
    if not (
        await session.execute(
            text("SELECT 1 FROM tenant_memberships WHERE user_id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": body.userId, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(404, "ERR_USER_NOT_FOUND", "User not found in tenant.")
    code = body.barrierCode.strip().upper()
    vu = body.validUntil
    if vu is not None:
        if vu.tzinfo is None:
            vu = vu.replace(tzinfo=timezone.utc)
        if vu <= datetime.now(timezone.utc):
            raise ProblemError(400, "ERR_INVALID_WINDOW", "validUntil must be in the future.")
    cid = str(uuid.uuid4())
    await session.execute(
        text(
            """
            INSERT INTO user_barrier_clearances (tenant_id, id, user_id, barrier_code, justification, valid_until)
            VALUES (CAST(:tid AS UUID), :id, :uid, :code, :just, :vu)
            """
        ),
        {"tid": ctx.tenant_id, "id": cid, "uid": body.userId, "code": code, "just": body.justification.strip(), "vu": vu},
    )
    await _bump_policy_epoch_user(session, body.userId, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.barrier.clearance_granted.v1",
        aggregate_type="barrier_clearance",
        aggregate_id=cid,
        ctx=ctx,
        data={"clearanceId": cid, "userId": body.userId, "barrierCode": code},
    )
    await session.commit()
    await invalidate_pdp_cache(body.userId, tenant_id=ctx.tenant_id)
    rows = await list_barrier_clearances(session, ctx.tenant_id)
    return next(item for item in rows["items"] if item["id"] == cid)


async def revoke_barrier_clearance(session: AsyncSession, clearance_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = (
        await session.execute(
            text(
                "UPDATE user_barrier_clearances SET revoked_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND revoked_at IS NULL "
                "RETURNING user_id, barrier_code"
            ),
            {"id": clearance_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_BARRIER_CLEARANCE_NOT_FOUND", "Active barrier clearance not found.")
    uid = str(row["user_id"])
    await _bump_policy_epoch_user(session, uid, ctx.tenant_id)
    await _emit_admin_event(
        session,
        event_type="entitlement.barrier.clearance_revoked.v1",
        aggregate_type="barrier_clearance",
        aggregate_id=clearance_id,
        ctx=ctx,
        data={"clearanceId": clearance_id, "userId": uid, "barrierCode": row["barrier_code"]},
    )
    await session.commit()
    await invalidate_pdp_cache(uid, tenant_id=ctx.tenant_id)
    return {"id": clearance_id, "revoked": True}
