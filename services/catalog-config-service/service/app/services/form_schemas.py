"""Versioned dynamic form schema drafts, publishing, immutability, and payload validation (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.clients import evaluate_form_via_engine, validate_rules_via_engine
from app.config import allow_single_user_catalog_publish
from app.events import emit_catalog_event
from app.schemas import FormSchemaDraftReq, FormSchemaUpdateReq, ValidateReq
from app.serializers import serialize_form_version
from app.validators import collect_form_schema_rules, sha256_json, validate_form_schema


async def list_form_schemas(session: AsyncSession, request_type_code: str, *, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT * FROM form_schema_versions "
                "WHERE tenant_id = CAST(:tid AS UUID) AND request_type_code = :c "
                "ORDER BY version_number DESC"
            ),
            {"tid": tenant_id, "c": request_type_code},
        )
    ).mappings().all()
    return {"items": [serialize_form_version(r) for r in rows]}


async def get_form_schema(session: AsyncSession, version_id: str, *, tenant_id: str) -> dict[str, Any]:
    r = (
        await session.execute(
            text("SELECT * FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Form schema version not found")
    return serialize_form_version(r)


async def create_form_schema_draft(session: AsyncSession, body: FormSchemaDraftReq, ctx: AuthContext) -> dict[str, Any]:
    if not (
        await session.execute(
            text("SELECT code FROM request_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": body.requestTypeCode},
        )
    ).scalar():
        raise ProblemError(404, "ERR_REQUEST_TYPE_NOT_FOUND", f"Unknown request type {body.requestTypeCode}")
    doc = body.schemaDocument
    if doc is None and body.cloneFromVersionId:
        src = (
            await session.execute(
                text("SELECT schema_document FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": body.cloneFromVersionId, "tid": ctx.tenant_id},
            )
        ).scalar()
        if not src:
            raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Source form schema version not found")
        doc = dict(src)
    if doc is None:
        raise ProblemError(400, "ERR_SCHEMA_REQUIRED", "Provide schemaDocument or cloneFromVersionId")
    errs = validate_form_schema(doc, body.requestTypeCode)
    preds, pats = collect_form_schema_rules(doc)
    errs.extend(await validate_rules_via_engine(ctx, predicates=preds, patterns=pats))
    if errs:
        raise ProblemError(400, "ERR_FORM_SCHEMA_INVALID", "Form schema failed structural validation", errors=errs)
    next_ver = int(
        (
            await session.execute(
                text(
                    "SELECT COALESCE(MAX(version_number), 0) + 1 FROM form_schema_versions "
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
                "INSERT INTO form_schema_versions (tenant_id, id, request_type_code, version_number, status, change_summary, schema_document, checksum_sha256, published_at, created_by_user_id) "
                "VALUES (CAST(:tid AS UUID), :id, :c, :v, 'DRAFT', :cs, CAST(:doc AS JSONB), :sha, NULL, :u) RETURNING *"
            ),
            {"tid": ctx.tenant_id, "id": vid, "c": body.requestTypeCode, "v": next_ver, "cs": body.changeSummary, "doc": json.dumps(doc), "sha": sha256_json(doc), "u": ctx.user_id},
        )
    ).mappings().one()
    await emit_catalog_event(
        session,
        event_type="catalog.form_schema.draft_created.v1",
        aggregate_type="form_schema",
        aggregate_id=vid,
        subject_code=body.requestTypeCode,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=next_ver,
        data={"versionId": vid, "requestTypeCode": body.requestTypeCode, "versionNumber": next_ver, "changeSummary": body.changeSummary},
    )
    await session.commit()
    return serialize_form_version(row)


async def update_form_schema_draft(
    session: AsyncSession, version_id: str, body: FormSchemaUpdateReq, ctx: AuthContext
) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Form schema version not found")
    if cur["status"] == "PUBLISHED":
        raise ProblemError(409, "ERR_VERSION_IMMUTABLE", "Published form schema versions are immutable; clone to create a new DRAFT.")
    errs = validate_form_schema(body.schemaDocument, cur["request_type_code"])
    preds, pats = collect_form_schema_rules(body.schemaDocument)
    errs.extend(await validate_rules_via_engine(ctx, predicates=preds, patterns=pats))
    if errs:
        raise ProblemError(400, "ERR_FORM_SCHEMA_INVALID", "Form schema failed structural validation", errors=errs)
    row = (
        await session.execute(
            text(
                "UPDATE form_schema_versions SET schema_document = CAST(:doc AS JSONB), "
                "change_summary = COALESCE(CAST(:cs AS TEXT), change_summary), checksum_sha256 = :sha "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND status = 'DRAFT' RETURNING *"
            ),
            {"id": version_id, "tid": ctx.tenant_id, "doc": json.dumps(body.schemaDocument), "cs": body.changeSummary, "sha": sha256_json(body.schemaDocument)},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(409, "ERR_VERSION_IMMUTABLE", "Published form schema versions are immutable; clone to create a new DRAFT.")
    await session.commit()
    return serialize_form_version(row)


async def publish_form_schema(session: AsyncSession, version_id: str, activate: bool, ctx: AuthContext) -> dict[str, Any]:
    cur = (
        await session.execute(
            text("SELECT * FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not cur:
        raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Form schema version not found")
    if cur["status"] == "PUBLISHED":
        raise ProblemError(409, "ERR_ALREADY_PUBLISHED", "Form schema version is already PUBLISHED")
    if cur["created_by_user_id"] and str(cur["created_by_user_id"]) == ctx.user_id and not allow_single_user_catalog_publish():
        raise ProblemError(
            403,
            "ERR_MAKER_CHECKER_REQUIRED",
            "A different authorized user must publish this form schema draft.",
        )
    errs = validate_form_schema(cur["schema_document"], cur["request_type_code"])
    preds, pats = collect_form_schema_rules(cur["schema_document"])
    errs.extend(await validate_rules_via_engine(ctx, predicates=preds, patterns=pats))
    if errs:
        raise ProblemError(400, "ERR_FORM_SCHEMA_INVALID", "Cannot publish invalid form schema", errors=errs)
    sha = sha256_json(cur["schema_document"])
    row = (
        await session.execute(
            text(
                "UPDATE form_schema_versions SET status = 'PUBLISHED', checksum_sha256 = :sha, "
                "published_at = NOW(), published_by_user_id = :u "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": version_id, "tid": ctx.tenant_id, "sha": sha, "u": ctx.user_id},
        )
    ).mappings().one()
    if activate:
        await session.execute(
            text("UPDATE request_types SET active_form_schema_version_id = :vid WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"vid": version_id, "tid": ctx.tenant_id, "c": cur["request_type_code"]},
        )
    await emit_catalog_event(
        session,
        event_type="catalog.form_schema.published.v1",
        aggregate_type="form_schema",
        aggregate_id=version_id,
        subject_code=cur["request_type_code"],
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        data={"versionId": version_id, "requestTypeCode": cur["request_type_code"], "versionNumber": int(row["version_number"]), "checksumSha256": sha, "activated": activate},
    )
    await session.commit()
    return serialize_form_version(row)


async def validate_form_payload(session: AsyncSession, version_id: str, body: ValidateReq, *, ctx: AuthContext) -> dict[str, Any]:
    r = (
        await session.execute(
            text("SELECT schema_document FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Form schema version not found")
    return await evaluate_form_via_engine(ctx, schema_doc=r["schema_document"], payload=body.payload, mode=body.mode)
