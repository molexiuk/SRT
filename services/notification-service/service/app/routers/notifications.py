"""Notification inbox routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.services import notifications as svc

router = APIRouter(prefix="/v1/notifications", tags=["notifications"])


@router.get("")
async def list_notifications(
    unreadOnly: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_notifications(
            session, tenant_id=ctx.tenant_id, user_id=ctx.user_id, unread_only=unreadOnly, limit=limit
        )


@router.post("/read-all", status_code=204)
async def mark_all_read(ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        await svc.mark_all_notifications_read(session, tenant_id=ctx.tenant_id, user_id=ctx.user_id)


@router.post("/{notification_id}/read", status_code=204)
async def mark_read(notification_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        await svc.mark_notification_read(
            session, notification_id, tenant_id=ctx.tenant_id, user_id=ctx.user_id
        )
