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

from app.config import MAX_UPLOAD_BYTES, PUBLIC_APP_BASE_URL, PUBLIC_UPLOAD_PENDING_INTENT_FACTOR
from app.db import pdp
from app.events import emit_document_event
from app.scanner import run_prescan_or_raise
from app.schemas import CreateUploadLinkReq, PublicUploadCompleteReq, PublicUploadIntentReq
from app.serializers import serialize_upload_link
from app.services.document_types import validate_allowed_doc_types_for_link
from app.services.documents import (
    assert_completable_status,
    insert_upload_intent_row,
    parse_uuid_or_400,
    schedule_av_scan,
)
from app.services.file_formats import load_file_formats
from app.services.scope_projection import build_document_resource, fetch_local_scope_descriptor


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
    req_uuid = parse_uuid_or_400(body.requestId, "requestId")
    req_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, req_uuid)
    await pdp.check(ctx, "document:upload_link:create", build_document_resource(req_desc), anti_enumeration_404=True)
    allowed_doc_types = await validate_allowed_doc_types_for_link(
        session, body.allowedDocumentTypes, tenant_id=ctx.tenant_id
    )
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_upload_token(raw_token)
    link_id = str(uuid.uuid4())
    expires_at = datetime.now(timezone.utc) + timedelta(hours=body.expiresInHours)
    parent_sens = str(req_desc.get("sensitivityTier") or "PUBLIC_INTERNAL")
    parent_barriers = list(req_desc.get("barrierTags") or [])
    await session.execute(
        text(
            """
            INSERT INTO client_upload_links (
                tenant_id, id, token_hash, request_id, request_number_label, task_id,
                allowed_document_types, max_files, recipient_hint, created_by_user_id, expires_at,
                owner_org_id, owner_team_id, owner_queue_id, requester_user_id, legal_entity_id,
                sensitivity_tier, barrier_tags
            ) VALUES (
                CAST(:ten_id AS UUID), :id, :th, :rid, :rnum, :tid, :dts, :mf, :hint, :u, :exp,
                CAST(:org AS UUID), CAST(:team AS UUID), CAST(:queue AS UUID),
                CAST(:req_u AS UUID), CAST(:le AS UUID), :sens, CAST(:barriers AS TEXT[])
            )
            """
        ),
        {
            "ten_id": ctx.tenant_id,
            "id": link_id,
            "th": token_hash,
            "rid": req_uuid,
            "rnum": body.requestNumberLabel,
            "tid": parse_uuid_or_400(body.taskId, "taskId") if body.taskId else None,
            "dts": allowed_doc_types,
            "mf": body.maxFiles,
            "hint": body.recipientHint,
            "u": ctx.user_id,
            "exp": expires_at,
            "org": req_desc.get("ownerOrgId"),
            "team": req_desc.get("ownerTeamId"),
            "queue": req_desc.get("ownerQueueId"),
            "req_u": req_desc.get("requesterUserId"),
            "le": req_desc.get("legalEntityId"),
            "sens": parent_sens,
            "barriers": parent_barriers,
        },
    )
    await emit_document_event(
        session,
        event_type="document.upload_link.created.v1",
        aggregate_type="upload_link",
        aggregate_id=link_id,
        subject=f"request/{req_uuid}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        sensitivity=parent_sens,
        barrier_tags=parent_barriers,
        data={
            "linkId": link_id,
            "requestId": req_uuid,
            "allowedDocumentTypes": allowed_doc_types,
            "maxFiles": body.maxFiles,
            "expiresAt": expires_at.isoformat(),
        },
    )
    await session.commit()
    upload_path = f"/upload#{raw_token}"
    return {
        "linkId": link_id,
        "uploadToken": raw_token,
        "uploadPath": upload_path,
        "uploadUrl": f"{PUBLIC_APP_BASE_URL}{upload_path}",
        "expiresAt": expires_at.isoformat(),
        "maxFiles": body.maxFiles,
        "allowedDocumentTypes": allowed_doc_types,
    }


