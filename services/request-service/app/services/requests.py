"""Core service request lifecycle, routing, handoff, comments, and workflow sync (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext, DEFAULT_TENANT_ID
from srt_common.errors import ProblemError

from app.clients import resolve_customer_account, validate_and_route_via_catalog
from app.config import ALLOWED_TRANSITIONS, TRADING_REQUEST_TYPES
from app.db import pdp
from app.events import emit_request_event
from app.schemas import CommentCmd, CreateRequestCmd, LinkCmd, PatchRequestCmd, ReassignCmd, StatusCmd
from app.serializers import resource_descriptor, serialize_request
from app.services.reason_codes import assert_valid_reason_code


async def fetch_request_or_404(session: AsyncSession, request_id: str, tenant_id: str) -> Any:
    row = (
        await session.execute(
            text("SELECT * FROM service_requests WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": request_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_RESOURCE_NOT_FOUND", "Service request not found")
    return row


async def handle_workflow_event(envelope: dict[str, Any], session: AsyncSession) -> None:
    etype = envelope.get("type", "")
    data = envelope.get("data", {})
    req_id = data.get("requestId")
    if not req_id:
        return
    tenant_id = envelope.get("srttenantid") or DEFAULT_TENANT_ID
    if etype == "workflow.task.completed.v1" and data.get("workflowCompleted"):
        await session.execute(
            text(
                "UPDATE service_requests SET status = 'RESOLVED', updated_at = NOW(), row_version = row_version + 1 "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND status NOT IN ('CLOSED','CANCELLED')"
            ),
            {"id": req_id, "tid": tenant_id},
        )
    elif etype == "workflow.task.status_changed.v1":
        suggested = data.get("suggestedRequestStatus")
        if suggested in ("AWAITING_CLIENT", "AWAITING_VERIFICATION", "IN_PROGRESS"):
            await session.execute(
                text(
                    "UPDATE service_requests SET status = :st, updated_at = NOW() "
                    "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND status NOT IN ('RESOLVED','CLOSED','CANCELLED')"
                ),
                {"id": req_id, "tid": tenant_id, "st": suggested},
            )
    elif etype in ("workflow.sla.warning.v1", "workflow.sla.breached.v1"):
        pct = int(data.get("thresholdPct") or (100 if etype.endswith("breached.v1") else 0))
        breached = etype == "workflow.sla.breached.v1" or bool(data.get("breached"))
        await session.execute(
            text(
                """
                UPDATE service_requests
                SET sla_warning_pct = GREATEST(sla_warning_pct, :pct),
                    sla_breached_at = CASE WHEN :breached THEN COALESCE(sla_breached_at, NOW()) ELSE sla_breached_at END,
                    escalated = CASE WHEN :breached THEN TRUE ELSE escalated END,
                    updated_at = NOW()
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND status NOT IN ('RESOLVED','CLOSED','CANCELLED')
                """
            ),
            {"id": req_id, "tid": tenant_id, "pct": pct, "breached": breached},
        )


async def list_requests(
    session: AsyncSession,
    ctx: AuthContext,
    *,
    view: str = "my_queues",
    owner_queue_id: str | None = None,
    request_type_code: str | None = None,
    account_code: str | None = None,
    trade_id: str | None = None,
    q: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    scope = await pdp.query_scope(ctx, "request:case:read", "REQUEST")
    where_clauses = [
        "tenant_id = CAST(:ten_id AS UUID)",
        """(
            requester_user_id = :uid
            OR assignee_user_id = :uid
            OR owner_queue_id = ANY(CAST(:aq AS UUID[]))
            OR owner_team_id = ANY(CAST(:at AS UUID[]))
            OR owner_org_id = ANY(CAST(:ao AS UUID[]))
            OR previous_owner_team_ids && CAST(:at AS UUID[])
        )""",
    ]
    params: dict[str, Any] = {
        "ten_id": ctx.tenant_id,
        "uid": ctx.user_id,
        "aq": scope["allowedQueueIds"],
        "at": scope["allowedTeamIds"],
        "ao": scope["allowedOrgIds"],
        "limit": limit,
    }
    if view == "my_assigned":
        where_clauses.append("assignee_user_id = :uid")
    elif view == "team_unassigned":
        where_clauses.append("assignee_user_id IS NULL AND owner_queue_id = ANY(CAST(:aq AS UUID[]))")
    elif view == "awaiting_client":
        where_clauses.append("status = 'AWAITING_CLIENT'")
    elif view == "awaiting_verification":
        where_clauses.append("status = 'AWAITING_VERIFICATION'")
    elif view == "pending_acceptance":
        where_clauses.append("acceptance_status = 'PENDING_ACCEPTANCE'")
    elif view == "submitted_by_me":
        where_clauses.append("requester_user_id = :uid")
    elif view == "sla_at_risk":
        where_clauses.append(
            "sla_due_at IS NOT NULL AND sla_due_at <= NOW() + INTERVAL '2 hours' "
            "AND status NOT IN ('RESOLVED','CLOSED','CANCELLED')"
        )

    if owner_queue_id:
        where_clauses.append("owner_queue_id = :oqi")
        params["oqi"] = owner_queue_id
    if request_type_code:
        where_clauses.append("request_type_code = :rtc")
        params["rtc"] = request_type_code
    if account_code:
        where_clauses.append("account_code = :acct")
        params["acct"] = account_code
    if trade_id:
        where_clauses.append("trade_id ILIKE '%' || :tid || '%'")
        params["tid"] = trade_id
    if q:
        where_clauses.append(
            "(title ILIKE '%' || :q || '%' OR request_number ILIKE '%' || :q || '%' "
            "OR COALESCE(trade_id,'') ILIKE '%' || :q || '%' OR COALESCE(account_code,'') ILIKE '%' || :q || '%')"
        )
        params["q"] = q

    sql = (
        f"SELECT * FROM service_requests WHERE {' AND '.join(where_clauses)} "
        "ORDER BY sla_due_at ASC NULLS LAST, created_at DESC LIMIT :limit"
    )
    rows = (await session.execute(text(sql), params)).mappings().all()
    return {"items": [serialize_request(r) for r in rows], "nextCursor": None}


async def create_request(
    session: AsyncSession, body: CreateRequestCmd, idempotency_key: str | None, ctx: AuthContext
) -> dict[str, Any]:
    decision = await pdp.check(ctx, "request:case:create", {"type": "REQUEST", "legalEntityId": body.legalEntityId})
    requester_org_id = decision.get("actorOrgUnitId")
    if not requester_org_id:
        raise ProblemError(502, "ERR_PDP_ERROR", "PDP decision missing actorOrgUnitId")

    if idempotency_key:
        prev = (
            await session.execute(
                text(
                    "SELECT response_json FROM idempotency_keys "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND idempotency_key = :k "
                    "AND actor_user_id = :u AND endpoint_key = 'POST /v1/requests'"
                ),
                {"tid": ctx.tenant_id, "k": idempotency_key, "u": ctx.user_id},
            )
        ).scalar()
        if prev:
            return prev

    rtype, validation, route = await validate_and_route_via_catalog(
        ctx,
        request_type_code=body.requestTypeCode,
        form_schema_version_id=body.formSchemaVersionId,
        legal_entity_id=body.legalEntityId,
        priority=body.priority,
        payload=body.payload,
        submit=body.submit,
    )

    promoted = validation["promotedColumns"]
    payload_to_store = dict(body.payload)
    account_code = promoted.get("account_code")
    counterparty_id = promoted.get("counterparty_id")
    if body.submit and body.requestTypeCode in TRADING_REQUEST_TYPES and not account_code:
        raise ProblemError(
            400, "ERR_ACCOUNT_REQUIRED", "Trading-related service requests must specify a valid customer accountCode."
        )
    if account_code:
        owner_code = await resolve_customer_account(ctx, account_code=account_code, counterparty_id=counterparty_id)
        if owner_code and not counterparty_id:
            counterparty_id = owner_code
            payload_to_store["counterparty_id"] = owner_code

    req_id = str(uuid.uuid4())
    status = "SUBMITTED" if body.submit else "DRAFT"
    notional_dec = Decimal(str(promoted["notional_amount"])) if promoted.get("notional_amount") else None
    sdate = datetime.fromisoformat(promoted["settlement_date"]).date() if promoted.get("settlement_date") else None
    sla_due = datetime.fromisoformat(route["slaDueAt"]) if route.get("slaDueAt") else None
    ola_due = datetime.fromisoformat(route["olaDueAt"]) if route.get("olaDueAt") else None
    acc_status = "PENDING_ACCEPTANCE" if route.get("acceptanceMode") == "ACCEPT_REQUIRED" else "NONE"
    barriers = sorted(set((route.get("autoBarrierTags") or []) + (validation.get("computedBarrierTags") or [])))
    sensitivity = rtype.get("defaultSensitivityTier", "PUBLIC_INTERNAL")

    seq = (await session.execute(text("SELECT nextval('sr_number_seq')"))).scalar()
    req_num = f"SR-2026-{int(seq):06d}"
    await session.execute(
        text(
            """
            INSERT INTO service_requests (
                tenant_id, id, request_number, request_type_code, asset_class_code,
                form_schema_version_id, workflow_template_ver_id, title, status,
                acceptance_status, priority, requester_user_id, requester_org_id,
                owner_org_id, owner_team_id, owner_queue_id, visited_queue_ids,
                matched_routing_rule_id, matched_rule_explanation,
                legal_entity_id, counterparty_id, account_code, trade_id, isin, settlement_date,
                currency, notional_amount, settlement_venue, ccp_venue,
                payload_jsonb, sensitivity_tier, barrier_tags, sla_due_at, ola_due_at
            ) VALUES (
                CAST(:ten_id AS UUID), :id, :rnum, :rcode, :aclass, :fver, :wver, :title, :status,
                :acc, :prio, :ruid, :rorg, :oorg, :oteam, :oq, ARRAY[CAST(:oq AS UUID)],
                :mrule, :mexpl, :leid, :cpty, :acct, :tid, :isin, :sdate,
                :ccy, :notional, :svenue, :ccp,
                CAST(:payload AS JSONB), :sens, :barriers, :sla, :ola
            )
            """
        ),
        {
            "ten_id": ctx.tenant_id, "id": req_id, "rnum": req_num, "rcode": body.requestTypeCode, "aclass": rtype["assetClass"],
            "fver": body.formSchemaVersionId, "wver": route["workflowTemplateVersionId"],
            "title": body.title, "status": status, "acc": acc_status, "prio": body.priority,
            "ruid": ctx.user_id, "rorg": requester_org_id,
            "oorg": route["targetOrgId"], "oteam": route["targetTeamId"], "oq": route["targetQueueId"],
            "mrule": route.get("matchedRuleId"), "mexpl": route.get("matchedRuleExplanation"),
            "leid": body.legalEntityId, "cpty": counterparty_id, "acct": account_code,
            "tid": promoted.get("trade_id"), "isin": promoted.get("isin"),
            "sdate": sdate, "ccy": promoted.get("currency"), "notional": notional_dec,
            "svenue": promoted.get("settlement_venue"), "ccp": promoted.get("ccp_venue"),
            "payload": json.dumps(payload_to_store), "sens": sensitivity,
            "barriers": barriers, "sla": sla_due, "ola": ola_due,
        },
    )
    await session.execute(
        text(
            """
            INSERT INTO request_assignment_history (
                tenant_id, id, request_id, event_kind, to_queue_id, to_team_id, reason_code, handoff_note, actor_user_id
            ) VALUES (CAST(:tid AS UUID), :id, :rid, 'INITIAL_ROUTE', :q, :t, 'AUTO_ROUTED', :note, :actor)
            """
        ),
        {
            "tid": ctx.tenant_id, "id": str(uuid.uuid4()), "rid": req_id, "q": route["targetQueueId"],
            "t": route["targetTeamId"], "note": route.get("matchedRuleExplanation"), "actor": ctx.user_id,
        },
    )
    if body.submit:
        await emit_request_event(
            session,
            event_type="request.case.created.v1",
            request_id=req_id,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=1,
            barrier_tags=barriers,
            sensitivity=sensitivity,
            data={
                "requestId": req_id,
                "requestNumber": req_num,
                "requestTypeCode": body.requestTypeCode,
                "formSchemaVersionId": body.formSchemaVersionId,
                "workflowTemplateVersionId": route["workflowTemplateVersionId"],
                "ownerOrgId": route["targetOrgId"],
                "ownerTeamId": route["targetTeamId"],
                "ownerQueueId": route["targetQueueId"],
                "counterpartyId": counterparty_id,
                "accountCode": account_code,
                "priority": body.priority,
                "slaDueAt": route["slaDueAt"],
                "olaDueAt": route["olaDueAt"],
                "slaCalendarCode": route.get("businessCalendarCode", "GLOBAL"),
                "routingAttributes": {
                    "legal_entity_id": body.legalEntityId,
                    "case_priority": body.priority,
                    "priority": body.priority,
                    **{k: v for k, v in payload_to_store.items() if k != "agent_account_number"},
                },
            },
        )
    row = (
        await session.execute(
            text("SELECT * FROM service_requests WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": req_id, "tid": ctx.tenant_id},
        )
    ).mappings().one()
    result = serialize_request(row)
    if idempotency_key:
        await session.execute(
            text(
                """
                INSERT INTO idempotency_keys (tenant_id, idempotency_key, actor_user_id, endpoint_key, response_json)
                VALUES (CAST(:tid AS UUID), :k, :u, 'POST /v1/requests', CAST(:r AS JSONB)) ON CONFLICT DO NOTHING
                """
            ),
            {"tid": ctx.tenant_id, "k": idempotency_key, "u": ctx.user_id, "r": json.dumps(result)},
        )
    await session.commit()
    return result


async def get_request(session: AsyncSession, request_id: str, ctx: AuthContext) -> tuple[dict[str, Any], int]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    dec = await pdp.check(ctx, "request:case:read", resource_descriptor(row), anti_enumeration_404=True)
    return serialize_request(row, masked_fields=dec.get("maskedFields", [])), int(row["row_version"])


async def patch_request(
    session: AsyncSession, request_id: str, body: PatchRequestCmd, expected_ver: int, ctx: AuthContext
) -> tuple[dict[str, Any], int]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:update", resource_descriptor(row), anti_enumeration_404=True)
    new_payload = {**(row["payload_jsonb"] or {}), **(body.payload or {})} if body.payload is not None else row["payload_jsonb"]
    upd = await session.execute(
        text(
            """
            UPDATE service_requests
            SET title = COALESCE(CAST(:title AS VARCHAR), title),
                priority = COALESCE(CAST(:prio AS VARCHAR), priority),
                payload_jsonb = CAST(:payload AS JSONB),
                row_version = row_version + 1,
                updated_at = NOW()
            WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND row_version = :ver
            RETURNING *
            """
        ),
        {"id": request_id, "tid": ctx.tenant_id, "ver": expected_ver, "title": body.title, "prio": body.priority, "payload": json.dumps(new_payload)},
    )
    updated = upd.mappings().first()
    if not updated:
        raise ProblemError(412, "ERR_PRECONDITION_FAILED", "Request was modified by another user; please reload.")
    await emit_request_event(
        session,
        event_type="request.case.updated.v1",
        request_id=request_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(updated["row_version"]),
        data={"requestId": request_id, "requestNumber": updated["request_number"], "rowVersion": int(updated["row_version"])},
    )
    await session.commit()
    return serialize_request(updated), int(updated["row_version"])


async def claim_request(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:reassign_internal", resource_descriptor(row))
    upd = (
        await session.execute(
            text(
                """
                UPDATE service_requests
                SET assignee_user_id = :uid,
                    status = CASE WHEN status IN ('SUBMITTED','TRIAGED') THEN 'IN_PROGRESS' ELSE status END,
                    acceptance_status = CASE WHEN acceptance_status = 'PENDING_ACCEPTANCE' THEN 'ACCEPTED' ELSE acceptance_status END,
                    row_version = row_version + 1, updated_at = NOW()
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND (assignee_user_id IS NULL OR assignee_user_id = :uid)
                RETURNING *
                """
            ),
            {"id": request_id, "tid": ctx.tenant_id, "uid": ctx.user_id},
        )
    ).mappings().first()
    if not upd:
        raise ProblemError(409, "ERR_ALREADY_CLAIMED", "Request is already assigned to another specialist")
    await session.execute(
        text(
            """
            INSERT INTO request_assignment_history (
                tenant_id, id, request_id, event_kind, from_queue_id, from_team_id, to_queue_id, to_team_id, to_assignee_id, actor_user_id
            ) VALUES (CAST(:tid AS UUID), :id, :rid, 'CLAIM', :q, :t, :q, :t, :uid, :uid)
            """
        ),
        {"tid": ctx.tenant_id, "id": str(uuid.uuid4()), "rid": request_id, "q": str(row["owner_queue_id"]), "t": str(row["owner_team_id"]), "uid": ctx.user_id},
    )
    await session.commit()
    return serialize_request(upd)


async def reassign_request(session: AsyncSession, request_id: str, body: ReassignCmd, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:reassign_cross_team", resource_descriptor(row))
    reason_code = await assert_valid_reason_code(session, body.reasonCode, tenant_id=ctx.tenant_id)
    compat = await pdp.check_target_queue(ctx, body.targetQueueId, list(row["barrier_tags"] or []), row["sensitivity_tier"])
    if not compat.get("compatible"):
        raise ProblemError(403, compat.get("reasonCode") or "ERR_TARGET_INCOMPATIBLE", "Target queue cannot accept this request")

    visited = [str(x) for x in (row["visited_queue_ids"] or [])]
    new_count = int(row["reassignment_count"]) + 1
    ping_pong = new_count >= 3 or (body.targetQueueId in visited and body.targetQueueId != str(row["owner_queue_id"]))
    new_visited = visited + ([body.targetQueueId] if body.targetQueueId not in visited else [])
    prev_teams = list({str(x) for x in (row["previous_owner_team_ids"] or [])} | {str(row["owner_team_id"])})
    acc_status = "PENDING_ACCEPTANCE" if compat["acceptanceMode"] == "ACCEPT_REQUIRED" else "NONE"

    upd = (
        await session.execute(
            text(
                """
                UPDATE service_requests
                SET owner_queue_id = :tq, owner_team_id = :tt, owner_org_id = :to,
                    assignee_user_id = :tuser, acceptance_status = :acc,
                    previous_owner_team_ids = CAST(:pteams AS UUID[]),
                    visited_queue_ids = CAST(:vq AS UUID[]),
                    reassignment_count = :rc, ping_pong_alert = :pp,
                    escalated = CASE WHEN :pp THEN TRUE ELSE escalated END,
                    ola_due_at = NOW() + INTERVAL '4 hours',
                    row_version = row_version + 1, updated_at = NOW()
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID)
                RETURNING *
                """
            ),
            {
                "id": request_id, "tid": ctx.tenant_id, "tq": body.targetQueueId, "tt": compat["targetTeamId"],
                "to": compat["targetOrgId"], "tuser": body.targetAssigneeUserId,
                "acc": acc_status, "pteams": prev_teams, "vq": new_visited,
                "rc": new_count, "pp": ping_pong,
            },
        )
    ).mappings().one()
    await session.execute(
        text(
            """
            INSERT INTO request_assignment_history (
                tenant_id, id, request_id, event_kind, from_queue_id, from_team_id, from_assignee_id,
                to_queue_id, to_team_id, to_assignee_id, reason_code, handoff_note, task_cascade_policy, actor_user_id
            ) VALUES (
                CAST(:tid AS UUID), :id, :rid, 'REASSIGN', :fq, :ft, :fa, :tq, :tt, :ta, :rc, :note, :tcp, :actor
            )
            """
        ),
        {
            "tid": ctx.tenant_id, "id": str(uuid.uuid4()), "rid": request_id,
            "fq": str(row["owner_queue_id"]), "ft": str(row["owner_team_id"]),
            "fa": str(row["assignee_user_id"]) if row["assignee_user_id"] else None,
            "tq": body.targetQueueId, "tt": compat["targetTeamId"], "ta": body.targetAssigneeUserId,
            "rc": reason_code, "note": body.handoffNote, "tcp": body.taskCascadePolicy, "actor": ctx.user_id,
        },
    )
    ver = int(upd["row_version"])
    await emit_request_event(
        session,
        event_type="request.case.reassigned.v1",
        request_id=request_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=ver,
        data={
            "requestId": request_id,
            "fromQueueId": str(row["owner_queue_id"]),
            "fromTeamId": str(row["owner_team_id"]),
            "toQueueId": body.targetQueueId,
            "toTeamId": compat["targetTeamId"],
            "toOrgId": compat["targetOrgId"],
            "toAssigneeUserId": body.targetAssigneeUserId,
            "acceptanceMode": compat["acceptanceMode"],
            "reasonCode": reason_code,
            "taskCascadePolicy": body.taskCascadePolicy,
            "reassignmentCount": new_count,
        },
    )
    if ping_pong:
        await emit_request_event(
            session,
            event_type="request.case.ping_pong_alert.v1",
            request_id=request_id,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=ver,
            data={
                "requestId": request_id,
                "requestNumber": row["request_number"],
                "reassignmentCount": new_count,
                "visitedQueueIds": new_visited,
            },
        )
    await session.commit()
    return serialize_request(upd)


async def accept_handoff(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:reassign_internal", resource_descriptor(row))
    upd = (
        await session.execute(
            text(
                "UPDATE service_requests SET acceptance_status = 'ACCEPTED', row_version = row_version + 1, updated_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": request_id, "tid": ctx.tenant_id},
        )
    ).mappings().one()
    await session.execute(
        text(
            "INSERT INTO request_assignment_history (tenant_id, id, request_id, event_kind, to_queue_id, to_team_id, reason_code, actor_user_id) "
            "VALUES (CAST(:tid AS UUID), :id, :rid, 'ACCEPT_HANDOFF', :q, :t, 'HANDOFF_ACCEPTED', :u)"
        ),
        {"tid": ctx.tenant_id, "id": str(uuid.uuid4()), "rid": request_id, "q": str(row["owner_queue_id"]), "t": str(row["owner_team_id"]), "u": ctx.user_id},
    )
    await session.commit()
    return serialize_request(upd)


async def transition_status(session: AsyncSession, request_id: str, body: StatusCmd, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:update", resource_descriptor(row))
    if body.targetStatus not in ALLOWED_TRANSITIONS.get(row["status"], set()):
        raise ProblemError(409, "ERR_INVALID_TRANSITION", f"Cannot move from {row['status']} to {body.targetStatus}")
    upd = (
        await session.execute(
            text(
                "UPDATE service_requests SET status = :st, row_version = row_version + 1, updated_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": request_id, "tid": ctx.tenant_id, "st": body.targetStatus},
        )
    ).mappings().one()
    await emit_request_event(
        session,
        event_type="request.case.status_changed.v1",
        request_id=request_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(upd["row_version"]),
        data={"requestId": request_id, "previousStatus": row["status"], "newStatus": body.targetStatus, "reasonCode": body.reasonCode},
    )
    await session.commit()
    return serialize_request(upd)


async def get_assignment_history(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:read", resource_descriptor(row), anti_enumeration_404=True)
    hist = (
        await session.execute(
            text(
                "SELECT * FROM request_assignment_history "
                "WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID) ORDER BY created_at DESC"
            ),
            {"rid": request_id, "tid": ctx.tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(h["id"]),
                "eventKind": h["event_kind"],
                "fromQueueId": str(h["from_queue_id"]) if h["from_queue_id"] else None,
                "toQueueId": str(h["to_queue_id"]),
                "reasonCode": h["reason_code"],
                "handoffNote": h["handoff_note"],
                "taskCascadePolicy": h["task_cascade_policy"],
                "actorUserId": str(h["actor_user_id"]),
                "createdAt": h["created_at"].isoformat(),
            }
            for h in hist
        ]
    }


async def list_comments(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    desc = resource_descriptor(row)
    await pdp.check(ctx, "request:case:read", desc, anti_enumeration_404=True)
    can_internal = True
    try:
        await pdp.check(ctx, "request:case:read_internal", desc)
    except ProblemError:
        can_internal = False
    vis_filter = "" if can_internal else " AND visibility = 'PUBLIC'"
    rows = (
        await session.execute(
            text(
                f"SELECT * FROM request_comments "
                f"WHERE request_id = :rid AND tenant_id = CAST(:tid AS UUID){vis_filter} ORDER BY created_at ASC"
            ),
            {"rid": request_id, "tid": ctx.tenant_id},
        )
    ).mappings().all()
    return {
        "items": [
            {
                "id": str(c["id"]),
                "authorUserId": str(c["author_user_id"]),
                "authorName": c["author_name"],
                "visibility": c["visibility"],
                "body": c["body"],
                "createdAt": c["created_at"].isoformat(),
            }
            for c in rows
        ]
    }


async def add_comment(session: AsyncSession, request_id: str, body: CommentCmd, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    perm = "request:case:comment_internal" if body.visibility == "INTERNAL_OPS" else "request:case:comment_public"
    await pdp.check(ctx, perm, resource_descriptor(row))
    cid = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO request_comments (tenant_id, id, request_id, author_user_id, author_name, visibility, body) "
            "VALUES (CAST(:tid AS UUID), :id, :rid, :u, :un, :v, :b)"
        ),
        {"tid": ctx.tenant_id, "id": cid, "rid": request_id, "u": ctx.user_id, "un": ctx.name, "v": body.visibility, "b": body.body},
    )
    await session.commit()
    return {"id": cid, "visibility": body.visibility, "body": body.body, "authorName": ctx.name}


async def add_link(session: AsyncSession, request_id: str, body: LinkCmd, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_request_or_404(session, request_id, ctx.tenant_id)
    await pdp.check(ctx, "request:case:update", resource_descriptor(row))
    lid = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO request_links (tenant_id, id, request_id, link_type, target_request_id, external_system, external_ref_id, created_by_user_id) "
            "VALUES (CAST(:tid AS UUID), :id, :rid, :lt, :tid_ref, :esys, :eref, :u)"
        ),
        {"tid": ctx.tenant_id, "id": lid, "rid": request_id, "lt": body.linkType, "tid_ref": body.targetRequestId, "esys": body.externalSystem, "eref": body.externalRefId, "u": ctx.user_id},
    )
    await session.commit()
    return {"id": lid, "linkType": body.linkType}
