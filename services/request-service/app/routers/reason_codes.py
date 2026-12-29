"""Reassignment reason codes HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateReasonCodeReq, UpdateReasonCodeReq
from app.services import reason_codes as svc

router = APIRouter(prefix="/v1/reassignment-reason-codes", tags=["reassignment-reason-codes"])


@router.get("")
async def list_reason_codes(
    includeInactive: bool = Query(default=False),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_reason_codes(session, tenant_id=ctx.tenant_id, include_inactive=includeInactive)


@router.get("/lookup")
async def lookup_reason_codes(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_reason_codes(session, tenant_id=ctx.tenant_id, q=q, limit=limit)


@router.post("", status_code=201)
async def create_reason_code(body: CreateReasonCodeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_reason_code(session, body, ctx)


@router.patch("/{code}")
async def update_reason_code(code: str, body: UpdateReasonCodeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_reason_code(session, code, body, ctx)
