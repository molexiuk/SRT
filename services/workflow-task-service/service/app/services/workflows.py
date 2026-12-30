"""Workflow projection query and ad-hoc task injection services (tenant-scoped)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.db import pdp
from app.events import emit_workflow_event
from app.schemas import AdhocTaskBody
from app.serializers import serialize_task


async def get_workflow_by_request(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    wf = (
        await session.execute(
            text("SELECT * FROM workflow_instances WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID)"),
            {"rid": request_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not wf:
        return {"status": "INITIALIZING", "requestId": request_id, "tasks": [], "edges": []}
    tasks = (
        await session.execute(
            text(
                "SELECT * FROM task_instances WHERE workflow_id = :wid AND tenant_id = CAST(:tid AS UUID) "
                "ORDER BY task_code"
            ),
            {"wid": str(wf["id"]), "tid": ctx.tenant_id},
        )
    ).mappings().all()
    if tasks:
        primary = tasks[0]
        resource: dict[str, Any] = {
            "type": "TASK",
            "id": str(primary["id"]),
            "ownerOrgId": str(primary["owner_org_id"]),
            "ownerTeamId": str(primary["owner_team_id"]),
            "ownerQueueId": str(primary["owner_queue_id"]),
            "barrierTags": list(wf.get("barrier_tags") or primary.get("barrier_tags") or []),
            "sensitivityTier": wf.get("sensitivity_tier") or primary.get("sensitivity_tier") or "PUBLIC_INTERNAL",
        }
        if wf.get("requester_user_id"):
            resource["requesterUserId"] = str(wf["requester_user_id"])
        if wf.get("legal_entity_id"):
            resource["legalEntityId"] = str(wf["legal_entity_id"])
        await pdp.check(ctx, "workflow:task:read", resource, anti_enumeration_404=True)
    tids = [str(t["id"]) for t in tasks]
    edges = []
    if tids:
        erows = (
            await session.execute(
                text(
                    "SELECT predecessor_task_id, successor_task_id FROM task_dependencies "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND predecessor_task_id = ANY(CAST(:tids AS UUID[]))"
                ),
                {"tid": ctx.tenant_id, "tids": tids},
            )
        ).mappings().all()
        edges = [
            {"predecessorTaskId": str(e["predecessor_task_id"]), "successorTaskId": str(e["successor_task_id"])}
            for e in erows
        ]
    return {
        "id": str(wf["id"]),
        "requestId": str(wf["request_id"]),
        "templateVersionId": str(wf["template_version_id"]),
        "temporalWorkflowId": wf["temporal_workflow_id"],
        "status": wf["status"],
        "tasks": [serialize_task(t) for t in tasks],
        "edges": edges,
    }


async def create_adhoc_task(
    session: AsyncSession, request_id: str, body: AdhocTaskBody, ctx: AuthContext
) -> dict[str, Any]:
    wf = (
        await session.execute(
            text("SELECT * FROM workflow_instances WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID)"),
            {"rid": request_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not wf:
        raise ProblemError(404, "ERR_WORKFLOW_NOT_FOUND", "Workflow instance not found for request")
    sample_task = (
        await session.execute(
            text(
                "SELECT owner_org_id, owner_team_id, owner_queue_id, barrier_tags, sensitivity_tier "
                "FROM task_instances "
                "WHERE workflow_id = :wid AND tenant_id = CAST(:tid AS UUID) "
                "ORDER BY task_code ASC LIMIT 1"
            ),
            {"wid": str(wf["id"]), "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not sample_task:
        raise ProblemError(409, "ERR_WORKFLOW_EMPTY", "Workflow has no base task context yet")

    org_id = str(sample_task["owner_org_id"])
    team_id = str(sample_task["owner_team_id"])
    queue_id = str(sample_task["owner_queue_id"])
    barriers = list(wf.get("barrier_tags") or sample_task.get("barrier_tags") or [])
    sensitivity = wf.get("sensitivity_tier") or sample_task.get("sensitivity_tier") or "PUBLIC_INTERNAL"
    resource: dict[str, Any] = {
        "type": "TASK",
        "ownerQueueId": queue_id,
        "ownerTeamId": team_id,
        "ownerOrgId": org_id,
        "barrierTags": barriers,
        "sensitivityTier": sensitivity,
    }
    if wf.get("legal_entity_id"):
        resource["legalEntityId"] = str(wf["legal_entity_id"])
    await pdp.check(ctx, "workflow:task:add_adhoc", resource)

    if body.targetQueueId:
        compat = await pdp.check_target_queue(ctx, body.targetQueueId, barriers, sensitivity)
        if not compat.get("compatible"):
            raise ProblemError(403, "ERR_TARGET_INCOMPATIBLE", "Target queue incompatible")
        queue_id = body.targetQueueId
        team_id = compat["targetTeamId"]
        org_id = compat["targetOrgId"]

    seq = (await session.execute(text("SELECT nextval('task_number_seq')"))).scalar()
    tid = str(uuid.uuid4())
    tcode = f"ADHOC_{int(seq)}"
    tnum = f"TK-{int(seq)}"
    due_at = datetime.now(timezone.utc) + timedelta(hours=body.slaHours)
    row = (
        await session.execute(
            text(
                """
                INSERT INTO task_instances (
                    tenant_id, id, task_number, workflow_id, request_id, task_code, title, task_type, status,
                    owner_org_id, owner_team_id, owner_queue_id, barrier_tags, sensitivity_tier, due_at
                ) VALUES (
                    CAST(:ten_id AS UUID), :id, :tnum, :wid, :rid, :tcode, :title, :ttype, 'READY',
                    :oid, :tid, :qid, CAST(:barriers AS TEXT[]), :sens, :due
                ) RETURNING *
                """
            ),
            {
                "ten_id": ctx.tenant_id, "id": tid, "tnum": tnum, "wid": str(wf["id"]), "rid": request_id,
                "tcode": tcode, "title": body.title, "ttype": body.taskType,
                "oid": org_id, "tid": team_id, "qid": queue_id,
                "barriers": barriers, "sens": sensitivity, "due": due_at,
            },
        )
    ).mappings().one()
    await emit_workflow_event(
        session,
        event_type="workflow.task.status_changed.v1",
        aggregate_type="task",
        aggregate_id=tid,
        request_id=request_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        sensitivity=sensitivity,
        barrier_tags=barriers,
        data={"requestId": request_id, "taskId": tid, "taskCode": tcode, "newStatus": "READY", "adhoc": True},
    )
    await session.commit()
    return serialize_task(row)
