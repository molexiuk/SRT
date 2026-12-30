"""Routing rules CRUD and AST-based evaluation service (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.clients import evaluate_predicates_batch_via_engine, fetch_queues_map, validate_rules_via_engine
from app.config import VALID_ACCEPTANCE_MODES
from app.events import emit_catalog_event
from app.schemas import ReplaceRoutingRulesReq, RoutingEvalReq
from app.seed import ORG_MO_TS, Q_MO_TRIAGE, SLA_SSI, TEAM_MO_TS
from app.serializers import serialize_routing_rule
from app.services.calendars import compute_due_at
from app.validators import catalog_agg_id


async def list_routing_rules(
    session: AsyncSession, *, tenant_id: str, request_type_code: str | None = None
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT rr.*, sp.code AS sla_policy_code, sp.business_calendar_code
                FROM routing_rules rr
                JOIN sla_policies sp ON sp.id = rr.sla_policy_id AND sp.tenant_id = CAST(:tid AS UUID)
                WHERE rr.tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:c AS TEXT) IS NULL OR rr.request_type_code = CAST(:c AS TEXT))
                ORDER BY rr.request_type_code ASC, rr.priority_order ASC
                """
            ),
            {"tid": tenant_id, "c": request_type_code},
        )
    ).mappings().all()
    return {"items": [serialize_routing_rule(r) for r in rows]}


async def replace_routing_rules(
    session: AsyncSession, body: ReplaceRoutingRulesReq, ctx: AuthContext
) -> dict[str, Any]:
    errs: list[dict[str, str]] = []
    seen_prio: set[int] = set()
    rule_preds: list[dict[str, Any]] = []
    for idx, rule in enumerate(body.rules):
        if rule.priorityOrder in seen_prio:
            errs.append({"field": f"rules[{idx}].priorityOrder", "message": f"Duplicate priorityOrder {rule.priorityOrder}"})
        seen_prio.add(rule.priorityOrder)
        if rule.acceptanceMode not in VALID_ACCEPTANCE_MODES:
            errs.append({"field": f"rules[{idx}].acceptanceMode", "message": f"Invalid acceptanceMode {rule.acceptanceMode}"})
        if not rule.isCatchAll and rule.conditionAst:
            rule_preds.append({"path": f"rules[{idx}].conditionAst", "predicate": rule.conditionAst})
    if body.rules and not any(r.isCatchAll for r in body.rules):
        errs.append({"field": "rules", "message": "At least one catch-all routing rule (isCatchAll=true) is required"})
    errs.extend(await validate_rules_via_engine(ctx, predicates=rule_preds))
    if errs:
        raise ProblemError(400, "ERR_ROUTING_RULES_INVALID", "Routing rules validation failed", errors=errs)

    qmap = await fetch_queues_map(ctx)
    if not (
        await session.execute(
            text("SELECT code FROM request_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": body.requestTypeCode},
        )
    ).scalar():
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {body.requestTypeCode}")
    sla_ids = {
        str(x)
        for x in (
            await session.execute(
                text("SELECT id FROM sla_policies WHERE tenant_id = CAST(:tid AS UUID)"),
                {"tid": ctx.tenant_id},
            )
        ).scalars().all()
    }
    resolved: list[dict[str, Any]] = []
    for idx, rule in enumerate(body.rules):
        qrow = qmap.get(rule.targetQueueId)
        if not qrow:
            raise ProblemError(400, "ERR_QUEUE_NOT_FOUND", f"rules[{idx}]: unknown queue {rule.targetQueueId}")
        if rule.slaPolicyId not in sla_ids:
            raise ProblemError(400, "ERR_SLA_POLICY_NOT_FOUND", f"rules[{idx}]: unknown SLA policy {rule.slaPolicyId}")
        resolved.append({
            "ten_id": ctx.tenant_id,
            "id": rule.id or str(uuid.uuid4()),
            "rcode": body.requestTypeCode,
            "prio": rule.priorityOrder,
            "catchall": rule.isCatchAll,
            "cond": json.dumps({} if rule.isCatchAll else rule.conditionAst),
            "qid": qrow["id"],
            "tid": qrow["teamId"],
            "oid": qrow["orgUnitId"],
            "amode": rule.acceptanceMode,
            "sid": rule.slaPolicyId,
            "expl": rule.explanation.strip(),
        })
    await session.execute(
        text("DELETE FROM routing_rules WHERE tenant_id = CAST(:tid AS UUID) AND request_type_code = :c"),
        {"tid": ctx.tenant_id, "c": body.requestTypeCode},
    )
    for r in resolved:
        await session.execute(
            text(
                "INSERT INTO routing_rules (tenant_id, id, request_type_code, priority_order, is_catch_all, condition_ast, target_queue_id, target_team_id, target_org_id, acceptance_mode, sla_policy_id, explanation) "
                "VALUES (CAST(:ten_id AS UUID), :id, :rcode, :prio, :catchall, CAST(:cond AS JSONB), :qid, :tid, :oid, :amode, :sid, :expl)"
            ),
            r,
        )
    await emit_catalog_event(
        session,
        event_type="catalog.routing_rules.updated.v1",
        aggregate_type="routing_rules",
        aggregate_id=catalog_agg_id(body.requestTypeCode),
        subject_code=body.requestTypeCode,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"requestTypeCode": body.requestTypeCode, "ruleCount": len(resolved)},
    )
    await session.commit()
    return await list_routing_rules(session, tenant_id=ctx.tenant_id, request_type_code=body.requestTypeCode)


