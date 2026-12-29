"""Task queue queries, claiming, completion, four-eyes approval/rejection, and reassignment (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.db import pdp
from app.events import emit_workflow_event
from app.schemas import CompleteTaskBody, DecisionBody, ReassignTaskBody
from app.serializers import serialize_task
from app.temporal_runtime import get_temporal_client
from app.workflows import ServiceRequestWorkflow


def _task_resource(row: Any, *, maker_ids: list[str] | None = None) -> dict[str, Any]:
    res = {
        "type": "TASK",
        "id": str(row["id"]),
        "ownerQueueId": str(row["owner_queue_id"]),
        "ownerTeamId": str(row["owner_team_id"]),
        "ownerOrgId": str(row["owner_org_id"]),
    }
    if maker_ids is not None:
        res["makerUserIds"] = maker_ids
    return res


async def _fetch_task_or_404(session: AsyncSession, task_id: str, tenant_id: str) -> Any:
    row = (
        await session.execute(
            text("SELECT * FROM task_instances WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": task_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_TASK_NOT_FOUND", "Task not found")
    return row


async def _signal_task_action(session: AsyncSession, request_id: str, tenant_id: str, payload: dict[str, Any]) -> None:
    temporal_client = get_temporal_client()
    if temporal_client is not None:
        twid = (
            await session.execute(
                text(
                    "SELECT temporal_workflow_id FROM workflow_instances "
                    "WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID)"
                ),
                {"rid": request_id, "tid": tenant_id},
            )
        ).scalar()
        handle = temporal_client.get_workflow_handle(str(twid) if twid else f"sr-{request_id}")
        await handle.signal(ServiceRequestWorkflow.task_action, payload)


async def list_tasks(
    session: AsyncSession, ctx: AuthContext, *, tab: str = "queue_open", limit: int = 50
) -> dict[str, Any]:
    scope = await pdp.query_scope(ctx, "workflow:task:read", "TASK")
    where = [
        "tenant_id = CAST(:ten_id AS UUID)",
        "(owner_queue_id = ANY(CAST(:aq AS UUID[])) OR owner_team_id = ANY(CAST(:at AS UUID[])) OR assignee_user_id = :uid)",
    ]
    if tab == "assigned":
        where.append("assignee_user_id = :uid AND status NOT IN ('COMPLETED','SKIPPED','CANCELLED')")
    elif tab == "awaiting_approval":
        where.append("task_type = 'FOUR_EYES_APPROVAL' AND status IN ('READY','IN_PROGRESS')")
    elif tab == "blocked":
        where.append("status IN ('WAITING_EXTERNAL','BLOCKED')")
    else:
        where.append("status IN ('READY','IN_PROGRESS','WAITING_EXTERNAL')")

    rows = (
        await session.execute(
            text(f"SELECT * FROM task_instances WHERE {' AND '.join(where)} ORDER BY due_at ASC NULLS LAST LIMIT :limit"),
            {"ten_id": ctx.tenant_id, "aq": scope["allowedQueueIds"], "at": scope["allowedTeamIds"], "uid": ctx.user_id, "limit": limit},
        )
    ).mappings().all()
    return {"items": [serialize_task(r) for r in rows], "nextCursor": None}


async def claim_task(session: AsyncSession, task_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await _fetch_task_or_404(session, task_id, ctx.tenant_id)
    await pdp.check(ctx, "workflow:task:claim", _task_resource(row))
    upd = (
        await session.execute(
            text(
                "UPDATE task_instances SET assignee_user_id = :u, status = 'IN_PROGRESS', row_version = row_version + 1 "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": task_id, "tid": ctx.tenant_id, "u": ctx.user_id},
        )
    ).mappings().one()
    await session.commit()
    return serialize_task(upd)


async def complete_task(
    session: AsyncSession, task_id: str, body: CompleteTaskBody, ctx: AuthContext
) -> dict[str, Any]:
    row = await _fetch_task_or_404(session, task_id, ctx.tenant_id)
    await pdp.check(ctx, "workflow:task:complete", _task_resource(row))
    if row["status"] not in ("READY", "IN_PROGRESS", "WAITING_EXTERNAL"):
        raise ProblemError(409, "ERR_TASK_NOT_READY", f"Cannot complete task in status {row['status']}")

    if row["task_type"] == "DOC_VERIFICATION" and row["required_document_types"]:
        verified = set(
            (
                await session.execute(
                    text(
                        "SELECT document_type FROM verified_doc_refs "
                        "WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID)"
                    ),
                    {"rid": str(row["request_id"]), "tid": ctx.tenant_id},
                )
            ).scalars().all()
        )
        missing = set(row["required_document_types"]) - verified
        if missing:
            raise ProblemError(409, "ERR_DOCS_NOT_VERIFIED", f"Required documents not yet verified: {sorted(missing)}")

    upd = (
        await session.execute(
            text(
                """
                UPDATE task_instances
                SET status = 'COMPLETED', completed_by_user_id = :u, completed_on_behalf_of = :obo,
                    external_confirmation_ref = COALESCE(:eref, external_confirmation_ref),
                    output_payload = CAST(:outp AS JSONB), completed_at = NOW(), row_version = row_version + 1
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *
                """
            ),
            {
                "id": task_id,
                "tid": ctx.tenant_id,
                "u": ctx.user_id,
                "obo": ctx.on_behalf_of_user_id,
                "eref": body.externalConfirmationRef,
                "outp": json.dumps(body.outputPayload),
            },
        )
    ).mappings().one()
    await session.commit()
    await _signal_task_action(
        session,
        str(row["request_id"]),
        ctx.tenant_id,
        {"action": "complete", "taskCode": row["task_code"], "actorUserId": ctx.user_id},
    )
    return serialize_task(upd)


async def approve_task(session: AsyncSession, task_id: str, body: DecisionBody, ctx: AuthContext) -> dict[str, Any]:
    row = await _fetch_task_or_404(session, task_id, ctx.tenant_id)
    maker_ids: list[str] = []
    if row["distinct_from_task_codes"]:
        mrows = (
            await session.execute(
                text(
                    """
                    SELECT DISTINCT completed_by_user_id FROM task_instances
                    WHERE workflow_id = :wid AND tenant_id = CAST(:tid AS UUID)
                      AND task_code = ANY(:codes) AND completed_by_user_id IS NOT NULL
                    """
                ),
                {"wid": str(row["workflow_id"]), "tid": ctx.tenant_id, "codes": list(row["distinct_from_task_codes"])},
            )
        ).scalars().all()
        maker_ids = [str(m) for m in mrows]

    await pdp.check(ctx, "workflow:task:approve", _task_resource(row, maker_ids=maker_ids))
    await session.execute(
        text(
            """
            INSERT INTO task_approvals (tenant_id, id, task_id, decision, maker_user_ids, checker_user_id, checker_on_behalf_of, note)
            VALUES (CAST(:ten_id AS UUID), :id, :tid, 'APPROVED', CAST(:makers AS UUID[]), :checker, :obo, :note)
            """
        ),
        {
            "ten_id": ctx.tenant_id,
            "id": str(uuid.uuid4()),
            "tid": task_id,
            "makers": maker_ids,
            "checker": ctx.user_id,
            "obo": ctx.on_behalf_of_user_id,
            "note": body.note,
        },
    )
    upd = (
        await session.execute(
            text(
                "UPDATE task_instances SET status = 'COMPLETED', completed_by_user_id = :u, "
                "completed_at = NOW(), row_version = row_version + 1 "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": task_id, "tid": ctx.tenant_id, "u": ctx.user_id},
        )
    ).mappings().one()
    await session.commit()
    await _signal_task_action(
        session,
        str(row["request_id"]),
        ctx.tenant_id,
        {"action": "approve", "taskCode": row["task_code"], "actorUserId": ctx.user_id},
    )
    return serialize_task(upd)


async def reject_task(session: AsyncSession, task_id: str, body: DecisionBody, ctx: AuthContext) -> dict[str, Any]:
    row = await _fetch_task_or_404(session, task_id, ctx.tenant_id)
    await pdp.check(ctx, "workflow:task:reject", _task_resource(row))
    await session.execute(
        text(
            """
            INSERT INTO task_approvals (tenant_id, id, task_id, decision, maker_user_ids, checker_user_id, reason_code, note)
            VALUES (CAST(:ten_id AS UUID), :id, :tid, 'REJECTED', '{}', :checker, :rc, :note)
            """
        ),
        {"ten_id": ctx.tenant_id, "id": str(uuid.uuid4()), "tid": task_id, "checker": ctx.user_id, "rc": body.reasonCode or "REJECTED", "note": body.note},
    )
    await session.execute(
        text(
            "UPDATE task_instances SET status = 'PENDING_DEPS', row_version = row_version + 1 "
            "WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"
        ),
        {"id": task_id, "tid": ctx.tenant_id},
    )
    await session.commit()
    await _signal_task_action(
        session,
        str(row["request_id"]),
        ctx.tenant_id,
        {"action": "reject", "taskCode": row["task_code"], "reopenTaskCode": body.reopenTaskCode, "actorUserId": ctx.user_id},
    )
    return {"status": "REJECTED", "taskId": task_id}


async def reassign_task(
    session: AsyncSession, task_id: str, body: ReassignTaskBody, ctx: AuthContext
) -> dict[str, Any]:
    row = await _fetch_task_or_404(session, task_id, ctx.tenant_id)
    await pdp.check(ctx, "workflow:task:reassign", _task_resource(row))
    compat = await pdp.check_target_queue(ctx, body.targetQueueId, list(row["barrier_tags"] or []), "PUBLIC_INTERNAL")
    if not compat.get("compatible"):
        raise ProblemError(403, "ERR_TARGET_INCOMPATIBLE", "Target queue incompatible")
    upd = (
        await session.execute(
            text(
                "UPDATE task_instances SET owner_queue_id = :tq, owner_team_id = :tt, owner_org_id = :to, "
                "assignee_user_id = :tu, row_version = row_version + 1 "
                "WHERE id = :id AND tenant_id = CAST(:ten_id AS UUID) RETURNING *"
            ),
            {"id": task_id, "ten_id": ctx.tenant_id, "tq": body.targetQueueId, "tt": compat["targetTeamId"], "to": compat["targetOrgId"], "tu": body.targetUserId},
        )
    ).mappings().one()
    await emit_workflow_event(
        session,
        event_type="workflow.task.reassigned.v1",
        aggregate_type="task",
        aggregate_id=task_id,
        request_id=str(row["request_id"]),
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(upd["row_version"]),
        data={
            "taskId": task_id,
            "requestId": str(row["request_id"]),
            "fromQueueId": str(row["owner_queue_id"]),
            "toQueueId": body.targetQueueId,
            "reasonCode": body.reasonCode,
        },
    )
    await session.commit()
    return serialize_task(upd)
