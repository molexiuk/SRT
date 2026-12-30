"""Canonical file format policy registry owned by document-service."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.config import VALID_VALIDATOR_KINDS
from app.events import emit_document_event
from app.schemas import CreateFileFormatReq, UpdateFileFormatReq
from app.serializers import serialize_file_format

_BROWSER_EXT_OVERRIDES: dict[str, str] = {
    "csv": "text/csv",
    "md": "text/markdown",
    "tsv": "text/tab-separated-values",
}
_FORBIDDEN_ACTIVE_MIMES = frozenset({
    "text/html",
    "application/xhtml+xml",
    "image/svg+xml",
    "application/javascript",
    "text/javascript",
})


def _assert_safe_mime(mime_type: str) -> None:
    if mime_type in _FORBIDDEN_ACTIVE_MIMES:
        raise ProblemError(
            400,
            "ERR_DANGEROUS_MIME_TYPE",
            "Active web content MIME types are forbidden",
            f"MIME type '{mime_type}' is blocked for security reasons.",
        )


def format_agg_id(mime_type: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, f"srt:file-format:{mime_type}"))


def _validate_validator_kind(raw: str) -> str:
    vk = raw.strip().upper()
    if vk not in VALID_VALIDATOR_KINDS:
        raise ProblemError(
            400,
            "ERR_INVALID_VALIDATOR",
            "Invalid validator kind",
            f"validatorKind must be one of {sorted(VALID_VALIDATOR_KINDS)}",
        )
    return vk


def _normalize_extensions(extensions: list[str]) -> list[str]:
    return [e.strip().lower().lstrip(".") for e in extensions if e.strip()]


async def load_file_formats(
    session: AsyncSession, enabled_only: bool = True, *, tenant_id: str
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            text(
                """
                SELECT * FROM allowed_file_formats
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND (CAST(:eo AS BOOLEAN) = FALSE OR enabled = TRUE)
                ORDER BY category, label, mime_type
                """
            ),
            {"tid": tenant_id, "eo": enabled_only},
        )
    ).mappings().all()
    return [serialize_file_format(r) for r in rows]


async def resolve_and_validate_mime(
    session: AsyncSession,
    file_name: str,
    declared_content_type: str,
    size_bytes: int,
    *,
    tenant_id: str,
) -> dict[str, Any]:
    """Authoritative server-side MIME resolution & policy enforcement."""
    formats = await load_file_formats(session, enabled_only=True, tenant_id=tenant_id)
    by_mime = {f["mimeType"]: f for f in formats}
    ext = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    ct = (declared_content_type or "").strip().lower()

    # Correct common Windows browser quirks (.csv sent as vnd.ms-excel) or blank/generic MIME
    override = _BROWSER_EXT_OVERRIDES.get(ext)
    if override and override in by_mime:
        ct = override
    elif not ct or ct == "application/octet-stream":
        matched = next((f for f in formats if ext and ext in [e.lower() for e in f["extensions"]]), None)
        if matched:
            ct = matched["mimeType"]
        elif "text/plain" in by_mime and not ext:
            ct = "text/plain"

    fmt = by_mime.get(ct)
    if not fmt:
        raise ProblemError(
            415,
            "ERR_UNSUPPORTED_MIME",
            "Invalid file type",
            f"Invalid file type: '{file_name}' ({ct or ext or 'unknown'}) is not enabled in document-service.",
        )
    if size_bytes > int(fmt["maxSizeBytes"]):
        raise ProblemError(
            400,
            "ERR_FILE_TOO_LARGE_FOR_FORMAT",
            "File too large",
            f"File exceeds max size ({fmt['maxSizeBytes']} bytes) for {fmt['label']}.",
        )
    return fmt


async def create_file_format(session: AsyncSession, body: CreateFileFormatReq, ctx: AuthContext) -> dict[str, Any]:
    mt = body.mimeType.strip().lower()
    _assert_safe_mime(mt)
    vk = _validate_validator_kind(body.validatorKind)
    exts = _normalize_extensions(body.extensions)
    exists = (
        await session.execute(
            text("SELECT 1 FROM allowed_file_formats WHERE tenant_id = CAST(:tid AS UUID) AND mime_type = :mt"),
            {"tid": ctx.tenant_id, "mt": mt},
        )
    ).scalar()
    if exists:
        raise ProblemError(409, "ERR_FILE_FORMAT_EXISTS", "File format exists", f"File format {mt} already exists.")
    row = (
        await session.execute(
            text(
                """
                INSERT INTO allowed_file_formats (tenant_id, mime_type, label, category, extensions, validator_kind, max_size_bytes, enabled)
                VALUES (CAST(:tid AS UUID), :mt, :lbl, :cat, :exts, :vk, :max_sz, :en)
                RETURNING *
                """
            ),
            {
                "tid": ctx.tenant_id,
                "mt": mt,
                "lbl": body.label.strip().upper(),
                "cat": body.category.strip().upper(),
                "exts": exts,
                "vk": vk,
                "max_sz": body.maxSizeBytes,
                "en": body.enabled,
            },
        )
    ).mappings().one()
    await emit_document_event(
        session,
        event_type="document.file_format.saved.v1",
        aggregate_type="file_format",
        aggregate_id=format_agg_id(mt),
        subject=f"file-format/{mt}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"mimeType": mt, "label": row["label"], "enabled": bool(row["enabled"])},
    )
    await session.commit()
    return serialize_file_format(row)


async def update_file_format(
    session: AsyncSession, mime_type: str, body: UpdateFileFormatReq, ctx: AuthContext
) -> dict[str, Any]:
    mt = mime_type.strip().lower()
    if body.enabled is not False:
        _assert_safe_mime(mt)
    vk = _validate_validator_kind(body.validatorKind) if body.validatorKind else None
    exts = _normalize_extensions(body.extensions) if body.extensions is not None else None
    cur = (
        await session.execute(
            text("SELECT 1 FROM allowed_file_formats WHERE tenant_id = CAST(:tid AS UUID) AND mime_type = :mt"),
            {"tid": ctx.tenant_id, "mt": mt},
        )
    ).scalar()
    if not cur:
        raise ProblemError(404, "ERR_FILE_FORMAT_NOT_FOUND", "File format not found", f"Unknown file format {mt}.")
    row = (
        await session.execute(
            text(
                """
                UPDATE allowed_file_formats
                SET label = COALESCE(CAST(:lbl AS VARCHAR), label),
                    category = COALESCE(CAST(:cat AS VARCHAR), category),
                    extensions = COALESCE(CAST(:exts AS TEXT[]), extensions),
                    validator_kind = COALESCE(CAST(:vk AS VARCHAR), validator_kind),
                    max_size_bytes = COALESCE(CAST(:max_sz AS BIGINT), max_size_bytes),
                    enabled = COALESCE(CAST(:en AS BOOLEAN), enabled),
                    updated_at = NOW()
                WHERE tenant_id = CAST(:tid AS UUID) AND mime_type = :mt RETURNING *
                """
            ),
            {
                "tid": ctx.tenant_id,
                "mt": mt,
                "lbl": body.label.strip().upper() if body.label else None,
                "cat": body.category.strip().upper() if body.category else None,
                "exts": exts,
                "vk": vk,
                "max_sz": body.maxSizeBytes,
                "en": body.enabled,
            },
        )
    ).mappings().one()
    await emit_document_event(
        session,
        event_type="document.file_format.saved.v1",
        aggregate_type="file_format",
        aggregate_id=format_agg_id(mt),
        subject=f"file-format/{mt}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        data={"mimeType": mt, "label": row["label"], "enabled": bool(row["enabled"])},
    )
    await session.commit()
    return serialize_file_format(row)
