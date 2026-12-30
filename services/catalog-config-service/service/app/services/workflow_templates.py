"""Versioned workflow DAG template drafts, publishing, and immutability service (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.clients import validate_rules_via_engine
from app.config import allow_single_user_catalog_publish
from app.events import emit_catalog_event
from app.schemas import WorkflowDraftReq, WorkflowUpdateReq
from app.serializers import serialize_workflow_version
from app.validators import collect_workflow_template_rules, sha256_json, validate_workflow_template


async def list_workflow_templates(session: AsyncSession, request_type_code: str, *, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM workflow_template_versions "
                "WHERE tenant_id = CAST(:tid AS UUID) AND request_type_code = :c "
                "ORDER BY version_number DESC"
            ),
            {"tid": tenant_id, "c": request_type_code},
        )
    ).mappings().all()
    return {"items": [serialize_workflow_version(r) for r in rows]}


async def get_workflow_template(session: AsyncSession, version_id: str, *, tenant_id: str) -> dict[str, Any]:
    r = (
        await session.execute(
            text("SELECT * FROM workflow_template_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_TEMPLATE_NOT_FOUND", "Workflow template version not found")
    return serialize_workflow_version(r)


async def create_workflow_template_draft(
    session: AsyncSession, body: WorkflowDraftReq, ctx: AuthContext
) -> dict[str, Any]:
    if not (
        await session.execute(
            text("SELECT code FROM request_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": body.requestTypeCode},
        )
    ).scalar():
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {body.requestTypeCode}")
    doc = body.templateDocument
    if doc is None and body.cloneFromVersionId:
        src = (
            await session.execute(
                text(
                    "SELECT template_document FROM workflow_template_versions "
                    "WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"
                ),
                {"id": body.cloneFromVersionId, "tid": ctx.tenant_id},
            )
        ).scalar()
        if not src:
            raise ProblemError(404, "ERR_TEMPLATE_NOT_FOUND", "Source workflow template version not found")
        doc = dict(src)
    if doc is None:
        raise ProblemError(400, "ERR_TEMPLATE_REQUIRED", "Provide templateDocument or cloneFromVersionId")
    errs = validate_workflow_template(doc, body.requestTypeCode)
    errs.extend(await validate_rules_via_engine(ctx, predicates=collect_workflow_template_rules(doc)))
    if errs:
        raise ProblemError(400, "ERR_WORKFLOW_TEMPLATE_INVALID", "Workflow template failed DAG validation", errors=errs)
    next_ver = int(
        (
            await session.execute(
                text(
                    "SELECT COALESCE(MAX(version_number), 0) + 1 FROM workflow_template_versions "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND request_type_code = :c"
                ),
                {"tid": ctx.tenant_id, "c": body.requestTypeCode},
            )
        ).scalar()
        or 1
    )
    vid = str(uuid.uuid4())
    row = (
        await session.execute(
            text(
                "INSERT INTO workflow_template_versions (tenant_id, id, request_type_code, version_number, status, change_summary, template_document, checksum_sha256, published_at, created_by_user_id) "
                "VALUES (CAST(:tid AS UUID), :id, :c, :v, 'DRAFT', :cs, CAST(:doc AS JSONB), :sha, NULL, :u) RETURNING *"
            ),
            {"tid": ctx.tenant_id, "id": vid, "c": body.requestTypeCode, "v": next_ver, "cs": body.changeSummary, "doc": json.dumps(doc), "sha": sha256_json(doc), "u": ctx.user_id},
        )
    ).mappings().one()
    await emit_catalog_event(
        session,
        event_type="catalog.workflow_template.draft_created.v1",
        aggregate_type="workflow_template",
        aggregate_id=vid,
        subject_code=body.requestTypeCode,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=next_ver,
        data={"versionId": vid, "requestTypeCode": body.requestTypeCode, "versionNumber": next_ver, "changeSummary": body.changeSummary},
    )
    await session.commit()
    return serialize_workflow_version(row)


async def update_workflow_template_draft(
    session: AsyncSession, version_id: str, body: WorkflowUpdateReq, ctx: AuthContext
) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM workflow_template_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_TEMPLATE_NOT_FOUND", "Workflow template version not found")
    if cur["status"] == "PUBLISHED":
        raise ProblemError(409, "ERR_VERSION_IMMUTABLE", "Published workflow templates are immutable; clone to create a new DRAFT.")
    errs = validate_workflow_template(body.templateDocument, cur["request_type_code"])
    errs.extend(await validate_rules_via_engine(ctx, predicates=collect_workflow_template_rules(body.templateDocument)))
    if errs:
        raise ProblemError(400, "ERR_WORKFLOW_TEMPLATE_INVALID", "Workflow template failed DAG validation", errors=errs)
    row = (
        await session.execute(
            text(
                "UPDATE workflow_template_versions SET template_document = CAST(:doc AS JSONB), "
                "change_summary = COALESCE(CAST(:cs AS TEXT), change_summary), checksum_sha256 = :sha "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND status = 'DRAFT' RETURNING *"
            ),
            {"id": version_id, "tid": ctx.tenant_id, "doc": json.dumps(body.templateDocument), "cs": body.changeSummary, "sha": sha256_json(body.templateDocument)},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(409, "ERR_VERSION_IMMUTABLE", "Published workflow templates are immutable; clone to create a new DRAFT.")
    await session.commit()
    return serialize_workflow_version(row)


async def publish_workflow_template(
    session: AsyncSession, version_id: str, activate: bool, ctx: AuthContext
) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM workflow_template_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_TEMPLATE_NOT_FOUND", "Workflow template version not found")
    if cur["status"] == "PUBLISHED":
        raise ProblemError(409, "ERR_ALREADY_PUBLISHED", "Workflow template version is already PUBLISHED")
    if cur["created_by_user_id"] and str(cur["created_by_user_id"]) == ctx.user_id and not allow_single_user_catalog_publish():
        raise ProblemError(
            403,
            "ERR_MAKER_CHECKER_REQUIRED",
            "A different authorized user must publish this workflow template draft.",
        )
    errs = validate_workflow_template(cur["template_document"], cur["request_type_code"])
    errs.extend(await validate_rules_via_engine(ctx, predicates=collect_workflow_template_rules(cur["template_document"])))
    if errs:
        raise ProblemError(400, "ERR_WORKFLOW_TEMPLATE_INVALID", "Cannot publish invalid workflow template", errors=errs)
    sha = sha256_json(cur["template_document"])
    row = (
        await session.execute(
            text(
                "UPDATE workflow_template_versions SET status = 'PUBLISHED', checksum_sha256 = :sha, "
                "published_at = NOW(), published_by_user_id = :u "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": version_id, "tid": ctx.tenant_id, "sha": sha, "u": ctx.user_id},
        )
    ).mappings().one()
    if activate:
        await session.execute(
            text(
                "UPDATE request_types SET active_workflow_template_ver_id = :vid "
                "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
            ),
            {"vid": version_id, "tid": ctx.tenant_id, "c": cur["request_type_code"]},
        )
    await emit_catalog_event(
        session,
        event_type="catalog.workflow_template.published.v1",
        aggregate_type="workflow_template",
        aggregate_id=version_id,
        subject_code=cur["request_type_code"],
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        data={"versionId": version_id, "requestTypeCode": cur["request_type_code"], "versionNumber": int(row["version_number"]), "checksumSha256": sha, "activated": activate},
    )
    await session.commit()
    return serialize_workflow_version(row)
