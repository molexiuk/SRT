"""Core document lifecycle, versioning, governance, and verification domain service (tenant-scoped)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.config import (
    DOWNLOAD_URL_TTL_SECONDS,
    SENSITIVITY_RANK,
    UPLOAD_INTENT_TTL_SECONDS,
    VALID_COMPLETABLE_SCAN_STATUSES,
)
from app.db import pdp
from app.events import emit_document_event
from app.scanner import assert_document_clean, run_av_scan_async, run_prescan_or_raise
from app.schemas import LegalHoldReq, UpdateDocumentMetadataReq, UploadIntentReq, VerifyReq
from app.serializers import serialize_doc
from app.services.cleanup import enqueue_object_cleanup, mark_cleanup_done
from app.services.document_types import validate_sensitivity_tier, validate_upload_against_doc_type
from app.services.file_formats import resolve_and_validate_mime
from app.services.scope_projection import build_document_resource, fetch_local_scope_descriptor
from app.storage import build_object_key, delete_object_safe, presign_get_url, presign_post_upload, sanitize_file_name


def parse_uuid_or_400(raw: str, label: str = "id") -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError) as exc:
        raise ProblemError(400, "ERR_INVALID_ID", f"Invalid {label}", f"{label} must be a valid UUID.") from exc


def _max_sensitivity(*tiers: str | None) -> str:
    valid = [t for t in tiers if t]
    if not valid:
        return "PUBLIC_INTERNAL"
    return max(valid, key=lambda t: SENSITIVITY_RANK.get(t, 0))


def compute_retention_until(retention_days: int) -> date:
    return datetime.now(timezone.utc).date() + timedelta(days=retention_days)


def assert_completable_status(doc: Any) -> None:
    if doc["scan_status"] not in VALID_COMPLETABLE_SCAN_STATUSES:
        raise ProblemError(
            409,
            "ERR_INVALID_SCAN_TRANSITION",
            "Upload already finalized",
            f"Cannot complete document while scan status is {doc['scan_status']}.",
        )


async def fetch_active_document(session: AsyncSession, document_id: str, tenant_id: str) -> Any:
    doc_uuid = parse_uuid_or_400(document_id, "documentId")
    row = (
        await session.execute(
            text("SELECT * FROM documents WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL"),
            {"id": doc_uuid, "tid": tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_DOCUMENT_NOT_FOUND", "Document not found")
    return row


async def _authorize_doc(
    session: AsyncSession,
    ctx: AuthContext,
    permission: str,
    doc_row: Any,
    *,
    maker_user_ids: list[str] | None = None,
) -> dict[str, Any]:
    scope_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, str(doc_row["request_id"]))
    res = build_document_resource(scope_desc, doc_row=doc_row, maker_user_ids=maker_user_ids)
    await pdp.check(ctx, permission, res, anti_enumeration_404=True)
    return scope_desc


async def resolve_versioning(
    session: AsyncSession,
    *,
    tenant_id: str,
    request_id: str,
    document_type: str,
    supersedes_document_id: str | None = None,
) -> tuple[int, str | None]:
    if supersedes_document_id:
        sup_uuid = parse_uuid_or_400(supersedes_document_id, "supersedesDocumentId")
        prev = (
            await session.execute(
                text(
                    """
                    SELECT id, request_id, version_number FROM documents
                    WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL
                    """
                ),
                {"id": sup_uuid, "tid": tenant_id},
            )
        ).mappings().first()
        if not prev:
            raise ProblemError(404, "ERR_SUPERSEDED_NOT_FOUND", "Superseded document not found")
        if str(prev["request_id"]) != str(request_id):
            raise ProblemError(
                400,
                "ERR_SUPERSEDE_SCOPE_MISMATCH",
                "Invalid supersede target",
                "Superseded document must belong to the same request/owner reference.",
            )
        return (int(prev["version_number"]) + 1, str(prev["id"]))

    max_ver = (
        await session.execute(
            text(
                """
                SELECT COALESCE(MAX(version_number), 0) FROM documents
                WHERE tenant_id = CAST(:tid AS UUID) AND request_id = :rid
                  AND document_type = :dt AND deleted_at IS NULL
                """
            ),
            {"tid": tenant_id, "rid": request_id, "dt": document_type},
        )
    ).scalar()
    return (int(max_ver or 0) + 1, None)


async def insert_upload_intent_row(
    session: AsyncSession,
    *,
    tenant_id: str,
    request_id: str,
    task_id: str | None,
    source_channel: str,
    upload_link_id: str | None,
    document_type: str,
    file_name: str,
    declared_content_type: str,
    size_bytes: int,
    sha256_hex: str,
    uploaded_by_user_id: str | None,
    supersedes_document_id: str | None = None,
    sensitivity_tier: str | None = None,
    barrier_tags: list[str] | None = None,
    owner_org_id: str | None = None,
    owner_team_id: str | None = None,
    owner_queue_id: str | None = None,
    requester_user_id: str | None = None,
    legal_entity_id: str | None = None,
    parent_sensitivity_tier: str | None = None,
    parent_barrier_tags: list[str] | None = None,
) -> dict[str, Any]:
    """Shared upload-intent builder for both internal UI and capability-token uploads."""
    safe_name = sanitize_file_name(file_name)
    fmt = await resolve_and_validate_mime(session, safe_name, declared_content_type, size_bytes, tenant_id=tenant_id)
    canonical_ct = fmt["mimeType"]
    default_sens, retention_days = await validate_upload_against_doc_type(
        session, document_type, canonical_ct, size_bytes, tenant_id=tenant_id
    )
    caller_sens = validate_sensitivity_tier(sensitivity_tier) if sensitivity_tier else None
    resolved_sens = _max_sensitivity(default_sens, parent_sensitivity_tier, caller_sens)
    resolved_barriers = sorted(set(parent_barrier_tags or []) | set(barrier_tags or []))
    retention_until = compute_retention_until(retention_days)
    version_number, supersedes_id = await resolve_versioning(
        session,
        tenant_id=tenant_id,
        request_id=request_id,
        document_type=document_type,
        supersedes_document_id=supersedes_document_id,
    )
    doc_id = str(uuid.uuid4())
    obj_key = build_object_key(
        request_id,
        doc_id,
        safe_name,
        channel=source_channel,
        tenant_id=tenant_id,
        version_number=version_number,
    )
    expires = datetime.now(timezone.utc) + timedelta(seconds=UPLOAD_INTENT_TTL_SECONDS)
    post = presign_post_upload(obj_key, canonical_ct, max_size_bytes=size_bytes, expires_in=UPLOAD_INTENT_TTL_SECONDS)

    await session.execute(
        text(
            """
            INSERT INTO documents (
                tenant_id, id, request_id, task_id, source_channel, upload_link_id, document_type,
                file_name, content_type, size_bytes, sha256_hex, object_key,
                version_number, supersedes_document_id, scan_status, verification_status,
                sensitivity_tier, barrier_tags, retention_until, uploaded_by_user_id,
                owner_org_id, owner_team_id, owner_queue_id, requester_user_id, legal_entity_id
            ) VALUES (
                CAST(:ten_id AS UUID), :id, :rid, :tid, :ch, :lid, :dt, :fn, :ct, :sz, :sha, :key,
                :ver, :sup, 'UPLOAD_INTENT', 'PENDING', :sens, CAST(:tags AS TEXT[]), :ret, :u,
                CAST(:org AS UUID), CAST(:team AS UUID), CAST(:queue AS UUID),
                CAST(:req_u AS UUID), CAST(:le AS UUID)
            )
            """
        ),
        {
            "ten_id": tenant_id,
            "id": doc_id,
            "rid": request_id,
            "tid": parse_uuid_or_400(task_id, "taskId") if task_id else None,
            "ch": source_channel,
            "lid": upload_link_id,
            "dt": document_type,
            "fn": safe_name,
            "ct": canonical_ct,
            "sz": size_bytes,
            "sha": sha256_hex,
            "key": obj_key,
            "ver": version_number,
            "sup": supersedes_id,
            "sens": resolved_sens,
            "tags": resolved_barriers,
            "ret": retention_until,
            "u": uploaded_by_user_id,
            "org": owner_org_id,
            "team": owner_team_id,
            "queue": owner_queue_id,
            "req_u": requester_user_id,
            "le": legal_entity_id,
        },
    )
    await session.commit()
    return {
        "documentId": doc_id,
        "uploadMethod": "POST",
        "uploadUrl": post["url"],
        "formFields": post["fields"],
        "expiresAt": expires.isoformat(),
        "contentType": canonical_ct,
        "versionNumber": version_number,
        "sensitivityTier": resolved_sens,
        "retentionUntil": retention_until.isoformat(),
        "requiredHeaders": {},
    }


def schedule_av_scan(doc: Any, *, correlation_id: str, actor_user_id: str | None, tenant_id: str) -> None:
    asyncio.create_task(
        run_av_scan_async(
            str(doc["id"]),
            doc["object_key"],
            doc["content_type"],
            doc["file_name"],
            str(doc["request_id"]),
            correlation_id,
            actor_user_id,
            version_number=int(doc["version_number"]),
            expected_size_bytes=int(doc["size_bytes"]),
            expected_sha256=str(doc["sha256_hex"]),
            tenant_id=tenant_id,
        )
    )


async def list_documents(
    session: AsyncSession,
    ctx: AuthContext,
    *,
    request_id: str | None = None,
    document_type: str | None = None,
    scan_status: str | None = None,
    verification_status: str | None = None,
    legal_hold: bool | None = None,
    include_deleted: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    rid_uuid = parse_uuid_or_400(request_id, "requestId") if request_id else None
    if rid_uuid is not None:
        req_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, rid_uuid)
        doc_desc = build_document_resource(req_desc)
        await pdp.check(ctx, "document:file:download", doc_desc, anti_enumeration_404=True)
        if include_deleted:
            await pdp.check(ctx, "document:file:place_hold", doc_desc, anti_enumeration_404=True)
        scope_sql = "TRUE"
        scope_params: dict[str, Any] = {}
    else:
        scope = await pdp.query_scope(ctx, "document:file:download", "DOCUMENT")
        if include_deleted:
            await pdp.check(ctx, "document:file:place_hold", {"type": "CATALOG"})
        scope_sql = (
            "(owner_queue_id = ANY(CAST(:aq AS UUID[])) "
            "OR owner_team_id = ANY(CAST(:at AS UUID[])) "
            "OR owner_org_id = ANY(CAST(:ao AS UUID[])) "
            "OR requester_user_id = CAST(:uid AS UUID) "
            "OR uploaded_by_user_id = CAST(:uid AS UUID))"
        )
        scope_params = {
            "aq": scope["allowedQueueIds"],
            "at": scope["allowedTeamIds"],
            "ao": scope["allowedOrgIds"],
            "uid": ctx.user_id,
        }

    rows = (
        await session.execute(
            text(
                f"""
                SELECT * FROM documents
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND {scope_sql}
                  AND (CAST(:inc_del AS BOOLEAN) = TRUE OR deleted_at IS NULL)
                  AND (CAST(:rid AS UUID) IS NULL OR request_id = CAST(:rid AS UUID))
                  AND (CAST(:dt AS TEXT) IS NULL OR document_type = CAST(:dt AS TEXT))
                  AND (CAST(:ss AS TEXT) IS NULL OR scan_status = CAST(:ss AS TEXT))
                  AND (CAST(:vs AS TEXT) IS NULL OR verification_status = CAST(:vs AS TEXT))
                  AND (CAST(:lh AS BOOLEAN) IS NULL OR legal_hold = CAST(:lh AS BOOLEAN))
                ORDER BY created_at DESC
                LIMIT :lim OFFSET :off
                """
            ),
            {
                "tid": ctx.tenant_id,
                **scope_params,
                "inc_del": include_deleted,
                "rid": rid_uuid,
                "dt": document_type.upper() if document_type else None,
                "ss": scan_status.upper() if scan_status else None,
                "vs": verification_status.upper() if verification_status else None,
                "lh": legal_hold,
                "lim": limit,
                "off": offset,
            },
        )
    ).mappings().all()
    return {"items": [serialize_doc(r) for r in rows]}


async def get_document(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    doc = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:download", doc)
    return serialize_doc(doc)


async def get_document_versions(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    doc = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:download", doc)
    rows = (
        await session.execute(
            text(
                """
                SELECT * FROM documents
                WHERE tenant_id = CAST(:tid AS UUID) AND request_id = :rid
                  AND document_type = :dt AND deleted_at IS NULL
                ORDER BY version_number DESC, created_at DESC
                """
            ),
            {"tid": ctx.tenant_id, "rid": doc["request_id"], "dt": doc["document_type"]},
        )
    ).mappings().all()
    return {"items": [serialize_doc(r) for r in rows]}


async def create_upload_intent(session: AsyncSession, body: UploadIntentReq, ctx: AuthContext) -> dict[str, Any]:
    req_uuid = parse_uuid_or_400(body.requestId, "requestId")
    req_desc = await fetch_local_scope_descriptor(session, ctx.tenant_id, req_uuid)
    doc_desc = build_document_resource(req_desc)
    await pdp.check(ctx, "document:file:upload", doc_desc, anti_enumeration_404=True)
    return await insert_upload_intent_row(
        session,
        tenant_id=ctx.tenant_id,
        request_id=req_uuid,
        task_id=body.taskId,
        source_channel="INTERNAL_UI",
        upload_link_id=None,
        document_type=body.documentType,
        file_name=body.fileName,
        declared_content_type=body.contentType,
        size_bytes=body.sizeBytes,
        sha256_hex=body.sha256Hex,
        uploaded_by_user_id=ctx.user_id,
        supersedes_document_id=body.supersedesDocumentId,
        sensitivity_tier=body.sensitivityTier,
        barrier_tags=body.barrierTags,
        owner_org_id=req_desc.get("ownerOrgId"),
        owner_team_id=req_desc.get("ownerTeamId"),
        owner_queue_id=req_desc.get("ownerQueueId"),
        requester_user_id=req_desc.get("requesterUserId"),
        legal_entity_id=req_desc.get("legalEntityId"),
        parent_sensitivity_tier=req_desc.get("sensitivityTier"),
        parent_barrier_tags=req_desc.get("barrierTags"),
    )


async def complete_upload(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    existing = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:upload", existing)
    assert_completable_status(existing)
    await session.rollback()

    await run_prescan_or_raise(
        existing,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        source_channel="INTERNAL_UI",
        tenant_id=ctx.tenant_id,
    )

    row = (
        await session.execute(
            text(
                """
                UPDATE documents SET scan_status = 'PENDING_SCAN', quarantine_reason = NULL
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL
                  AND scan_status IN ('UPLOAD_INTENT', 'SCAN_FAILED')
                RETURNING *
                """
            ),
            {"id": str(existing["id"]), "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        latest = await fetch_active_document(session, document_id, ctx.tenant_id)
        assert_completable_status(latest)
        raise ProblemError(409, "ERR_INVALID_SCAN_TRANSITION", "Upload already finalized")
    await emit_document_event(
        session,
        event_type="document.file.upload_completed.v1",
        aggregate_type="document",
        aggregate_id=str(row["id"]),
        subject=f"request/{row['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        sensitivity=str(row["sensitivity_tier"] or "PUBLIC_INTERNAL"),
        barrier_tags=list(row["barrier_tags"] or []),
        data={
            "documentId": str(row["id"]),
            "requestId": str(row["request_id"]),
            "documentType": row["document_type"],
            "sourceChannel": row["source_channel"],
        },
    )
    await session.commit()
    schedule_av_scan(row, correlation_id=ctx.correlation_id, actor_user_id=ctx.user_id, tenant_id=ctx.tenant_id)
    return serialize_doc(row)


async def rescan_document(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    existing = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:upload", existing)
    if existing["scan_status"] not in ("SCAN_FAILED", "PENDING_SCAN"):
        raise ProblemError(
            409,
            "ERR_RESCAN_NOT_ALLOWED",
            "Rescan not allowed",
            f"Only SCAN_FAILED or PENDING_SCAN documents can be rescanned (current status: {existing['scan_status']}).",
        )
    row = (
        await session.execute(
            text(
                """
                UPDATE documents SET scan_status = 'PENDING_SCAN', quarantine_reason = NULL
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL
                  AND scan_status IN ('SCAN_FAILED', 'PENDING_SCAN')
                RETURNING *
                """
            ),
            {"id": str(existing["id"]), "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(409, "ERR_RESCAN_NOT_ALLOWED", "Document scan status changed concurrently")
    await session.commit()
    schedule_av_scan(row, correlation_id=ctx.correlation_id, actor_user_id=ctx.user_id, tenant_id=ctx.tenant_id)
    return serialize_doc(row)


async def generate_download_url(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    row = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:download", row)
    assert_document_clean(row, action="download")
    expires = datetime.now(timezone.utc) + timedelta(seconds=DOWNLOAD_URL_TTL_SECONDS)
    return {
        "downloadUrl": presign_get_url(row["object_key"], row["file_name"], expires_in=DOWNLOAD_URL_TTL_SECONDS),
        "expiresAt": expires.isoformat(),
    }


async def verify_document(
    session: AsyncSession, document_id: str, body: VerifyReq, ctx: AuthContext
) -> dict[str, Any]:
    row = await fetch_active_document(session, document_id, ctx.tenant_id)
    makers = [str(row["uploaded_by_user_id"])] if row["uploaded_by_user_id"] else []
    perm = "document:file:verify" if body.decision == "VERIFIED" else "document:file:reject"
    await _authorize_doc(session, ctx, perm, row, maker_user_ids=makers)
    if row["uploaded_by_user_id"] and str(row["uploaded_by_user_id"]) == ctx.user_id:
        raise ProblemError(403, "ERR_SOD_VIOLATION", "Uploader cannot verify or reject their own document")
    assert_document_clean(row, action="verify")
    if body.decision == "VERIFIED":
        dt_chk = (
            await session.execute(
                text(
                    "SELECT verification_checklist_json FROM document_types "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND code = :c"
                ),
                {"tid": ctx.tenant_id, "c": row["document_type"]},
            )
        ).scalar()
        required_keys = [
            str(item["checkKey"])
            for item in (dt_chk or [])
            if isinstance(item, dict) and item.get("checkKey")
        ]
        provided_map = {
            str(c.get("checkKey")): c.get("passed")
            for c in body.checklistResults
            if isinstance(c, dict) and c.get("checkKey") is not None
        }
        if any(c.get("passed") is not True for c in body.checklistResults):
            raise ProblemError(
                400,
                "ERR_CHECKLIST_INCOMPLETE",
                "Checklist incomplete",
                "All verification checklist items must strictly pass to mark VERIFIED.",
            )
        missing_keys = [k for k in required_keys if provided_map.get(k) is not True]
        if missing_keys:
            raise ProblemError(
                400,
                "ERR_CHECKLIST_INCOMPLETE",
                "Checklist incomplete",
                f"Missing or unverified checklist items: {', '.join(missing_keys)}.",
            )
    upd = (
        await session.execute(
            text(
                """
                UPDATE documents
                SET verification_status = :vs,
                    verification_checklist = CAST(:chk AS JSONB),
                    verified_by_user_id = :u,
                    verified_at = NOW(),
                    rejection_reason = :rr
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL
                  AND verification_status = 'PENDING' AND scan_status = 'CLEAN'
                RETURNING *
                """
            ),
            {
                "id": str(row["id"]),
                "tid": ctx.tenant_id,
                "vs": body.decision,
                "chk": json.dumps(body.checklistResults),
                "u": ctx.user_id,
                "rr": body.rejectionReason,
            },
        )
    ).mappings().first()
    if not upd:
        raise ProblemError(409, "ERR_DOCUMENT_STATE_CONFLICT", "Document is no longer pending verification or clean")
    evt = "document.file.verified.v1" if body.decision == "VERIFIED" else "document.file.rejected.v1"
    await emit_document_event(
        session,
        event_type=evt,
        aggregate_type="document",
        aggregate_id=str(row["id"]),
        subject=f"request/{row['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        sensitivity=str(upd["sensitivity_tier"] or "PUBLIC_INTERNAL"),
        barrier_tags=list(upd["barrier_tags"] or []),
        data={
            "documentId": str(row["id"]),
            "requestId": str(row["request_id"]),
            "taskId": str(row["task_id"]) if row["task_id"] else None,
            "documentType": row["document_type"],
            "verifiedByUserId": ctx.user_id,
            "rejectionReason": body.rejectionReason,
        },
    )
    await session.commit()
    return serialize_doc(upd)


async def update_document_metadata(
    session: AsyncSession, document_id: str, body: UpdateDocumentMetadataReq, ctx: AuthContext
) -> dict[str, Any]:
    row = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:place_hold", row)
    if body.sensitivityTier is not None:
        validate_sensitivity_tier(body.sensitivityTier)
    if (
        body.retentionUntil is not None
        and row["legal_hold"]
        and row["retention_until"] is not None
        and body.retentionUntil < row["retention_until"]
    ):
        raise ProblemError(
            423,
            "ERR_LEGAL_HOLD_ACTIVE",
            "Legal hold active",
            "Retention date cannot be shortened while a document is under Legal Hold.",
        )
    upd = (
        await session.execute(
            text(
                """
                UPDATE documents
                SET sensitivity_tier = COALESCE(CAST(:sens AS VARCHAR), sensitivity_tier),
                    barrier_tags = COALESCE(CAST(:tags AS TEXT[]), barrier_tags),
                    retention_until = COALESCE(CAST(:ret AS DATE), retention_until)
                WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL RETURNING *
                """
            ),
            {
                "id": str(row["id"]),
                "tid": ctx.tenant_id,
                "sens": body.sensitivityTier,
                "tags": body.barrierTags,
                "ret": body.retentionUntil,
            },
        )
    ).mappings().one()
    await emit_document_event(
        session,
        event_type="document.file.metadata_updated.v1",
        aggregate_type="document",
        aggregate_id=str(row["id"]),
        subject=f"request/{row['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        sensitivity=str(upd["sensitivity_tier"] or "PUBLIC_INTERNAL"),
        barrier_tags=list(upd["barrier_tags"] or []),
        data={
            "documentId": str(row["id"]),
            "requestId": str(row["request_id"]),
            "sensitivityTier": upd["sensitivity_tier"],
            "barrierTags": list(upd["barrier_tags"] or []),
            "retentionUntil": upd["retention_until"].isoformat() if upd["retention_until"] else None,
        },
    )
    await session.commit()
    return serialize_doc(upd)


async def set_legal_hold(
    session: AsyncSession, document_id: str, body: LegalHoldReq, ctx: AuthContext
) -> dict[str, Any]:
    existing = await fetch_active_document(session, document_id, ctx.tenant_id)
    perm = "document:file:place_hold" if body.legalHold else "document:file:release_hold"
    await _authorize_doc(session, ctx, perm, existing)
    row = (
        await session.execute(
            text(
                "UPDATE documents "
                "SET legal_hold = :lh, legal_hold_reason = :rsn, legal_hold_by_user_id = :u, legal_hold_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) AND deleted_at IS NULL RETURNING *"
            ),
            {"id": str(existing["id"]), "tid": ctx.tenant_id, "lh": body.legalHold, "rsn": body.reason, "u": ctx.user_id},
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_DOCUMENT_NOT_FOUND", "Document not found")
    await emit_document_event(
        session,
        event_type="document.file.legal_hold_updated.v1",
        aggregate_type="document",
        aggregate_id=str(row["id"]),
        subject=f"request/{row['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        sensitivity=str(row["sensitivity_tier"] or "PUBLIC_INTERNAL"),
        barrier_tags=list(row["barrier_tags"] or []),
        data={
            "documentId": str(row["id"]),
            "requestId": str(row["request_id"]),
            "legalHold": body.legalHold,
            "reason": body.reason,
        },
    )
    await session.commit()
    return serialize_doc(row)


async def delete_document(session: AsyncSession, document_id: str, ctx: AuthContext) -> dict[str, Any]:
    """Soft-delete an unverified, invalid, quarantined, or failed document (blocked on legal hold or VERIFIED)."""
    row = await fetch_active_document(session, document_id, ctx.tenant_id)
    await _authorize_doc(session, ctx, "document:file:upload", row)
    if row["legal_hold"]:
        raise ProblemError(423, "ERR_LEGAL_HOLD_ACTIVE", "Document cannot be removed while under Legal Hold")
    if row["verification_status"] == "VERIFIED":
        raise ProblemError(
            409,
            "ERR_DOCUMENT_VERIFIED",
            "Verified documents cannot be deleted; upload a superseding version instead",
        )
    deleted_id = (
        await session.execute(
            text(
                "UPDATE documents SET deleted_at = NOW() "
                "WHERE id = :id AND tenant_id = CAST(:tid AS UUID) "
                "AND deleted_at IS NULL AND legal_hold = FALSE AND verification_status <> 'VERIFIED' "
                "RETURNING id"
            ),
            {"id": str(row["id"]), "tid": ctx.tenant_id},
        )
    ).scalar()
    if not deleted_id:
        raise ProblemError(409, "ERR_DOCUMENT_STATE_CONFLICT", "Document cannot be deleted in its current state")
    await emit_document_event(
        session,
        event_type="document.file.deleted.v1",
        aggregate_type="document",
        aggregate_id=str(row["id"]),
        subject=f"request/{row['request_id']}",
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["version_number"]),
        sensitivity=str(row["sensitivity_tier"] or "PUBLIC_INTERNAL"),
        barrier_tags=list(row["barrier_tags"] or []),
        data={
            "documentId": str(row["id"]),
            "requestId": str(row["request_id"]),
            "documentType": row["document_type"],
            "fileName": row["file_name"],
            "scanStatus": row["scan_status"],
        },
    )
    cleanup_id = await enqueue_object_cleanup(
        session, tenant_id=ctx.tenant_id, object_key=row["object_key"], reason="SOFT_DELETED"
    )
    await session.commit()
    if await delete_object_safe(row["object_key"]):
        await mark_cleanup_done(session, tenant_id=ctx.tenant_id, cleanup_id=cleanup_id)
        await session.commit()
    return {"deleted": True, "documentId": str(row["id"])}
