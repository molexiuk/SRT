"""Temporal client lifecycle, worker loop, and workflow projection activities (tenant-scoped)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from sqlalchemy import text
from temporalio import activity
from temporalio.api.enums.v1 import IndexedValueType
from temporalio.api.operatorservice.v1 import AddSearchAttributesRequest, ListSearchAttributesRequest
from temporalio.client import Client as TemporalClient
from temporalio.worker import Worker

from srt_common.rls import set_scoped_guc, tenant_session

from app.config import OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, OIDC_ISSUER, RULES_ENGINE_URL, TEMPORAL_HOST, TEMPORAL_NAMESPACE, TEMPORAL_TASK_QUEUE
from app.db import SessionLocal
from app.events import emit_workflow_event
from app.workflows import ServiceRequestWorkflow, StartWorkflowInput

logger = logging.getLogger(__name__)

_temporal_client: TemporalClient | None = None
_tenant_sa_ready: bool = False


def get_temporal_client() -> TemporalClient | None:
    return _temporal_client


def is_tenant_search_attr_ready() -> bool:
    return _tenant_sa_ready


async def _ensure_tenant_search_attribute(client: TemporalClient) -> None:
    global _tenant_sa_ready
    try:
        listed = await client.operator_service.list_search_attributes(
            ListSearchAttributesRequest(namespace=TEMPORAL_NAMESPACE)
        )
        if "TenantId" in listed.custom_attributes:
            _tenant_sa_ready = True
            return
        await client.operator_service.add_search_attributes(
            AddSearchAttributesRequest(
                namespace=TEMPORAL_NAMESPACE,
                search_attributes={"TenantId": IndexedValueType.INDEXED_VALUE_TYPE_KEYWORD},
            )
        )
        _tenant_sa_ready = True
        logger.info("Registered Temporal custom search attribute TenantId (Keyword)")
    except Exception as exc:
        logger.warning("Could not verify/register Temporal TenantId search attribute: %s", exc)
        _tenant_sa_ready = False


async def _lookup_wf_tenant(request_id: str) -> str:
    async with SessionLocal() as lookup_sess:
        await set_scoped_guc(lookup_sess, "app.lookup_request_id", request_id)
        tid = (
            await lookup_sess.execute(
                text("SELECT tenant_id FROM workflow_instances WHERE request_id = :rid"),
                {"rid": request_id},
            )
        ).scalar()
    if not tid:
        raise RuntimeError(f"Unable to resolve tenant_id for workflow request={request_id}")
    return str(tid)


@activity.defn(name="evaluate_activation_conditions_activity")
async def evaluate_activation_conditions_activity(
    task_conditions: list[dict[str, Any]],
    routing_attributes: dict[str, Any],
    tenant_id: str,
    correlation_id: str,
) -> dict[str, bool]:
    if not task_conditions:
        return {}
    async with httpx.AsyncClient(timeout=5.0) as client:
        tok_resp = await client.post(
            f"{OIDC_ISSUER}/oauth/token",
            data={
                "grant_type": "client_credentials",
                "client_id": OIDC_CLIENT_ID,
                "client_secret": OIDC_CLIENT_SECRET,
            },
        )
        if tok_resp.status_code != 200:
            raise RuntimeError(f"Failed acquiring service JWT for rules-engine: HTTP {tok_resp.status_code}")
        svc_token = tok_resp.json()["access_token"]
        resp = await client.post(
            f"{RULES_ENGINE_URL}/v1/rules/evaluate-batch",
            json={
                "items": [
                    {"predicate": item["predicate"], "data": routing_attributes}
                    for item in task_conditions
                ]
            },
            headers={
                "Authorization": f"Bearer {svc_token}",
                "X-Tenant-Id": tenant_id,
                "X-Correlation-Id": correlation_id,
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"rules-engine-service returned HTTP {resp.status_code}")
    results = resp.json().get("results", [])
    return {
        str(item["taskCode"]): bool(matched)
        for item, matched in zip(task_conditions, results)
    }


@activity.defn(name="materialize_workflow_projection")
async def materialize_workflow_projection(inp: StartWorkflowInput, initial_states: dict[str, str]) -> None:
    if not inp.tenant_id:
        raise ValueError("StartWorkflowInput missing required tenant_id")
    tenant_id = str(uuid.UUID(inp.tenant_id))
    twid = f"sr-{tenant_id}-{inp.request_id}"
    async with tenant_session(SessionLocal, tenant_id) as session:
        await session.execute(
            text(
                """
                INSERT INTO workflow_instances (
                    tenant_id, id, request_id, template_version_id, temporal_workflow_id, status,
                    requester_user_id, legal_entity_id, sensitivity_tier, barrier_tags
                ) VALUES (
                    CAST(:ten_id AS UUID), :id, :rid, :tvid, :twid, 'ACTIVE',
                    CAST(:req_uid AS UUID), CAST(:le_id AS UUID), :sens, CAST(:barriers AS TEXT[])
                )
                ON CONFLICT (request_id) DO NOTHING
                """
            ),
            {
                "ten_id": tenant_id,
                "id": inp.workflow_id,
                "rid": inp.request_id,
                "tvid": inp.template_version_id,
                "twid": twid,
                "req_uid": inp.requester_user_id,
                "le_id": inp.legal_entity_id,
                "sens": inp.sensitivity_tier or "PUBLIC_INTERNAL",
                "barriers": list(inp.barrier_tags or []),
            },
        )
        code_to_id: dict[str, str] = {}
        now = datetime.now(timezone.utc)
        for t in inp.template_doc.get("tasks", []):
            code = t["taskCode"]
            tid = str(uuid.uuid4())
            code_to_id[code] = tid
            seq = (await session.execute(text("SELECT nextval('task_number_seq')"))).scalar()
            due = now + timedelta(hours=float(t.get("slaHours", 4)))
            await session.execute(
                text(
                    """
                    INSERT INTO task_instances (
                        tenant_id, id, task_number, workflow_id, request_id, task_code, title, task_type, status,
                        owner_org_id, owner_team_id, owner_queue_id,
                        distinct_from_task_codes, required_document_types, on_reject_reopen_code,
                        barrier_tags, sensitivity_tier, due_at
                    ) VALUES (
                        CAST(:ten_id AS UUID), :id, :tnum, :wid, :rid, :code, :title, :ttype, :st,
                        :org, :team, :queue, :distinct, :reqdocs, :reopen,
                        CAST(:barriers AS TEXT[]), :sens, :due
                    )
                    ON CONFLICT (workflow_id, task_code) DO NOTHING
                    """
                ),
                {
                    "ten_id": tenant_id,
                    "id": tid,
                    "tnum": f"TSK-2026-{int(seq):06d}",
                    "wid": inp.workflow_id,
                    "rid": inp.request_id,
                    "code": code,
                    "title": t["title"],
                    "ttype": t["taskType"],
                    "st": initial_states.get(code, "PENDING_DEPS"),
                    "org": inp.owner_org_id,
                    "team": inp.owner_team_id,
                    "queue": inp.owner_queue_id,
                    "distinct": t.get("distinctFromTaskCodes", []),
                    "reqdocs": t.get("requiredDocumentTypes", []),
                    "reopen": t.get("onRejectReopenTaskCode"),
                    "barriers": list(inp.barrier_tags or []),
                    "sens": inp.sensitivity_tier or "PUBLIC_INTERNAL",
                    "due": due,
                },
            )
        for e in inp.template_doc.get("edges", []):
            pid, sid = code_to_id.get(e["from"]), code_to_id.get(e["to"])
            if pid and sid:
                await session.execute(
                    text(
                        "INSERT INTO task_dependencies (tenant_id, predecessor_task_id, successor_task_id) "
                        "VALUES (CAST(:ten_id AS UUID), :p, :s) ON CONFLICT DO NOTHING"
                    ),
                    {"ten_id": tenant_id, "p": pid, "s": sid},
                )
        await emit_workflow_event(
            session,
            event_type="workflow.instance.started.v1",
            aggregate_type="workflow",
            aggregate_id=inp.workflow_id,
            request_id=inp.request_id,
            actor_user_id=inp.actor_user_id,
            correlation_id=inp.correlation_id or str(uuid.uuid4()),
            tenant_id=tenant_id,
            data={
                "workflowId": inp.workflow_id,
                "requestId": inp.request_id,
                "templateVersionId": inp.template_version_id,
                "taskCount": len(code_to_id),
            },
        )
        await session.commit()


@activity.defn(name="update_task_status_activity")
async def update_task_status_activity(
    request_id: str, task_code: str, new_status: str, correlation_id: str, actor_user_id: str
) -> None:
    tenant_id = await _lookup_wf_tenant(request_id)
    async with tenant_session(SessionLocal, tenant_id) as session:
        row = (
            await session.execute(
                text(
                    """
                    UPDATE task_instances SET status = CAST(:st AS VARCHAR), row_version = row_version + 1,
                        attempt_number = CASE
                            WHEN CAST(:st AS VARCHAR) IN ('READY','WAITING_EXTERNAL')
                             AND status IN ('COMPLETED','REJECTED')
                            THEN attempt_number + 1 ELSE attempt_number END
                    WHERE request_id = :rid AND tenant_id = CAST(:ten_id AS UUID) AND task_code = :code
                    RETURNING id, task_type, row_version
                    """
                ),
                {"rid": request_id, "ten_id": tenant_id, "code": task_code, "st": new_status},
            )
        ).mappings().first()
        if row:
            suggested = None
            if row["task_type"] == "CLIENT_DOC_COLLECTION" and new_status == "WAITING_EXTERNAL":
                suggested = "AWAITING_CLIENT"
            elif row["task_type"] in ("DOC_VERIFICATION", "FOUR_EYES_APPROVAL") and new_status == "READY":
                suggested = "AWAITING_VERIFICATION"
            await emit_workflow_event(
                session,
                event_type="workflow.task.status_changed.v1",
                aggregate_type="task",
                aggregate_id=str(row["id"]),
                request_id=request_id,
                actor_user_id=actor_user_id,
                correlation_id=correlation_id or str(uuid.uuid4()),
                tenant_id=tenant_id,
                aggregate_version=int(row["row_version"]),
                data={
                    "requestId": request_id,
                    "taskId": str(row["id"]),
                    "taskCode": task_code,
                    "newStatus": new_status,
                    "suggestedRequestStatus": suggested,
                },
            )
        await session.commit()


@activity.defn(name="finalize_workflow_activity")
async def finalize_workflow_activity(
    request_id: str, final_status: str, correlation_id: str, actor_user_id: str
) -> None:
    tenant_id = await _lookup_wf_tenant(request_id)
    async with tenant_session(SessionLocal, tenant_id) as session:
        await session.execute(
            text(
                "UPDATE workflow_instances SET status = :st, completed_at = NOW() "
                "WHERE request_id = :rid AND tenant_id = CAST(:ten_id AS UUID)"
            ),
            {"rid": request_id, "ten_id": tenant_id, "st": final_status},
        )
        await emit_workflow_event(
            session,
            event_type="workflow.task.completed.v1",
            aggregate_type="workflow",
            aggregate_id=request_id,
            request_id=request_id,
            actor_user_id=actor_user_id,
            correlation_id=correlation_id or str(uuid.uuid4()),
            tenant_id=tenant_id,
            data={"requestId": request_id, "workflowCompleted": final_status == "COMPLETED"},
        )
        await session.commit()


@activity.defn(name="emit_sla_milestone_activity")
async def emit_sla_milestone_activity(
    request_id: str,
    request_number: str,
    threshold_pct: int,
    sla_due_at: str | None,
    calendar_code: str,
    correlation_id: str,
    actor_user_id: str,
) -> None:
    breached = threshold_pct >= 100
    event_type = "workflow.sla.breached.v1" if breached else "workflow.sla.warning.v1"
    tenant_id = await _lookup_wf_tenant(request_id)
    async with tenant_session(SessionLocal, tenant_id) as session:
        await session.execute(
            text(
                """
                UPDATE workflow_instances
                SET sla_warning_pct = GREATEST(sla_warning_pct, :pct),
                    sla_breached_at = CASE WHEN :breached THEN COALESCE(sla_breached_at, NOW()) ELSE sla_breached_at END
                WHERE request_id = :rid AND tenant_id = CAST(:ten_id AS UUID)
                """
            ),
            {"rid": request_id, "ten_id": tenant_id, "pct": int(threshold_pct), "breached": breached},
        )
        await emit_workflow_event(
            session,
            event_type=event_type,
            aggregate_type="workflow",
            aggregate_id=request_id,
            request_id=request_id,
            actor_user_id=actor_user_id,
            correlation_id=correlation_id or str(uuid.uuid4()),
            tenant_id=tenant_id,
            data={
                "requestId": request_id,
                "requestNumber": request_number,
                "thresholdPct": int(threshold_pct),
                "slaDueAt": sla_due_at,
                "businessCalendarCode": calendar_code,
                "breached": breached,
            },
        )
        await session.commit()


async def run_temporal_worker(stop_event: asyncio.Event) -> None:
    global _temporal_client
    while not stop_event.is_set():
        try:
            _temporal_client = await TemporalClient.connect(TEMPORAL_HOST, namespace=TEMPORAL_NAMESPACE)
            await _ensure_tenant_search_attribute(_temporal_client)
            worker = Worker(
                _temporal_client,
                task_queue=TEMPORAL_TASK_QUEUE,
                workflows=[ServiceRequestWorkflow],
                activities=[
                    evaluate_activation_conditions_activity,
                    materialize_workflow_projection,
                    update_task_status_activity,
                    finalize_workflow_activity,
                    emit_sla_milestone_activity,
                ],
            )
            await worker.run()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Temporal worker reconnecting: %s", exc)
            await asyncio.sleep(3.0)
