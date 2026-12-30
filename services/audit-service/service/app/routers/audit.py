"""Audit query and integrity verification routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import VerifyChainReq
from app.services import audit as svc

router = APIRouter(prefix="/v1/audit", tags=["audit"])


@router.get("/events")
async def query_audit_events(
    requestId: str | None = Query(default=None),
    eventType: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    ctx: AuthContext = Depends(require_auth),
):
    await pdp.check(ctx, "audit:log:read", {"type": "AUDIT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.query_audit_events(
            session,
            tenant_id=ctx.tenant_id,
            request_id=requestId,
            event_type=eventType,
            outcome=outcome,
            limit=limit,
        )


@router.post("/integrity/verify")
async def verify_integrity(body: VerifyChainReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "audit:log:read", {"type": "AUDIT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.verify_chain_integrity(session, body.partitionMonth, tenant_id=ctx.tenant_id)
