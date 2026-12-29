"""Reassignment reason codes registry service (owned by request-service, tenant-scoped)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_request_event
from app.schemas import CreateReasonCodeReq, UpdateReasonCodeReq


def _rc_agg_id(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt:reason-code:{code}"))


async def list_reason_codes(
    session: AsyncSession, *, tenant_id: str, include_inactive: bool = False
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT code, label, description, sort_order, active
                FROM reassignment_reason_codes
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:inc AS BOOLEAN) = TRUE OR active = TRUE)
                ORDER BY sort_order, code
                """
            ),
            {"tid": tenant_id, "inc": include_inactive},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "code": r["code"],
                "label": r["label"],
                "description": r["description"],
                "sortOrder": int(r["sort_order"]),
                "active": bool(r["active"]),
            }
            for r in rows
        ]
    }


async def lookup_reason_codes(
    session: AsyncSession, *, tenant_id: str, q: str | None = None, limit: int = 50
) -> dict[str, Any]:
    ql = q.strip() if q and q.strip() else None
    rows = (
        await session.execute(
            text(
                """
                SELECT code, label, description, sort_order
                FROM reassignment_reason_codes
                WHERE tenant_id = CAST(:tid AS UUID) AND active = TRUE
                  AND (CAST(:q AS TEXT) IS NULL OR code ILIKE '%' || CAST(:q AS TEXT) || '%' OR label ILIKE '%' || CAST(:q AS TEXT) || '%')
                ORDER BY sort_order, code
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
                "label": r["label"],
                "meta": {"description": r["description"], "sortOrder": int(r["sort_order"])},
            }
            for r in rows
        ]
    }


async def assert_valid_reason_code(session: AsyncSession, code: str, *, tenant_id: str) -> str:
    norm = (code or "").strip().upper()
    ok = (
        await session.execute(
            text(
                "SELECT 1 FROM reassignment_reason_codes "
                "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c AND active = TRUE"
            ),
            {"tid": tenant_id, "c": norm},
        )
    ).scalar()
    if not ok:
        raise ProblemError(400, "ERR_INVALID_REASON_CODE", f"Unknown or inactive reassignment reason code: {norm}")
    return norm


async def create_reason_code(
    session: AsyncSession, body: CreateReasonCodeReq, ctx: AuthContext
) -> dict[str, Any]:
    code = body.code.strip().upper()
    try:
        await session.execute(
            text(
                "INSERT INTO reassignment_reason_codes (tenant_id, code, label, description, sort_order, active) "
                "VALUES (CAST(:tid AS UUID), :c, :l, :d, :o, TRUE)"
            ),
            {"tid": ctx.tenant_id, "c": code, "l": body.label.strip(), "d": (body.description or "").strip() or None, "o": body.sortOrder},
        )
        await emit_request_event(
            session,
            event_type="request.reason_code.created.v1",
            request_id=_rc_agg_id(code),
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=1,
            data={"code": code, "label": body.label.strip()},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_REASON_CODE_EXISTS", f"Reason code {code} already exists.") from exc
    return {"code": code, "label": body.label.strip(), "description": (body.description or "").strip() or None, "sortOrder": body.sortOrder, "active": True}


async def update_reason_code(
    session: AsyncSession, code: str, body: UpdateReasonCodeReq, ctx: AuthContext
) -> dict[str, Any]:
    norm = code.strip().upper()
    cur = (
        await session.execute(
            text("SELECT * FROM reassignment_reason_codes WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": norm},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_REASON_CODE_NOT_FOUND", f"Reason code {norm} not found.")
    raw = body.model_dump(exclude_unset=True)
    new_label = body.label.strip() if body.label else cur["label"]
    new_desc = ((body.description or "").strip() or None) if "description" in raw else cur["description"]
    new_order = body.sortOrder if body.sortOrder is not None else int(cur["sort_order"])
    new_active = body.active if body.active is not None else bool(cur["active"])
    await session.execute(
        text(
            "UPDATE reassignment_reason_codes SET label = :l, description = :d, sort_order = :o, active = :act "
            "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
        ),
        {"tid": ctx.tenant_id, "c": norm, "l": new_label, "d": new_desc, "o": new_order, "act": new_active},
    )
    await emit_request_event(
        session,
        event_type="request.reason_code.updated.v1",
        request_id=_rc_agg_id(norm),
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=1,
        data={"code": norm, "active": new_active},
    )
    await session.commit()
    return {"code": norm, "label": new_label, "description": new_desc, "sortOrder": new_order, "active": new_active}
