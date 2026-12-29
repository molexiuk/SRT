"""RabbitMQ domain event bridge driving Temporal workflow starts and signals (tenant-scoped)."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from temporalio.common import SearchAttributeKey, SearchAttributePair, TypedSearchAttributes

from srt_common.auth import DEFAULT_TENANT_ID
from srt_common.telemetry import get_current_traceparent, new_child_traceparent

from app.config import CATALOG_URL, OIDC_ISSUER, TEMPORAL_TASK_QUEUE
from app.temporal_runtime import get_temporal_client, is_tenant_search_attr_ready
from app.workflows import ServiceRequestWorkflow, StartWorkflowInput

_TENANT_SA_KEY = SearchAttributeKey.for_keyword("TenantId")


async def _fetch_workflow_template(template_version_id: str, tenant_id: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=5.0) as client:
        tok_resp = await client.post(
            f"{OIDC_ISSUER}/oauth/token",
            data={"grant_type": "client_credentials", "client_id": "workflow-task-service"},
            headers={"traceparent": new_child_traceparent(get_current_traceparent())},
        )
        if tok_resp.status_code != 200:
            raise RuntimeError(f"Failed acquiring service JWT: HTTP {tok_resp.status_code}")
        svc_token = tok_resp.json()["access_token"]
        resp = await client.get(
            f"{CATALOG_URL}/v1/workflow-templates/{template_version_id}",
            headers={
                "Authorization": f"Bearer {svc_token}",
                "X-Tenant-Id": tenant_id,
                "traceparent": new_child_traceparent(get_current_traceparent()),
            },
        )
    if resp.status_code != 200:
        raise RuntimeError(f"Failed fetching workflow template {template_version_id}: HTTP {resp.status_code}")
    return resp.json()["templateDocument"]


async def _resolve_temporal_wf_id(session: AsyncSession, request_id: str, tenant_id: str) -> str:
    twid = (
        await session.execute(
            text(
                "SELECT temporal_workflow_id FROM workflow_instances "
                "WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID)"
            ),
            {"rid": request_id, "tid": tenant_id},
        )
    ).scalar()
    return str(twid) if twid else f"sr-{tenant_id}-{request_id}"


async def handle_rmq_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    temporal_client = get_temporal_client()
    etype = envelope.get("type", "")
    data = envelope.get("data", {})
    tenant_id = envelope.get("srttenantid") or DEFAULT_TENANT_ID

    if etype == "request.case.created.v1" and temporal_client is not None:
        req_id = data["requestId"]
        tvid = data["workflowTemplateVersionId"]
        template_doc = await _fetch_workflow_template(tvid, tenant_id)
        wf_inp = StartWorkflowInput(
            workflow_id=str(uuid.uuid4()),
            request_id=req_id,
            request_number=data["requestNumber"],
            template_version_id=tvid,
            template_doc=template_doc,
            owner_org_id=data["ownerOrgId"],
            owner_team_id=data["ownerTeamId"],
            owner_queue_id=data["ownerQueueId"],
            routing_attributes=data.get("routingAttributes") or {},
            correlation_id=envelope.get("srtcorrelationid", ""),
            actor_user_id=envelope.get("srtactorid", ""),
            sla_due_at=data.get("slaDueAt"),
            sla_created_at=data.get("slaCreatedAt") or envelope.get("time"),
            sla_calendar_code=data.get("slaCalendarCode") or "GLOBAL",
            tenant_id=tenant_id,
        )
        start_kwargs: dict[str, Any] = {
            "id": f"sr-{tenant_id}-{req_id}",
            "task_queue": TEMPORAL_TASK_QUEUE,
        }
        if is_tenant_search_attr_ready():
            start_kwargs["search_attributes"] = TypedSearchAttributes(
                [SearchAttributePair(_TENANT_SA_KEY, tenant_id)]
            )
        await temporal_client.start_workflow(ServiceRequestWorkflow.run, wf_inp, **start_kwargs)

    elif etype == "request.case.reassigned.v1":
        if data.get("taskCascadePolicy") == "REASSIGN_OPEN_TASKS":
            await session.execute(
                text(
                    """
                    UPDATE task_instances
                    SET owner_queue_id = :tq, owner_team_id = :tt, owner_org_id = :to,
                        assignee_user_id = NULL, row_version = row_version + 1
                    WHERE request_id = :rid AND tenant_id = CAST(:ten_id AS UUID)
                      AND status NOT IN ('COMPLETED','SKIPPED','CANCELLED')
                    """
                ),
                {
                    "rid": data["requestId"],
                    "ten_id": tenant_id,
                    "tq": data["toQueueId"],
                    "tt": data["toTeamId"],
                    "to": data["toOrgId"],
                },
            )

    elif etype == "document.file.verified.v1":
        await session.execute(
            text(
                "INSERT INTO verified_doc_refs (tenant_id, request_id, document_type, document_id) "
                "VALUES (CAST(:ten_id AS UUID), :rid, :dt, :did) ON CONFLICT (request_id, document_id) DO NOTHING"
            ),
            {"ten_id": tenant_id, "rid": data["requestId"], "dt": data["documentType"], "did": data["documentId"]},
        )
        if temporal_client is not None:
            twid = await _resolve_temporal_wf_id(session, data["requestId"], tenant_id)
            handle = temporal_client.get_workflow_handle(twid)
            await handle.signal(
                ServiceRequestWorkflow.document_verified,
                {"documentType": data["documentType"], "documentId": data["documentId"], "actorUserId": envelope.get("srtactorid")},
            )

    elif etype == "document.file.rejected.v1":
        if temporal_client is not None:
            twid = await _resolve_temporal_wf_id(session, data["requestId"], tenant_id)
            handle = temporal_client.get_workflow_handle(twid)
            await handle.signal(
                ServiceRequestWorkflow.document_rejected,
                {"documentType": data["documentType"], "documentId": data["documentId"], "actorUserId": envelope.get("srtactorid")},
            )
