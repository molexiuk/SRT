"""PDP authorization decision routes (tenant-scoped)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session
from srt_common.errors import ProblemError

from app.db import SessionLocal
from app.schemas import AuthzCheckReq, BatchCheckReq, QueryScopeReq, TargetQueueCompatReq
from app.services import pdp as svc

router = APIRouter(tags=["authz"])
MANAGE_PERM = "entitlement:org:manage"


async def _authorize_subject_access(ctx: AuthContext, target_user_id: str) -> None:
    """Allow service principals, self-inspection (in active tenant), or callers with entitlement:org:manage."""
    if ctx.is_service_principal:
        return
    deleg_ok: bool | None = None
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        caller = await svc.load_user_entitlements(session, ctx.user_id, ctx.tenant_id)
        if ctx.on_behalf_of_user_id and ctx.on_behalf_of_user_id != ctx.user_id:
            deleg_ok = await svc.has_active_delegation(
                session,
                delegator_user_id=ctx.on_behalf_of_user_id,
                delegate_user_id=ctx.user_id,
                permission=MANAGE_PERM,
                tenant_id=ctx.tenant_id,
            )
    if not caller:
        raise ProblemError(403, "ERR_TENANT_ACCESS_DENIED", "Caller is not active in the requested tenant")
    if target_user_id == ctx.user_id:
        return
    dec = svc.evaluate_check(
        caller, MANAGE_PERM, {"type": "CATALOG"}, ctx.user_id, ctx.on_behalf_of_user_id, delegation_valid=deleg_ok
    )
    if not dec.get("allowed"):
        raise ProblemError(
            403,
            dec.get("decisionCode", "ERR_MISSING_PERMISSION"),
            "Access denied",
            f"Inspecting another user's entitlements requires {MANAGE_PERM} or a service token",
        )


@router.get("/v1/users/{user_id}/profile")
async def get_user_profile(user_id: str, ctx: AuthContext = Depends(require_auth)):
    await _authorize_subject_access(ctx, user_id)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        prof = await svc.load_user_entitlements(session, user_id, ctx.tenant_id)
    if not prof:
        raise ProblemError(404, "ERR_USER_NOT_FOUND", "User not found")
    return prof


@router.post("/v1/authz/check")
async def authz_check(body: AuthzCheckReq, ctx: AuthContext = Depends(require_auth)):
    await _authorize_subject_access(ctx, body.actorUserId)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.run_authz_check(session, body, ctx)


@router.post("/v1/authz/batch-check")
async def authz_batch_check(body: BatchCheckReq, ctx: AuthContext = Depends(require_auth)):
    for target in {chk.actorUserId for chk in body.checks[:100]}:
        await _authorize_subject_access(ctx, target)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.run_batch_check(session, body, ctx.tenant_id)


@router.post("/v1/authz/query-scope")
async def authz_query_scope(body: QueryScopeReq, ctx: AuthContext = Depends(require_auth)):
    await _authorize_subject_access(ctx, body.actorUserId)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.compute_query_scope(session, body, ctx.tenant_id)


@router.post("/v1/authz/target-queue-compatibility")
async def target_queue_compatibility(body: TargetQueueCompatReq, ctx: AuthContext = Depends(require_auth)):
    await _authorize_subject_access(ctx, body.actorUserId)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.check_target_queue_compatibility(session, body, ctx.tenant_id)
