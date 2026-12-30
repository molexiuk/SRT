"""Business calendar and holiday management routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session
from srt_common.errors import ProblemError

from app.db import SessionLocal, pdp
from app.schemas import AddBusinessHoursReq, CreateBusinessCalendarReq, CreateHolidayReq, UpdateBusinessCalendarReq
from app.services import calendars as svc

router = APIRouter(prefix="/v1/business-calendars", tags=["business-calendars"])


@router.get("")
async def list_calendars(
    includeInactive: bool = Query(default=False),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_calendars(session, tenant_id=ctx.tenant_id, include_inactive=includeInactive)


@router.get("/lookup")
async def lookup_calendars(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_calendars(session, tenant_id=ctx.tenant_id, q=q, limit=limit)


@router.post("", status_code=201)
async def create_calendar(body: CreateBusinessCalendarReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_calendar(session, body, ctx)


@router.patch("/{code}")
async def update_calendar(code: str, body: UpdateBusinessCalendarReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_calendar(session, code, body, ctx)


@router.post("/{code}/holidays", status_code=201)
async def add_holiday(code: str, body: CreateHolidayReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.add_holiday(session, code, body, ctx)


@router.delete("/{code}/holidays/{holiday_id}")
async def delete_holiday(code: str, holiday_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:routing:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.delete_holiday(session, code, holiday_id, ctx)


@router.post("/{code}/add-hours")
async def add_hours(code: str, body: AddBusinessHoursReq, ctx: AuthContext = Depends(require_auth)):
    if body.startAt:
        try:
            start_dt = datetime.fromisoformat(body.startAt.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ProblemError(400, "ERR_INVALID_TIMESTAMP", "startAt must be a valid ISO-8601 timestamp.") from exc
    else:
        start_dt = datetime.now(timezone.utc)
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        due, meta = await svc.compute_due_at(session, code, start_dt, body.hours, tenant_id=ctx.tenant_id)
    return {
        "calendarCode": meta["code"],
        "timezone": meta["timezone"],
        "workDays": meta["workDays"],
        "openHour": meta["openHour"],
        "closeHour": meta["closeHour"],
        "startAt": start_dt.astimezone(timezone.utc).isoformat(),
        "hours": body.hours,
        "dueAt": due.isoformat(),
    }
