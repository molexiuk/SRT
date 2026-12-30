"""Business calendar and holiday registry service."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_catalog_event
from app.schemas import CreateBusinessCalendarReq, CreateHolidayReq, UpdateBusinessCalendarReq


def _cal_agg_id(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt:business-calendar:{code}"))


def _validate_timezone(tz_name: str) -> str:
    norm = (tz_name or "UTC").strip() or "UTC"
    try:
        ZoneInfo(norm)
    except (ZoneInfoNotFoundError, Exception) as exc:
        raise ProblemError(400, "ERR_INVALID_TIMEZONE", f"Unknown IANA timezone: {norm} (e.g. Europe/Berlin, America/New_York, UTC).") from exc
    return norm


def _validate_hours(open_hour: int, close_hour: int) -> None:
    if close_hour <= open_hour:
        raise ProblemError(400, "ERR_INVALID_HOURS", "closeHour must be greater than openHour.")


def _validate_work_days(work_days: list[int]) -> list[int]:
    cleaned = sorted({int(d) for d in work_days if 1 <= int(d) <= 7})
    if not cleaned:
        raise ProblemError(400, "ERR_INVALID_WORK_DAYS", "workDays must include at least one day (1=Mon..7=Sun).")
    return cleaned


async def list_calendars(
    session: AsyncSession, *, tenant_id: str, include_inactive: bool = False
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT code, name, timezone, work_days, open_hour, close_hour, active
                FROM business_calendars
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:inc AS BOOLEAN) = TRUE OR active = TRUE)
                ORDER BY code
                """
            ),
            {"tid": tenant_id, "inc": include_inactive},
        )
    ).mappings().all()
    hrows = (
        await session.execute(
            text(
                "SELECT id, calendar_code, holiday_date, label FROM business_calendar_holidays "
                "WHERE tenant_id = CAST(:tid AS UUID) "
                "ORDER BY calendar_code, holiday_date"
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    by_cal: dict[str, list[dict[str, Any]]] = {}
    for h in hrows:
        by_cal.setdefault(h["calendar_code"], []).append(
            {
                "id": str(h["id"]),
                "calendarCode": h["calendar_code"],
                "holidayDate": h["holiday_date"].isoformat(),
                "label": h["label"],
            }
        )
    return {
        "items": [
            {
                "code": r["code"],
                "name": r["name"],
                "timezone": r["timezone"],
                "workDays": list(r["work_days"] or []),
                "openHour": int(r["open_hour"]),
                "closeHour": int(r["close_hour"]),
                "active": bool(r["active"]),
                "holidays": by_cal.get(r["code"], []),
            }
            for r in rows
        ]
    }


async def lookup_calendars(
    session: AsyncSession, *, tenant_id: str, q: str | None = None, limit: int = 50
) -> dict[str, Any]:
    ql = q.strip() if q and q.strip() else None
    rows = (
        await session.execute(
            text(
                """
                SELECT c.code, c.name, c.timezone, c.work_days, c.open_hour, c.close_hour,
                       (SELECT COUNT(*) FROM business_calendar_holidays h
                        WHERE h.tenant_id = CAST(:tid AS UUID) AND h.calendar_code = c.code) AS holiday_count
                FROM business_calendars c
                WHERE c.tenant_id = CAST(:tid AS UUID) AND c.active = TRUE
                  AND (CAST(:q AS TEXT) IS NULL OR c.code ILIKE '%' || CAST(:q AS TEXT) || '%' OR c.name ILIKE '%' || CAST(:q AS TEXT) || '%')
                ORDER BY c.code
                LIMIT :lim
                """
            ),
            {"tid": tenant_id, "q": ql, "lim": max(1, min(limit, 100))},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": r["code"],
                "label": f"{r['name']} ({r['code']})",
                "meta": {
                    "timezone": r["timezone"],
                    "workDays": list(r["work_days"] or []),
                    "openHour": int(r["open_hour"]),
                    "closeHour": int(r["close_hour"]),
                    "holidayCount": int(r["holiday_count"]),
                },
            }
            for r in rows
        ]
    }


async def create_calendar(
    session: AsyncSession, body: CreateBusinessCalendarReq, ctx: AuthContext
) -> dict[str, Any]:
    code = body.code.strip().upper()
    tz_name = _validate_timezone(body.timezone)
    _validate_hours(body.openHour, body.closeHour)
    wdays = _validate_work_days(body.workDays)
    try:
        await session.execute(
            text(
                "INSERT INTO business_calendars (tenant_id, code, name, timezone, work_days, open_hour, close_hour, active) "
                "VALUES (CAST(:tid AS UUID), :c, :n, :tz, CAST(:wd AS INTEGER[]), :oh, :ch, TRUE)"
            ),
            {"tid": ctx.tenant_id, "c": code, "n": body.name.strip(), "tz": tz_name, "wd": wdays, "oh": body.openHour, "ch": body.closeHour},
        )
        await emit_catalog_event(
            session,
            event_type="catalog.business_calendar.created.v1",
            aggregate_type="business_calendar",
            aggregate_id=_cal_agg_id(code),
            subject_code=code,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            data={"code": code, "timezone": tz_name},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_CALENDAR_EXISTS", f"Business calendar {code} already exists.") from exc
    return {"code": code, "name": body.name.strip(), "timezone": tz_name, "workDays": wdays, "openHour": body.openHour, "closeHour": body.closeHour, "active": True, "holidays": []}


async def update_calendar(
    session: AsyncSession, code: str, body: UpdateBusinessCalendarReq, ctx: AuthContext
) -> dict[str, Any]:
    norm = code.strip().upper()
    cur = (
        await session.execute(
            text("SELECT * FROM business_calendars WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": norm},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_CALENDAR_NOT_FOUND", f"Business calendar {norm} not found.")
    oh = body.openHour if body.openHour is not None else int(cur["open_hour"])
    ch = body.closeHour if body.closeHour is not None else int(cur["close_hour"])
    _validate_hours(oh, ch)
    wdays = _validate_work_days(body.workDays) if body.workDays is not None else list(cur["work_days"] or [])
    new_name = body.name.strip() if body.name else cur["name"]
    new_tz = _validate_timezone(body.timezone) if body.timezone else cur["timezone"]
    new_active = body.active if body.active is not None else bool(cur["active"])
    await session.execute(
        text(
            "UPDATE business_calendars SET name = :n, timezone = :tz, work_days = CAST(:wd AS INTEGER[]), "
            "open_hour = :oh, close_hour = :ch, active = :act "
            "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
        ),
        {"tid": ctx.tenant_id, "c": norm, "n": new_name, "tz": new_tz, "wd": wdays, "oh": oh, "ch": ch, "act": new_active},
    )
    await emit_catalog_event(
        session,
        event_type="catalog.business_calendar.updated.v1",
        aggregate_type="business_calendar",
        aggregate_id=_cal_agg_id(norm),
        subject_code=norm,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": norm, "active": new_active},
    )
    await session.commit()
    return {"code": norm, "name": new_name, "timezone": new_tz, "workDays": wdays, "openHour": oh, "closeHour": ch, "active": new_active}


async def add_holiday(
    session: AsyncSession, code: str, body: CreateHolidayReq, ctx: AuthContext
) -> dict[str, Any]:
    norm = code.strip().upper()
    if not (
        await session.execute(
            text("SELECT 1 FROM business_calendars WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": norm},
        )
    ).scalar():
        raise ProblemError(404, "ERR_CALENDAR_NOT_FOUND", f"Business calendar {norm} not found.")
    try:
        hdate = date.fromisoformat(body.holidayDate)
    except ValueError as exc:
        raise ProblemError(400, "ERR_INVALID_DATE", "holidayDate must be a valid YYYY-MM-DD date.") from exc
    hid = str(uuid.uuid4())
    try:
        await session.execute(
            text(
                "INSERT INTO business_calendar_holidays (tenant_id, id, calendar_code, holiday_date, label) "
                "VALUES (CAST(:tid AS UUID), :id, :c, :d, :lbl)"
            ),
            {"tid": ctx.tenant_id, "id": hid, "c": norm, "d": hdate, "lbl": body.label.strip()},
        )
        await emit_catalog_event(
            session,
            event_type="catalog.business_calendar.holiday_added.v1",
            aggregate_type="business_calendar",
            aggregate_id=_cal_agg_id(norm),
            subject_code=norm,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            data={"code": norm, "holidayDate": body.holidayDate, "label": body.label.strip()},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_HOLIDAY_EXISTS", f"Holiday {body.holidayDate} already exists on {norm}.") from exc
    return {"id": hid, "calendarCode": norm, "holidayDate": body.holidayDate, "label": body.label.strip()}


async def delete_holiday(
    session: AsyncSession, code: str, holiday_id: str, ctx: AuthContext
) -> dict[str, Any]:
    norm = code.strip().upper()
    row = (
        await session.execute(
            text(
                "DELETE FROM business_calendar_holidays "
                "WHERE id = :hid AND calendar_code = :c AND tenant_id = CAST(:tid AS UUID) "
                "RETURNING holiday_date"
            ),
            {"hid": holiday_id, "c": norm, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_HOLIDAY_NOT_FOUND", "Holiday not found on calendar.")
    await emit_catalog_event(
        session,
        event_type="catalog.business_calendar.holiday_removed.v1",
        aggregate_type="business_calendar",
        aggregate_id=_cal_agg_id(norm),
        subject_code=norm,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": norm, "holidayDate": row["holiday_date"].isoformat()},
    )
    await session.commit()
    return {"deleted": True, "id": holiday_id, "calendarCode": norm}


def add_business_hours(
    start_dt: datetime,
    hours: float,
    *,
    tz_name: str,
    work_days: list[int],
    open_hour: int,
    close_hour: int,
    holiday_dates: set[date],
) -> datetime:
    """Advance start_dt by business hours respecting timezone (DST-aware), work days, hours, and holidays."""
    try:
        tz: ZoneInfo | timezone = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, Exception):
        tz = timezone.utc

    if start_dt.tzinfo is None:
        start_dt = start_dt.replace(tzinfo=timezone.utc)
    remaining_sec = max(0.0, float(hours) * 3600.0)
    if remaining_sec <= 0:
        return start_dt.astimezone(timezone.utc)

    work_set = {int(d) for d in work_days if 1 <= int(d) <= 7} or {1, 2, 3, 4, 5}
    cur = start_dt.astimezone(tz)
    oh = max(0, min(int(open_hour), 23))
    ch = max(oh + 1, min(int(close_hour), 24))

    for _ in range(3650):
        d = cur.date()
        if d.isoweekday() not in work_set or d in holiday_dates:
            nd = d + timedelta(days=1)
            cur = datetime(nd.year, nd.month, nd.day, 0, 0, tzinfo=tz)
            continue

        day_open = datetime(d.year, d.month, d.day, oh, 0, tzinfo=tz)
        if ch == 24:
            nd = d + timedelta(days=1)
            day_close = datetime(nd.year, nd.month, nd.day, 0, 0, tzinfo=tz)
        else:
            day_close = datetime(d.year, d.month, d.day, ch, 0, tzinfo=tz)

        cur_utc = cur.astimezone(timezone.utc)
        open_utc = day_open.astimezone(timezone.utc)
        close_utc = day_close.astimezone(timezone.utc)
        if cur_utc < open_utc:
            cur_utc = open_utc
        if cur_utc >= close_utc:
            nd = d + timedelta(days=1)
            cur = datetime(nd.year, nd.month, nd.day, 0, 0, tzinfo=tz)
            continue

        available_sec = (close_utc - cur_utc).total_seconds()
        if remaining_sec <= available_sec:
            return cur_utc + timedelta(seconds=remaining_sec)

        remaining_sec -= available_sec
        nd = d + timedelta(days=1)
        cur = datetime(nd.year, nd.month, nd.day, 0, 0, tzinfo=tz)

    return start_dt.astimezone(timezone.utc) + timedelta(hours=hours)


async def compute_due_at(
    session: AsyncSession, calendar_code: str, start_dt: datetime, hours: float, *, tenant_id: str
) -> tuple[datetime, dict[str, Any]]:
    norm = (calendar_code or "GLOBAL").strip().upper()
    cal = (
        await session.execute(
            text(
                "SELECT code, name, timezone, work_days, open_hour, close_hour FROM business_calendars "
                "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
            ),
            {"tid": tenant_id, "c": norm},
        )
    ).mappings().first()
    if not cal:
        return start_dt.astimezone(timezone.utc) + timedelta(hours=hours), {
            "code": norm,
            "timezone": "UTC",
            "workDays": [1, 2, 3, 4, 5, 6, 7],
            "openHour": 0,
            "closeHour": 24,
        }
    hrows = (
        await session.execute(
            text(
                "SELECT holiday_date FROM business_calendar_holidays "
                "WHERE tenant_id = CAST(:tid AS UUID) AND calendar_code = :c"
            ),
            {"tid": tenant_id, "c": norm},
        )
    ).scalars().all()
    due = add_business_hours(
        start_dt,
        hours,
        tz_name=cal["timezone"],
        work_days=list(cal["work_days"] or [1, 2, 3, 4, 5]),
        open_hour=int(cal["open_hour"]),
        close_hour=int(cal["close_hour"]),
        holiday_dates=set(hrows),
    )
    return due, {
        "code": cal["code"],
        "timezone": cal["timezone"],
        "workDays": list(cal["work_days"] or []),
        "openHour": int(cal["open_hour"]),
        "closeHour": int(cal["close_hour"]),
    }
