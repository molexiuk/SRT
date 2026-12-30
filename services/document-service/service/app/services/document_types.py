"""Canonical document types registry owned by document-service."""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.config import (
    DEFAULT_RETENTION_DAYS,
    DEFAULT_SENSITIVITY_TIER,
    DOC_TYPE_CODE_RE,
    VALID_SENSITIVITIES,
)
from app.events import emit_document_event
from app.schemas import CreateDocumentTypeReq, UpdateDocumentTypeReq
from app.serializers import serialize_doc_type
from app.services.file_formats import load_file_formats


def doc_type_agg_id(code: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt:document-type:{code}"))


def validate_doc_type_code(raw: str) -> str:
    code = raw.strip().upper()
    if not DOC_TYPE_CODE_RE.match(code):
        raise ProblemError(
            400,
            "ERR_INVALID_DOCUMENT_TYPE",
            "Invalid document type code",
            "Document type code must match ^[A-Z0-9_]{2,64}$.",
        )
    return code


def validate_sensitivity_tier(tier: str) -> str:
    if tier not in VALID_SENSITIVITIES:
        raise ProblemError(
            400,
            "ERR_INVALID_SENSITIVITY",
            "Invalid sensitivity tier",
            f"Unsupported sensitivity tier {tier}. Must be one of {sorted(VALID_SENSITIVITIES)}.",
        )
    return tier


async def validate_upload_against_doc_type(
    session: AsyncSession, doc_type: str, content_type: str, size_bytes: int, *, tenant_id: str
) -> tuple[str, int]:
    """Validate upload against document_types policy and return (sensitivity_tier, retention_days)."""
    if not DOC_TYPE_CODE_RE.match(doc_type):
        raise ProblemError(
            400,
            "ERR_INVALID_DOCUMENT_TYPE",
            "Invalid document type code",
            "Document type code must match ^[A-Z0-9_]{2,64}$.",
        )
    dt = (
        await session.execute(
            text(
                """
                SELECT code, active, allowed_mime_types, max_size_bytes,
                       default_sensitivity_tier, default_retention_days
                FROM document_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c
                """
            ),
            {"tid": tenant_id, "c": doc_type},
        )
    ).mappings().first()
    if not dt:
        raise ProblemError(
            400,
            "ERR_UNKNOWN_DOCUMENT_TYPE",
            "Unknown document type",
            f"Document type '{doc_type}' is not registered in document-service.",
        )
    if not dt["active"]:
        raise ProblemError(
            400,
            "ERR_DOCUMENT_TYPE_INACTIVE",
            "Document type inactive",
            f"Document type {doc_type} is inactive.",
        )
    allowed = list(dt["allowed_mime_types"] or [])
    if allowed and content_type not in allowed:
        raise ProblemError(
            415,
            "ERR_MIME_NOT_ALLOWED_FOR_TYPE",
            "Invalid file type",
            f"Invalid file type: {content_type} is not permitted for {doc_type}.",
        )
    if size_bytes > int(dt["max_size_bytes"]):
        raise ProblemError(
            400,
            "ERR_FILE_TOO_LARGE_FOR_TYPE",
            "File too large",
            f"File exceeds max size ({dt['max_size_bytes']} bytes) for {doc_type}.",
        )
    return (
        str(dt["default_sensitivity_tier"] or DEFAULT_SENSITIVITY_TIER),
        int(dt["default_retention_days"] or DEFAULT_RETENTION_DAYS),
    )


async def validate_allowed_doc_types_for_link(
    session: AsyncSession, doc_types: list[str], *, tenant_id: str
) -> list[str]:
    normalized = [validate_doc_type_code(dt) for dt in doc_types]
    rows = (
        await session.execute(
            text(
                "SELECT code, active FROM document_types "
                "WHERE tenant_id = CAST(:tid AS UUID) AND code = ANY(CAST(:codes AS TEXT[]))"
            ),
            {"tid": tenant_id, "codes": normalized},
        )
    ).mappings().all()
    found_codes = {r["code"] for r in rows}
    missing = sorted(set(normalized) - found_codes)
    if missing:
        raise ProblemError(
            400,
            "ERR_UNKNOWN_DOCUMENT_TYPE",
            "Unknown document type",
            f"Unknown document type(s): {', '.join(missing)}.",
        )
    inactive = [r["code"] for r in rows if not r["active"]]
    if inactive:
        raise ProblemError(
            400,
            "ERR_DOCUMENT_TYPE_INACTIVE",
            "Document type inactive",
            f"Inactive document type(s) cannot be requested: {', '.join(inactive)}.",
        )
    return normalized


async def list_document_types(
    session: AsyncSession,
    *,
    tenant_id: str,
    active_only: bool = True,
    category: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT * FROM document_types
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:ao AS BOOLEAN) = FALSE OR active = TRUE)
                  AND (CAST(:cat AS TEXT) IS NULL OR category = CAST(:cat AS TEXT))
                  AND (CAST(:q AS TEXT) IS NULL OR code ILIKE '%' || CAST(:q AS TEXT) || '%' ESCAPE '\\' OR label ILIKE '%' || CAST(:q AS TEXT) || '%' ESCAPE '\\')
                ORDER BY category, code
                """
            ),
            {
                "tid": tenant_id,
                "ao": active_only,
                "cat": category.upper() if category else None,
                "q": q.strip()[:128].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") if q else None,
            },
        )
    ).mappings().all()
    return {"items": [serialize_doc_type(r) for r in rows]}


async def lookup_document_types(
    session: AsyncSession, *, tenant_id: str, q: str | None = None, limit: int = 50
) -> dict[str, Any]:
    res = await list_document_types(session, tenant_id=tenant_id, active_only=True, category=None, q=q)
    return {
        "items": [
            {
                "value": d["code"],
                "label": f"{d['label']} ({d['code']})",
                "meta": {
                    "label": d["label"],
                    "category": d["category"],
                    "allowedMimeTypes": d["allowedMimeTypes"],
                    "maxSizeBytes": d["maxSizeBytes"],
                    "defaultSensitivityTier": d["defaultSensitivityTier"],
                    "verificationChecklist": d["verificationChecklist"],
                },
            }
            for d in res["items"][:limit]
        ]
    }


async def get_document_type(session: AsyncSession, code: str, *, tenant_id: str) -> dict[str, Any]:
    r = (
        await session.execute(
            text("SELECT * FROM document_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": tenant_id, "c": code.upper()},
        )
    ).mappings().first()
    if not r:
        raise ProblemError(404, "ERR_DOCUMENT_TYPE_NOT_FOUND", "Document type not found", f"Unknown document type {code}.")
    return serialize_doc_type(r)


async def create_document_type(session: AsyncSession, body: CreateDocumentTypeReq, ctx: AuthContext) -> dict[str, Any]:
    code = validate_doc_type_code(body.code)
    sens = validate_sensitivity_tier(body.defaultSensitivityTier)
    enabled_mimes = {f["mimeType"] for f in await load_file_formats(session, enabled_only=True, tenant_id=ctx.tenant_id)}
    mimes = body.allowedMimeTypes or sorted(enabled_mimes)
    invalid_mimes = [m for m in mimes if m not in enabled_mimes]
    if invalid_mimes:
        raise ProblemError(
            400,
            "ERR_UNSUPPORTED_MIME",
            "Invalid file type",
            f"Unsupported or disabled MIME type(s): {', '.join(invalid_mimes)}.",
        )
    exists = (
        await session.execute(
            text("SELECT 1 FROM document_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": code},
        )
    ).scalar()
    if exists:
        raise ProblemError(409, "ERR_DOCUMENT_TYPE_EXISTS", "Document type exists", f"Document type {code} already exists.")
    row = (
        await session.execute(
            text(
                """
                INSERT INTO document_types (
                    tenant_id, code, label, description, category, allowed_mime_types,
                    max_size_bytes, default_retention_days, default_sensitivity_tier,
                    verification_checklist_json, active
                ) VALUES (
                    CAST(:tid AS UUID), :code, :label, :desc, :cat, :mimes, :max_sz, :ret, :sens, CAST(:chk AS JSONB), TRUE
                ) RETURNING *
                """
            ),
            {
                "tid": ctx.tenant_id,
                "code": code,
                "label": body.label.strip(),
                "desc": body.description.strip(),
                "cat": body.category.strip().upper(),
                "mimes": mimes,
                "max_sz": body.maxSizeBytes,
                "ret": body.defaultRetentionDays,
                "sens": sens,
                "chk": json.dumps(body.verificationChecklist),
            },
        )
    ).mappings().one()
    await emit_document_event(
        session,
        event_type="document.type.created.v1",
        aggregate_type="document_type",
        aggregate_id=doc_type_agg_id(code),
        subject=f"document-type/{code}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": code, "label": body.label.strip(), "category": body.category.strip().upper()},
    )
    await session.commit()
    return serialize_doc_type(row)


async def update_document_type(
    session: AsyncSession, code: str, body: UpdateDocumentTypeReq, ctx: AuthContext
) -> dict[str, Any]:
    norm_code = code.strip().upper()
    if body.defaultSensitivityTier is not None:
        validate_sensitivity_tier(body.defaultSensitivityTier)
    if body.allowedMimeTypes is not None:
        known_mimes = {f["mimeType"] for f in await load_file_formats(session, enabled_only=True, tenant_id=ctx.tenant_id)}
        invalid_mimes = [m for m in body.allowedMimeTypes if m not in known_mimes]
        if invalid_mimes:
            raise ProblemError(
                400,
                "ERR_UNSUPPORTED_MIME",
                "Invalid file type",
                f"Unknown MIME type(s): {', '.join(invalid_mimes)}.",
            )
    cur = (
        await session.execute(
            text("SELECT 1 FROM document_types WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"),
            {"tid": ctx.tenant_id, "c": norm_code},
        )
    ).scalar()
    if not cur:
        raise ProblemError(404, "ERR_DOCUMENT_TYPE_NOT_FOUND", "Document type not found", f"Unknown document type {norm_code}.")
    row = (
        await session.execute(
            text(
                """
                UPDATE document_types
                SET label = COALESCE(CAST(:label AS VARCHAR), label),
                    description = COALESCE(CAST(:desc AS TEXT), description),
                    category = COALESCE(CAST(:cat AS VARCHAR), category),
                    allowed_mime_types = COALESCE(CAST(:mimes AS TEXT[]), allowed_mime_types),
                    max_size_bytes = COALESCE(CAST(:max_sz AS BIGINT), max_size_bytes),
                    default_retention_days = COALESCE(CAST(:ret AS INTEGER), default_retention_days),
                    default_sensitivity_tier = COALESCE(CAST(:sens AS VARCHAR), default_sensitivity_tier),
                    verification_checklist_json = COALESCE(CAST(:chk AS JSONB), verification_checklist_json),
                    active = COALESCE(CAST(:act AS BOOLEAN), active),
                    updated_at = NOW()
                WHERE tenant_id = CAST(:tid AS UUID) AND code = :c RETURNING *
                """
            ),
            {
                "tid": ctx.tenant_id,
                "c": norm_code,
                "label": body.label,
                "desc": body.description,
                "cat": body.category.strip().upper() if body.category else None,
                "mimes": body.allowedMimeTypes,
                "max_sz": body.maxSizeBytes,
                "ret": body.defaultRetentionDays,
                "sens": body.defaultSensitivityTier,
                "chk": json.dumps(body.verificationChecklist) if body.verificationChecklist is not None else None,
                "act": body.active,
            },
        )
    ).mappings().one()
    await emit_document_event(
        session,
        event_type="document.type.updated.v1",
        aggregate_type="document_type",
        aggregate_id=doc_type_agg_id(norm_code),
        subject=f"document-type/{norm_code}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"code": norm_code, "active": bool(row["active"])},
    )
    await session.commit()
    return serialize_doc_type(row)
