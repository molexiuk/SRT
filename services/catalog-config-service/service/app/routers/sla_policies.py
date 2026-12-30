"""SLA policy routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import SlaPolicyReq
from app.services import sla_policies as svc

router = APIRouter(prefix="/v1/sla-policies", tags=["sla-policies"])


@router.get("")
async def list_sla_policies(ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_sla_policies(session, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_sla_policy(body: SlaPolicyReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_sla_policy(session, body, ctx)


@router.put("/{policy_id}")
async def update_sla_policy(policy_id: str, body: SlaPolicyReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_sla_policy(session, policy_id, body, ctx)
