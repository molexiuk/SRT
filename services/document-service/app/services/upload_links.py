"""Capability-token one-time client upload links service (tenant-bound, no client login required)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError
from srt_common.rls import set_scoped_guc, tenant_session

from app.config import MAX_UPLOAD_BYTES, PUBLIC_APP_BASE_URL
from app.events import emit_document_event
from app.scanner import run_prescan_or_raise
from app.schemas import CreateUploadLinkReq, PublicUploadCompleteReq, PublicUploadIntentReq
from app.serializers import serialize_upload_link
from app.services.document_types import validate_allowed_doc_types_for_link
from app.services.documents import assert_completable_status, insert_upload_intent_row, schedule_av_scan
from app.services.file_formats import load_file_formats


def hash_upload_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


async def load_valid_link(session: AsyncSession, raw_token: str) -> Any:
    th = hash_upload_token(raw_token)
    await set_scoped_guc(session, "app.upload_token_hash", th)
    row = (
        await session.execute(text("SELECT * FROM client_upload_links WHERE token_hash = :th"), {"th": th})
    ).mappings().first()
    if not row:
        raise ProblemError(
            410,
            "ERR_UPLOAD_LINK_INVALID",
            "Upload link invalid",
            "Upload link is invalid, expired, revoked, or already used.",
        )
    now = datetime.now(timezone.utc)
    if (
        row["revoked_at"] is not None
        or row["consumed_at"] is not None
        or row["used_count"] >= row["max_files"]
        or row["expires_at"] <= now
    ):
        raise ProblemError(
            410,
            "ERR_UPLOAD_LINK_EXPIRED",
            "Upload link expired",
            "Upload link is expired, revoked, or already used.",
        )
    return row


async def _resolve_link_format_policy(
    session: AsyncSession, allowed_doc_types: list[str], *, tenant_id: str
) -> tuple[list[dict[str, Any]], int]:
    enabled_formats = await load_file_formats(session, enabled_only=True, tenant_id=tenant_id)
    dt_rows = (
        await session.execute(
            text(
                """
                SELECT code, allowed_mime_types, max_size_bytes
                FROM document_types
                WHERE tenant_id = CAST(:tid AS UUID) AND code = ANY(CAST(:codes AS TEXT[]))
                """
            ),
            {"tid": tenant_id, "codes": allowed_doc_types},
        )
    ).mappings().all()
    if not dt_rows:
        return enabled_formats, MAX_UPLOAD_BYTES
    union_mimes: set[str] = set()
    max_sz = 0
    for r in dt_rows:
        union_mimes.update(r["allowed_mime_types"] or [])
        max_sz = max(max_sz, int(r["max_size_bytes"]))
    link_formats = [f for f in enabled_formats if not union_mimes or f["mimeType"] in union_mimes]
    return link_formats, max_sz or MAX_UPLOAD_BYTES


async def create_upload_link(session: AsyncSession, body: CreateUploadLinkReq, ctx: AuthContext) -> dict[str, Any]:
    allowed_doc_types = await validate_allowed_doc_types_for_link(
        session, body.allowedDocumentTypes, tenant_id=ctx.tenant_id
    )
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_upload_token(raw_token)
    link_id = str(uuid.uuid4())
    expires_at = datetime.now(timezone.utc) + timedelta(hours=body.expiresInHours)
    await session.execute(
        text(
            """
            INSERT INTO client_upload_links (
                tenant_id, id, token_hash, request_id, request_number_label, task_id,
                allowed_document_types, max_files, recipient_hint, created_by_user_id, expires_at
            ) VALUES (
                CAST(:ten_id AS UUID), :id, :th, :rid, :rnum, :tid, :dts, :mf, :hint, :u, :exp
            )
            """
        ),
        {
            "ten_id": ctx.tenant_id,
            "id": link_id,
            "th": token_hash,
            "rid": body.requestId,
            "rnum": body.requestNumberLabel,
            "tid": body.taskId,
            "dts": allowed_doc_types,
            "mf": body.maxFiles,
            "hint": body.recipientHint,
            "u": ctx.user_id,
            "exp": expires_at,
        },
    )
    await session.commit()
    upload_path = f"/upload/{raw_token}"
    return {
        "linkId": link_id,
        "uploadToken": raw_token,
        "uploadPath": upload_path,
        "uploadUrl": f"{PUBLIC_APP_BASE_URL}{upload_path}",
        "expiresAt": expires_at.isoformat(),
        "maxFiles": body.maxFiles,
        "allowedDocumentTypes": allowed_doc_types,
    }


async def list_upload_links(session: AsyncSession, request_id: str, *, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                """
                SELECT id, request_number_label, allowed_document_types, max_files, used_count,
                       recipient_hint, expires_at, revoked_at, consumed_at, created_at
                FROM client_upload_links
                WHERE tenant_id = CAST(:tid AS UUID) AND request_id = :rid
                ORDER BY created_at DESC
                """
            ),
            {"tid": tenant_id, "rid": request_id},
        )
    ).mappings().all()
    return {"items": [serialize_upload_link(r) for r in rows]}


async def revoke_upload_link(session: AsyncSession, link_id: str, *, tenant_id: str) -> dict[str, Any]:
    updated = (
        await session.execute(
            text(
                "UPDATE client_upload_links SET revoked_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING id"
            ),
            {"id": link_id, "tid": tenant_id},
        )
    ).scalar()
    if not updated:
        raise ProblemError(404, "ERR_UPLOAD_LINK_NOT_FOUND", "Upload link not found")
    await session.commit()
    return {"linkId": link_id, "revoked": True}


async def inspect_public_upload_link(session: AsyncSession, raw_token: str) -> dict[str, Any]:
    """Minimal safe prompt — exposes zero request metadata, trade details, or other docs."""
    link = await load_valid_link(session, raw_token)
    link_tenant_id = str(link["tenant_id"])
    allowed_doc_types = list(link["allowed_document_types"])
    from app.db import SessionLocal
    async with tenant_session(SessionLocal, link_tenant_id) as ts:
        link_formats, max_file_size = await _resolve_link_format_policy(
            ts, allowed_doc_types, tenant_id=link_tenant_id
        )
    return {
        "referenceNumber": link["request_number_label"],
        "allowedDocumentTypes": allowed_doc_types,
        "remainingUploads": int(link["max_files"]) - int(link["used_count"]),
        "maxFileSizeBytes": max_file_size,
        "allowedContentTypes": [f["mimeType"] for f in link_formats],
        "allowedFileFormats": link_formats,
        "expiresAt": link["expires_at"].isoformat(),
    }


async def create_public_upload_intent(
    session: AsyncSession, raw_token: str, body: PublicUploadIntentReq
) -> dict[str, Any]:
    link = await load_valid_link(session, raw_token)
    link_tenant_id = str(link["tenant_id"])
    if body.documentType not in link["allowed_document_types"]:
        raise ProblemError(
            400,
            "ERR_DOCUMENT_TYPE_NOT_ALLOWED",
            "Document type not permitted",
            "Document type not permitted for this upload link.",
        )
    from app.db import SessionLocal
    async with tenant_session(SessionLocal, link_tenant_id) as ts:
        return await insert_upload_intent_row(
            ts,
            tenant_id=link_tenant_id,
            request_id=str(link["request_id"]),
            task_id=str(link["task_id"]) if link["task_id"] else None,
            source_channel="CLIENT_ONETIME_LINK",
            upload_link_id=str(link["id"]),
            document_type=body.documentType,
            file_name=body.fileName,
            declared_content_type=body.contentType,
            size_bytes=body.sizeBytes,
            sha256_hex=body.sha256Hex,
            uploaded_by_user_id=None,
        )


async def complete_public_upload(
    session: AsyncSession, raw_token: str, body: PublicUploadCompleteReq
) -> dict[str, Any]:
    link = await load_valid_link(session, raw_token)
    link_tenant_id = str(link["tenant_id"])
    from app.db import SessionLocal
    async with tenant_session(SessionLocal, link_tenant_id) as ts:
        existing = (
            await ts.execute(
                text(
                    "SELECT * FROM documents WHERE id = :did AND upload_link_id = :lid "
                    "AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL"
                ),
                {"did": body.documentId, "lid": str(link["id"]), "tid": link_tenant_id},
            )
        ).mappings().first()
        if not existing:
            raise ProblemError(404, "ERR_DOCUMENT_NOT_FOUND", "Document not matched to upload link")
        assert_completable_status(existing)
        await ts.rollback()

        corr_id = str(uuid.uuid4())
        await run_prescan_or_raise(
            existing,
            actor_user_id=None,
            correlation_id=corr_id,
            source_channel="CLIENT_ONETIME_LINK",
            tenant_id=link_tenant_id,
        )

        link = await load_valid_link(ts, raw_token)
        doc = (
            await ts.execute(
                text(
                    """
                    UPDATE documents SET scan_status = 'PENDING_SCAN', quarantine_reason = NULL
                    WHERE id = :did AND upload_link_id = :lid AND tenant_id = CAST(:tid AS UUID)
                      AND deleted_at IS NULL AND scan_status IN ('UPLOAD_INTENT', 'SCAN_FAILED')
                    RETURNING *
                    """
                ),
                {"did": body.documentId, "lid": str(link["id"]), "tid": link_tenant_id},
            )
        ).mappings().first()
        if not doc:
            latest = (
                await ts.execute(
                    text(
                        "SELECT scan_status FROM documents WHERE id = :did AND upload_link_id = :lid "
                        "AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL"
                    ),
                    {"did": body.documentId, "lid": str(link["id"]), "tid": link_tenant_id},
                )
            ).mappings().first()
            if not latest:
                raise ProblemError(404, "ERR_DOCUMENT_NOT_FOUND", "Document not matched to upload link")
            assert_completable_status(latest)
            raise ProblemError(409, "ERR_INVALID_SCAN_TRANSITION", "Upload already finalized")

        await ts.execute(
            text(
                """
                UPDATE client_upload_links
                SET used_count = used_count + 1,
                    consumed_at = CASE WHEN used_count + 1 >= max_files THEN NOW() ELSE consumed_at END
                WHERE id = :lid AND tenant_id = CAST(:tid AS UUID) AND used_count < max_files
                """
            ),
            {"lid": str(link["id"]), "tid": link_tenant_id},
        )
        await emit_document_event(
            ts,
            event_type="document.file.upload_completed.v1",
            aggregate_type="document",
            aggregate_id=str(doc["id"]),
            subject=f"request/{doc['request_id']}",
            actor_user_id=None,
            correlation_id=corr_id,
            tenant_id=link_tenant_id,
            aggregate_version=int(doc["version_number"]),
            data={
                "documentId": str(doc["id"]),
                "requestId": str(doc["request_id"]),
                "documentType": doc["document_type"],
                "sourceChannel": "CLIENT_ONETIME_LINK",
            },
        )
        await ts.commit()
    schedule_av_scan(doc, correlation_id=corr_id, actor_user_id=None, tenant_id=link_tenant_id)
    return {
        "status": "RECEIVED",
        "documentId": str(doc["id"]),
        "message": "Thank you — your document has been received securely and is being scanned.",
    }
