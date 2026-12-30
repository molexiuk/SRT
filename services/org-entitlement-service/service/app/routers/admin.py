"""Admin CRUD routes for org hierarchy, teams, queues, grants, roles, and delegations."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal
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
from app.services import admin as svc

router = APIRouter(prefix="/v1", tags=["org-admin"])
MANAGE_PERM = "entitlement:org:manage"


async def _require_admin(ctx: AuthContext) -> None:
    from app.services.pdp import evaluate_check, has_active_delegation, load_user_entitlements
    from srt_common.errors import ProblemError

    deleg_ok: bool | None = None
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        prof = await load_user_entitlements(session, ctx.user_id, ctx.tenant_id)
        if ctx.on_behalf_of_user_id and ctx.on_behalf_of_user_id != ctx.user_id:
            deleg_ok = await has_active_delegation(
                session,
                delegator_user_id=ctx.on_behalf_of_user_id,
                delegate_user_id=ctx.user_id,
                permission=MANAGE_PERM,
                tenant_id=ctx.tenant_id,
            )
    if not prof:
        raise ProblemError(403, "ERR_INACTIVE_USER", "User inactive or unknown")
    dec = evaluate_check(
        prof, MANAGE_PERM, {"type": "CATALOG"}, ctx.user_id, ctx.on_behalf_of_user_id, delegation_valid=deleg_ok
    )
    if not dec.get("allowed"):
        raise ProblemError(403, dec.get("decisionCode", "ERR_MISSING_PERMISSION"), "Access denied", f"Missing {MANAGE_PERM}")


@router.post("/org-units", status_code=201)
async def create_org_unit(body: CreateOrgUnitReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_org_unit(session, body, ctx)


@router.patch("/org-units/{org_unit_id}")
async def update_org_unit(org_unit_id: str, body: UpdateOrgUnitReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_org_unit(session, org_unit_id, body, ctx)


@router.get("/teams")
async def list_teams(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_teams(session, ctx.tenant_id)


@router.post("/teams", status_code=201)
async def create_team(body: CreateTeamReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_team(session, body, ctx)


@router.patch("/teams/{team_id}")
async def update_team(team_id: str, body: UpdateTeamReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_team(session, team_id, body, ctx)


@router.post("/teams/{team_id}/members", status_code=201)
async def upsert_team_member(team_id: str, body: TeamMemberReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.upsert_team_member(session, team_id, body, ctx)


@router.delete("/teams/{team_id}/members/{user_id}")
async def remove_team_member(team_id: str, user_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.remove_team_member(session, team_id, user_id, ctx)


@router.post("/queues", status_code=201)
async def create_queue(body: CreateQueueReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_queue(session, body, ctx)


@router.patch("/queues/{queue_id}")
async def update_queue(queue_id: str, body: UpdateQueueReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_queue(session, queue_id, body, ctx)


@router.get("/queue-grants")
async def list_queue_grants(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_queue_grants(session, ctx.tenant_id)


@router.post("/queue-grants", status_code=201)
async def create_queue_grant(body: QueueGrantReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_queue_grant(session, body, ctx)


@router.delete("/queue-grants/{grant_id}")
async def delete_queue_grant(grant_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.delete_queue_grant(session, grant_id, ctx)


@router.get("/users")
async def list_users(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_users(session, ctx.tenant_id)


@router.post("/users", status_code=201)
async def create_user(body: CreateUserReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_user(session, body, ctx)


@router.patch("/users/{user_id}")
async def update_user(user_id: str, body: UpdateUserReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_user(session, user_id, body, ctx)


@router.get("/roles")
async def list_roles(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_roles(session, ctx.tenant_id)


@router.post("/roles", status_code=201)
async def create_role(body: CreateRoleReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_role(session, body, ctx)


@router.patch("/roles/{role_id}")
async def update_role(role_id: str, body: UpdateRoleReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_role(session, role_id, body, ctx)


@router.delete("/roles/{role_id}")
async def delete_role(role_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.delete_role(session, role_id, ctx)


@router.get("/role-assignments")
async def list_role_assignments(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_role_assignments(session, ctx.tenant_id)


@router.post("/role-assignments", status_code=201)
async def create_role_assignment(body: RoleAssignmentReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_role_assignment(session, body, ctx)


@router.delete("/role-assignments/{assignment_id}")
async def delete_role_assignment(assignment_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.delete_role_assignment(session, assignment_id, ctx)


@router.get("/delegations")
async def list_delegations(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_delegations(session, ctx.tenant_id)


@router.post("/delegations", status_code=201)
async def create_delegation(body: CreateDelegationReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_delegation(session, body, ctx)


@router.post("/delegations/{delegation_id}/revoke")
async def revoke_delegation(delegation_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.revoke_delegation(session, delegation_id, ctx)


@router.get("/barrier-clearances")
async def list_barrier_clearances(ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_barrier_clearances(session, ctx.tenant_id)


@router.post("/barrier-clearances", status_code=201)
async def create_barrier_clearance(body: CreateBarrierClearanceReq, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_barrier_clearance(session, body, ctx)


@router.post("/barrier-clearances/{clearance_id}/revoke")
async def revoke_barrier_clearance(clearance_id: str, ctx: AuthContext = Depends(require_auth)):
    await _require_admin(ctx)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.revoke_barrier_clearance(session, clearance_id, ctx)
