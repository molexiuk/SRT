"""SLA policy management service (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_catalog_event
from app.schemas import SlaPolicyReq
from app.serializers import serialize_sla_policy
from app.validators import validate_sla_targets


async def list_sla_policies(session: AsyncSession, *, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text("SELECT * FROM sla_policies WHERE tenant_id = CAST(:tid AS UUID) ORDER BY code"),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {"items": [serialize_sla_policy(r) for r in rows]}


async def create_sla_policy(session: AsyncSession, body: SlaPolicyReq, ctx: AuthContext) -> dict[str, Any]:
    validate_sla_targets(body.priorityTargets)
    pid = str(uuid.uuid4())
    code = body.code.strip().upper()
    cal = body.businessCalendarCode.strip().upper()
    if (
        await session.execute(
            text("SELECT 1 FROM sla_policies WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": code},
        )
    ).scalar():
        raise ProblemError(409, "ERR_SLA_POLICY_EXISTS", f"SLA policy {code} already exists")
    await session.execute(
        text(
            "INSERT INTO sla_policies (tenant_id, id, code, business_calendar_code, priority_targets_json) "
            "VALUES (CAST(:tid AS UUID), :id, :c, :cal, CAST(:t AS JSONB))"
        ),
        {"tid": ctx.tenant_id, "id": pid, "c": code, "cal": cal, "t": json.dumps(body.priorityTargets)},
    )
    await emit_catalog_event(
        session,
        event_type="catalog.sla_policy.saved.v1",
        aggregate_type="sla_policy",
        aggregate_id=pid,
        subject_code=code,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"policyId": pid, "code": code, "businessCalendarCode": cal},
    )
    await session.commit()
    return {"id": pid, "code": code, "businessCalendarCode": cal, "priorityTargets": body.priorityTargets}


async def update_sla_policy(
    session: AsyncSession, policy_id: str, body: SlaPolicyReq, ctx: AuthContext
) -> dict[str, Any]:
    validate_sla_targets(body.priorityTargets)
    code = body.code.strip().upper()
    cal = body.businessCalendarCode.strip().upper()
    row = (
        await session.execute(
            text(
                "UPDATE sla_policies SET code = :c, business_calendar_code = :cal, "
                "priority_targets_json = CAST(:t AS JSONB) "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": policy_id, "tid": ctx.tenant_id, "c": code, "cal": cal, "t": json.dumps(body.priorityTargets)},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_SLA_POLICY_NOT_FOUND", "SLA policy not found")
    await emit_catalog_event(
        session,
        event_type="catalog.sla_policy.saved.v1",
        aggregate_type="sla_policy",
        aggregate_id=policy_id,
        subject_code=code,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"policyId": policy_id, "code": code, "businessCalendarCode": cal},
    )
    await session.commit()
    return serialize_sla_policy(row)
