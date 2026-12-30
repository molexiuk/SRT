"""Request types catalog CRUD and active version activation service (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.clients import fetch_queues_map
from app.config import REQUEST_TYPE_RE, VALID_SENSITIVITIES, allow_single_user_catalog_publish
from app.events import emit_catalog_event
from app.schemas import ActivateVersionReq, CreateRequestTypeReq, UpdateRequestTypeReq
from app.seed import ORG_MO_TS, Q_MO_TRIAGE, SLA_SSI, TEAM_MO_TS, build_starter_form, build_starter_workflow
from app.serializers import serialize_request_type
from app.validators import catalog_agg_id, sha256_json


async def list_request_types(
    session: AsyncSession,
    *,
    tenant_id: str,
    asset_class: str | None = None,
    active_only: bool = True,
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT rt.code, rt.title, rt.description, rt.asset_class_code, rt.default_sensitivity_tier,
                       rt.default_barrier_tags, rt.active_form_schema_version_id, rt.active_workflow_template_ver_id,
                       rt.default_sla_label, rt.active,
                       fv.version_number AS active_form_version_number,
                       wv.version_number AS active_workflow_version_number
                FROM request_types rt
                LEFT JOIN form_schema_versions fv ON fv.id = rt.active_form_schema_version_id AND fv.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN workflow_template_versions wv ON wv.id = rt.active_workflow_template_ver_id AND wv.tenant_id = CAST(:tid AS UUID)
                WHERE rt.tenant_id = CAST(:tid AS UUID)
                  AND (:ao = FALSE OR rt.active = TRUE)
                  AND (CAST(:ac AS TEXT) IS NULL OR rt.asset_class_code = CAST(:ac AS TEXT))
                ORDER BY rt.code
                """
            ),
            {"tid": tenant_id, "ac": asset_class, "ao": active_only},
        )
    ).mappings().all()
    return {"items": [serialize_request_type(r) for r in rows]}