async def evaluate_routing(session: AsyncSession, body: RoutingEvalReq, *, ctx: AuthContext) -> dict[str, Any]:
    tenant_id = ctx.tenant_id
    rtype = (
        await session.execute(
            text(
                "SELECT active_workflow_template_ver_id, default_barrier_tags FROM request_types "
                "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
            ),
            {"tid": tenant_id, "c": body.requestTypeCode},
        )
    ).mappings().first()
    if not rtype:
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {body.requestTypeCode}")
    rules = (
        await session.execute(
            text(
                """
                SELECT rr.*, sp.business_calendar_code, sp.priority_targets_json
                FROM routing_rules rr
                JOIN sla_policies sp ON sp.id = rr.sla_policy_id AND sp.tenant_id = CAST(:tid AS UUID)
                WHERE rr.tenant_id = CAST(:tid AS UUID) AND rr.request_type_code = :c
                ORDER BY rr.priority_order ASC
                """
            ),
            {"tid": tenant_id, "c": body.requestTypeCode},
        )
    ).mappings().all()

    merged_ctx = {**body.payload, **body.promotedColumns, "legal_entity_id": body.legalEntityId, "priority": body.priority}
    non_catch = [r for r in rules if not r["is_catch_all"]]
    batch_results = await evaluate_predicates_batch_via_engine(
        ctx, [{"predicate": r["condition_ast"], "data": merged_ctx} for r in non_catch]
    )
    eval_map = {str(r["id"]): matched for r, matched in zip(non_catch, batch_results)}
    matched = next((rule for rule in rules if rule["is_catch_all"] or eval_map.get(str(rule["id"]), False)), None)
    if body.submittedAt:
        try:
            now = datetime.fromisoformat(body.submittedAt.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
        except ValueError as exc:
            raise ProblemError(400, "ERR_INVALID_TIMESTAMP", "submittedAt must be a valid ISO-8601 timestamp.") from exc
    else:
        now = datetime.now(timezone.utc)
    if not matched:
        raise ProblemError(
            422,
            "ERR_NO_MATCHING_ROUTING_RULE",
            f"No routing rule or catch-all matched request type {body.requestTypeCode}",
        )
    if not rtype["active_workflow_template_ver_id"]:
        raise ProblemError(
            422,
            "ERR_NO_ACTIVE_WORKFLOW",
            f"Request type {body.requestTypeCode} has no active published workflow template",
        )
    targets = (matched["priority_targets_json"] or {}).get(body.priority, {"slaHours": 8, "olaHours": 4})
    cal_code = matched["business_calendar_code"]
    sla_due, _ = await compute_due_at(session, cal_code, now, float(targets.get("slaHours", 8)), tenant_id=tenant_id)
    ola_due, _ = await compute_due_at(session, cal_code, now, float(targets.get("olaHours", 4)), tenant_id=tenant_id)
    return {
        "targetQueueId": str(matched["target_queue_id"]),
        "targetTeamId": str(matched["target_team_id"]),
        "targetOrgId": str(matched["target_org_id"]),
        "acceptanceMode": matched["acceptance_mode"],
        "slaPolicyId": str(matched["sla_policy_id"]),
        "slaDueAt": sla_due.isoformat(),
        "olaDueAt": ola_due.isoformat(),
        "businessCalendarCode": cal_code,
        "workflowTemplateVersionId": str(rtype["active_workflow_template_ver_id"]),
        "autoBarrierTags": list(rtype["default_barrier_tags"] or []),
        "matchedRuleId": str(matched["id"]),
        "matchedRuleExplanation": matched["explanation"],
    }