async def list_upload_links(session: AsyncSession, request_id: str, ctx: AuthContext) -> dict[str, Any]:
    req_uuid = parse_uuid_or_400(request_id, "requestId")
    req_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, req_uuid)
    await pdp.check(ctx, "document:file:download", build_document_resource(req_desc), anti_enumeration_404=True)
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
            {"tid": ctx.tenant_id, "rid": req_uuid},
        )
    ).mappings().all()
    return {"items": [serialize_upload_link(r) for r in rows]}


async def revoke_upload_link(session: AsyncSession, link_id: str, ctx: AuthContext) -> dict[str, Any]:
    lid = parse_uuid_or_400(link_id, "linkId")
    existing = (
        await session.execute(
            text(
                "SELECT id, request_id, sensitivity_tier, barrier_tags, revoked_at FROM client_upload_links "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"
            ),
            {"id": lid, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not existing:
        raise ProblemError(404, "ERR_UPLOAD_LINK_NOT_FOUND", "Upload link not found")
    req_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, str(existing["request_id"]))
    await pdp.check(ctx, "document:upload_link:revoke", build_document_resource(req_desc), anti_enumeration_404=True)
    updated = (
        await session.execute(
            text(
                "UPDATE client_upload_links SET revoked_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND revoked_at IS NULL RETURNING id"
            ),
            {"id": lid, "tid": ctx.tenant_id},
        )
    ).scalar()
    if not updated:
        raise ProblemError(409, "ERR_UPLOAD_LINK_ALREADY_REVOKED", "Upload link was already revoked")
    await emit_document_event(
        session,
        event_type="document.upload_link.revoked.v1",
        aggregate_type="upload_link",
        aggregate_id=lid,
        subject=f"request/{existing['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        sensitivity=str(existing["sensitivity_tier"] or req_desc.get("sensitivityTier") or "PUBLIC_INTERNAL"),
        barrier_tags=list(existing["barrier_tags"] or req_desc.get("barrierTags") or []),
        data={"linkId": lid, "requestId": str(existing["request_id"])},
    )
    await session.commit()
    return {"linkId": lid, "revoked": True}


async def inspect_public_upload_link(session: AsyncSession, raw_token: str) -> dict[str, Any]:
    """Minimal safe prompt — exposes zero request metadata, trade details, or other docs."""
    link = await load_valid_link(session, raw_token)
    link_tenant_id = str(link["tenant_id"])
    allowed_doc_types = list(link["allowed_document_types"])
    await session.rollback()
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
    link_id = str(link["id"])
    max_pending = int(link["max_files"]) * PUBLIC_UPLOAD_PENDING_INTENT_FACTOR
    if body.documentType not in link["allowed_document_types"]:
        raise ProblemError(
            400,
            "ERR_DOCUMENT_TYPE_NOT_ALLOWED",
            "Document type not permitted",
            "Document type not permitted for this upload link.",
        )
    await session.rollback()
    from app.db import SessionLocal
    async with tenant_session(SessionLocal, link_tenant_id) as ts:
        pending_count = (
            await ts.execute(
                text(
                    "SELECT COUNT(*) FROM documents "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND upload_link_id = :lid "
                    "AND scan_status = 'UPLOAD_INTENT' AND deleted_at IS NULL"
                ),
                {"tid": link_tenant_id, "lid": link_id},
            )
        ).scalar() or 0
        if int(pending_count) >= max_pending:
            raise ProblemError(
                429,
                "ERR_UPLOAD_INTENT_LIMIT",
                "Too many pending uploads",
                "Maximum pending uploads reached for this link.",
            )
        return await insert_upload_intent_row(
            ts,
            tenant_id=link_tenant_id,
            request_id=str(link["request_id"]),
            task_id=str(link["task_id"]) if link["task_id"] else None,
            source_channel="CLIENT_ONETIME_LINK",
            upload_link_id=link_id,
            document_type=body.documentType,
            file_name=body.fileName,
            declared_content_type=body.contentType,
            size_bytes=body.sizeBytes,
            sha256_hex=body.sha256Hex,
            uploaded_by_user_id=None,
            owner_org_id=str(link["owner_org_id"]) if link.get("owner_org_id") else None,
            owner_team_id=str(link["owner_team_id"]) if link.get("owner_team_id") else None,
            owner_queue_id=str(link["owner_queue_id"]) if link.get("owner_queue_id") else None,
            requester_user_id=str(link["requester_user_id"]) if link.get("requester_user_id") else None,
            legal_entity_id=str(link["legal_entity_id"]) if link.get("legal_entity_id") else None,
            parent_sensitivity_tier=link.get("sensitivity_tier"),
            parent_barrier_tags=list(link.get("barrier_tags") or []),
        )


async def complete_public_upload(
    session: AsyncSession, raw_token: str, body: PublicUploadCompleteReq
) -> dict[str, Any]:
    doc_uuid = parse_uuid_or_400(body.documentId, "documentId")
    link = await load_valid_link(session, raw_token)
    link_tenant_id = str(link["tenant_id"])
    link_id = str(link["id"])
    await session.rollback()
    from app.db import SessionLocal
    async with tenant_session(SessionLocal, link_tenant_id) as ts:
        existing = (
            await ts.execute(
                text(
                    "SELECT * FROM documents WHERE id = :did AND upload_link_id = :lid "
                    "AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL"
                ),
                {"did": doc_uuid, "lid": link_id, "tid": link_tenant_id},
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

        # Atomically reserve an upload slot BEFORE finalizing the document (prevents TOCTOU > max_files)
        already_consumed_slot = bool(existing.get("slot_consumed"))
        if not already_consumed_slot:
            claimed = (
                await ts.execute(
                    text(
                        """
                        UPDATE client_upload_links
                        SET used_count = used_count + 1,
                            consumed_at = CASE WHEN used_count + 1 >= max_files THEN NOW() ELSE consumed_at END
                        WHERE id = :lid AND tenant_id = CAST(:tid AS UUID)
                          AND used_count < max_files
                          AND revoked_at IS NULL
                          AND consumed_at IS NULL
                          AND expires_at > NOW()
                        RETURNING id
                        """
                    ),
                    {"lid": link_id, "tid": link_tenant_id},
                )
            ).scalar()
            if not claimed:
                await ts.rollback()
                raise ProblemError(
                    410,
                    "ERR_UPLOAD_LINK_EXPIRED",
                    "Upload link exhausted or expired",
                    "Upload link is expired, revoked, or already used.",
                )

        doc = (
            await ts.execute(
                text(
                    """
                    UPDATE documents
                    SET scan_status = 'PENDING_SCAN', quarantine_reason = NULL, slot_consumed = TRUE
                    WHERE id = :did AND upload_link_id = :lid AND tenant_id = CAST(:tid AS UUID)
                      AND deleted_at IS NULL AND scan_status IN ('UPLOAD_INTENT', 'SCAN_FAILED')
                    RETURNING *
                    """
                ),
                {"did": doc_uuid, "lid": link_id, "tid": link_tenant_id},
            )
        ).mappings().first()
        if not doc:
            await ts.rollback()
            latest = (
                await ts.execute(
                    text(
                        "SELECT scan_status FROM documents WHERE id = :did AND upload_link_id = :lid "
                        "AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL"
                    ),
                    {"did": doc_uuid, "lid": link_id, "tid": link_tenant_id},
                )
            ).mappings().first()
            if not latest:
                raise ProblemError(404, "ERR_DOCUMENT_NOT_FOUND", "Document not matched to upload link")
            assert_completable_status(latest)
            raise ProblemError(409, "ERR_INVALID_SCAN_TRANSITION", "Upload already finalized")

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
            sensitivity=str(doc["sensitivity_tier"] or "PUBLIC_INTERNAL"),
            barrier_tags=list(doc["barrier_tags"] or []),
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
