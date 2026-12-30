"""Task instance routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.schemas import CompleteTaskBody, DecisionBody, ReassignTaskBody
from app.services import tasks as svc

router = APIRouter(prefix="/v1/tasks", tags=["tasks"])


@router.get("")
async def list_tasks(
    tab: str = Query(default="queue_open"),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_tasks(session, ctx, tab=tab, limit=limit)


@router.post("/{task_id}/claim")
async def claim_task(task_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.claim_task(session, task_id, ctx)


@router.post("/{task_id}/complete")
async def complete_task(task_id: str, body: CompleteTaskBody, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.complete_task(session, task_id, body, ctx)


@router.post("/{task_id}/approve")
async def approve_task(task_id: str, body: DecisionBody, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.approve_task(session, task_id, body, ctx)


@router.post("/{task_id}/reject")
async def reject_task(task_id: str, body: DecisionBody, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.reject_task(session, task_id, body, ctx)


@router.post("/{task_id}/reassign")
async def reassign_task(task_id: str, body: ReassignTaskBody, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.reassign_task(session, task_id, body, ctx)