async def get_request_type(session: AsyncSession, code: str, *, tenant_id: str) -> dict[str, Any]:
    r = (
        await session.execute(
            text(
                """
                SELECT rt.*,
                       fv.version_number AS active_form_version_number,
                       wv.version_number AS active_workflow_version_number
                FROM request_types rt
                LEFT JOIN form_schema_versions fv ON fv.id = rt.active_form_schema_version_id AND fv.tenant_id = CAST(:tid AS UUID)
                LEFT JOIN workflow_template_versions wv ON wv.id = rt.active_workflow_template_ver_id AND wv.tenant_id = CAST(:tid AS UUID)
                WHERE rt.tenant_id = CAST(:tid AS UUID) AND rt.code = :code
                """
            ),
            {"tid": tenant_id, "code": code},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {code}")
    return serialize_request_type(r)


async def create_request_type(session: AsyncSession, body: CreateRequestTypeReq, ctx: AuthContext) -> dict[str, Any]:
    code = body.code.strip().upper()
    if not REQUEST_TYPE_RE.match(code):
        raise ProblemError(
            400, "ERR_INVALID_REQUEST_TYPE_CODE", "Code must match DOMAIN.TYPE in uppercase (e.g. CM.CORP_ACTION)"
        )
    if body.defaultSensitivityTier not in VALID_SENSITIVITIES:
        raise ProblemError(400, "ERR_INVALID_SENSITIVITY", f"Unsupported sensitivity tier {body.defaultSensitivityTier}")

    target_queue_id, target_team_id, target_org_id, acceptance_mode = Q_MO_TRIAGE, TEAM_MO_TS, ORG_MO_TS, "DIRECT"
    if body.initialQueueId:
        qmap = await fetch_queues_map(ctx)
        qrow = qmap.get(body.initialQueueId)
        if not qrow:
            raise ProblemError(400, "ERR_QUEUE_NOT_FOUND", f"Unknown queue {body.initialQueueId}")
        target_queue_id = qrow["id"]
        target_team_id = qrow["teamId"]
        target_org_id = qrow["orgUnitId"]
        acceptance_mode = qrow["acceptanceMode"]

    if body.bootstrapStarter and not allow_single_user_catalog_publish():
        raise ProblemError(
            403,
            "ERR_MAKER_CHECKER_REQUIRED",
            "bootstrapStarter self-publishing is disabled outside local dev flag ENABLE_SINGLE_USER_CATALOG_PUBLISH=true.",
        )
    fvid = str(uuid.uuid4()) if body.bootstrapStarter else None
    wvid = str(uuid.uuid4()) if body.bootstrapStarter else None
    exists = (
        await session.execute(
            text("SELECT 1 FROM request_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": code},
        )
    ).scalar()
    if exists:
        raise ProblemError(409, "ERR_REQUEST_TYPE_EXISTS", f"Request type {code} already exists")
    sla_id = body.initialSlaPolicyId or SLA_SSI
    if not (
        await session.execute(
            text("SELECT 1 FROM sla_policies WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": sla_id, "tid": ctx.tenant_id},
        )
    ).scalar():
        raise ProblemError(400, "ERR_SLA_POLICY_NOT_FOUND", f"Unknown SLA policy {sla_id}")

    title = body.title.strip()
    desc = body.description.strip()
    asset_class = body.assetClass.strip().upper()
    await session.execute(
        text(
            """
            INSERT INTO request_types (
                tenant_id, code, title, description, asset_class_code, default_sensitivity_tier,
                default_barrier_tags, active_form_schema_version_id, active_workflow_template_ver_id,
                default_sla_label, active
            ) VALUES (CAST(:tid AS UUID), :code, :title, :desc, :aclass, :sens, :barriers, :fvid, :wvid, :sla_lbl, TRUE)
            """
        ),
        {
            "tid": ctx.tenant_id, "code": code, "title": title, "desc": desc, "aclass": asset_class,
            "sens": body.defaultSensitivityTier, "barriers": body.defaultBarrierTags,
            "fvid": fvid, "wvid": wvid, "sla_lbl": body.defaultSlaLabel,
        },
    )
    if body.bootstrapStarter:
        starter_form = build_starter_form(code, title, desc, asset_class)
        starter_wf = build_starter_workflow(code, title)
        await session.execute(
            text(
                "INSERT INTO form_schema_versions (tenant_id, id, request_type_code, version_number, status, change_summary, schema_document, checksum_sha256, created_by_user_id, published_by_user_id) "
                "VALUES (CAST(:tid AS UUID), :id, :code, 1, 'PUBLISHED', 'Starter v1 form', CAST(:doc AS JSONB), :sha, :u, :u)"
            ),
            {"tid": ctx.tenant_id, "id": fvid, "code": code, "doc": json.dumps(starter_form), "sha": sha256_json(starter_form), "u": ctx.user_id},
        )
        await session.execute(
            text(
                "INSERT INTO workflow_template_versions (tenant_id, id, request_type_code, version_number, status, change_summary, template_document, checksum_sha256, created_by_user_id, published_by_user_id) "
                "VALUES (CAST(:tid AS UUID), :id, :code, 1, 'PUBLISHED', 'Starter v1 workflow', CAST(:doc AS JSONB), :sha, :u, :u)"
            ),
            {"tid": ctx.tenant_id, "id": wvid, "code": code, "doc": json.dumps(starter_wf), "sha": sha256_json(starter_wf), "u": ctx.user_id},
        )
        await session.execute(
            text(
                "INSERT INTO routing_rules (tenant_id, id, request_type_code, priority_order, is_catch_all, condition_ast, target_queue_id, target_team_id, target_org_id, acceptance_mode, sla_policy_id, explanation) "
                "VALUES (CAST(:ten_id AS UUID), :id, :code, 99, TRUE, '{}'::JSONB, :qid, :tid, :oid, :amode, :sid, :expl)"
            ),
            {"ten_id": ctx.tenant_id, "id": str(uuid.uuid4()), "code": code, "qid": target_queue_id, "tid": target_team_id, "oid": target_org_id, "amode": acceptance_mode, "sid": sla_id, "expl": f"Default catch-all queue for {code}"},
        )
    await emit_catalog_event(
        session,
        event_type="catalog.request_type.created.v1",
        aggregate_type="request_type",
        aggregate_id=catalog_agg_id(code),
        subject_code=code,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": code, "title": title, "assetClass": asset_class, "bootstrapStarter": body.bootstrapStarter},
    )
    await session.commit()
    return await get_request_type(session, code, tenant_id=ctx.tenant_id)


async def update_request_type(
    session: AsyncSession, code: str, body: UpdateRequestTypeReq, ctx: AuthContext
) -> dict[str, Any]:
    if body.defaultSensitivityTier is not None and body.defaultSensitivityTier not in VALID_SENSITIVITIES:
        raise ProblemError(400, "ERR_INVALID_SENSITIVITY", f"Unsupported sensitivity tier {body.defaultSensitivityTier}")
    cur = (
        await session.execute(
            text("SELECT * FROM request_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": code},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {code}")
    await session.execute(
        text(
            """
            UPDATE request_types
            SET title = COALESCE(CAST(:title AS VARCHAR), title),
                description = COALESCE(CAST(:desc AS TEXT), description),
                asset_class_code = COALESCE(CAST(:ac AS VARCHAR), asset_class_code),
                default_sensitivity_tier = COALESCE(CAST(:sens AS VARCHAR), default_sensitivity_tier),
                default_barrier_tags = COALESCE(CAST(:barriers AS TEXT[]), default_barrier_tags),
                default_sla_label = COALESCE(CAST(:sla AS VARCHAR), default_sla_label),
                active = COALESCE(CAST(:act AS BOOLEAN), active)
            WHERE tenant_id = CAST(:tid AS UUID) AND code = :c
            """
        ),
        {
            "tid": ctx.tenant_id, "c": code, "title": body.title, "desc": body.description,
            "ac": body.assetClass.strip().upper() if body.assetClass else None,
            "sens": body.defaultSensitivityTier, "barriers": body.defaultBarrierTags,
            "sla": body.defaultSlaLabel, "act": body.active,
        },
    )
    await emit_catalog_event(
        session,
        event_type="catalog.request_type.updated.v1",
        aggregate_type="request_type",
        aggregate_id=catalog_agg_id(code),
        subject_code=code,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": code, "active": body.active if body.active is not None else bool(cur["active"])},
    )
    await session.commit()
    return await get_request_type(session, code, tenant_id=ctx.tenant_id)


async def activate_version(
    session: AsyncSession, code: str, body: ActivateVersionReq, ctx: AuthContext
) -> dict[str, Any]:
    table = "form_schema_versions" if body.kind == "FORM" else "workflow_template_versions"
    col = "active_form_schema_version_id" if body.kind == "FORM" else "active_workflow_template_ver_id"
    ver = (
        await session.execute(
            text(
                f"SELECT id, status, version_number FROM {table} "
                "WHERE id = :id AND request_type_code = :c AND tenant_id = CAST(:tid AS UUID)"
            ),
            {"id": body.versionId, "c": code, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not ver:
        raise ProblemError(404, "ERR_VERSION_NOT_FOUND", f"{body.kind} version not found for {code}")
    if ver["status"] != "PUBLISHED":
        raise ProblemError(409, "ERR_VERSION_NOT_PUBLISHED", "Only PUBLISHED versions can be activated")
    await session.execute(
        text(f"UPDATE request_types SET {col} = :vid WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
        {"vid": body.versionId, "tid": ctx.tenant_id, "c": code},
    )
    await emit_catalog_event(
        session,
        event_type="catalog.version.activated.v1",
        aggregate_type="request_type",
        aggregate_id=catalog_agg_id(code),
        subject_code=code,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(ver["version_number"]),
        data={"requestTypeCode": code, "kind": body.kind, "versionId": body.versionId, "versionNumber": int(ver["version_number"])},
    )
    await session.commit()
    return await get_request_type(session, code, tenant_id=ctx.tenant_id)
