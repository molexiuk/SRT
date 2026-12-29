"""Workflow instance and ad-hoc task routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.schemas import AdhocTaskBody
from app.services import workflows as svc

router = APIRouter(prefix="/v1/workflows", tags=["workflows"])


@router.get("/by-request/{request_id}")
async def get_workflow_by_request(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_workflow_by_request(session, request_id, tenant_id=ctx.tenant_id)


@router.post("/by-request/{request_id}/tasks", status_code=201)
async def create_adhoc_task(request_id: str, body: AdhocTaskBody, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_adhoc_task(session, request_id, body, ctx)
