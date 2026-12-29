"""Versioned dynamic form schema drafts, publishing, immutability, and payload validation (tenant-scoped)."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.ast_eval import validate_payload_against_schema
from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_catalog_event
from app.schemas import FormSchemaDraftReq, FormSchemaUpdateReq, ValidateReq
from app.serializers import serialize_form_version
from app.validators import sha256_json, validate_form_schema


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
    if errs:
        raise ProblemError(400, "ERR_FORM_SCHEMA_INVALID", "Form schema failed structural validation", errors=errs)
    row = (
        await session.execute(
            text(
                "UPDATE form_schema_versions SET schema_document = CAST(:doc AS JSONB), "
                "change_summary = COALESCE(CAST(:cs AS TEXT), change_summary), checksum_sha256 = :sha "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"
            ),
            {"id": version_id, "tid": ctx.tenant_id, "doc": json.dumps(body.schemaDocument), "cs": body.changeSummary, "sha": sha256_json(body.schemaDocument)},
        )
    ).mappings().one()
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
    errs = validate_form_schema(cur["schema_document"], cur["request_type_code"])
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


async def validate_form_payload(session: AsyncSession, version_id: str, body: ValidateReq, *, tenant_id: str) -> dict[str, Any]:
    r = (
        await session.execute(
            text("SELECT schema_document FROM form_schema_versions WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": version_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_SCHEMA_NOT_FOUND", "Form schema version not found")
    return validate_payload_against_schema(r["schema_document"], body.payload, mode=body.mode)
