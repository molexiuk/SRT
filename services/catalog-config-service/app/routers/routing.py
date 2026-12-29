"""Routing rules and evaluation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import ReplaceRoutingRulesReq, RoutingEvalReq
from app.services import routing as svc

router = APIRouter(tags=["routing"])


@router.get("/v1/routing-rules")
async def list_routing_rules(requestTypeCode: str | None = Query(default=None), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_routing_rules(session, tenant_id=ctx.tenant_id, request_type_code=requestTypeCode)


@router.put("/v1/routing-rules")
async def replace_routing_rules(body: ReplaceRoutingRulesReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.replace_routing_rules(session, body, ctx)


@router.post("/v1/routing/evaluate")
async def evaluate_routing(body: RoutingEvalReq, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.evaluate_routing(session, body, tenant_id=ctx.tenant_id)
