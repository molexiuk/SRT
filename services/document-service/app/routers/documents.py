"""Routes for document lifecycle, versioning, governance, and verification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import LegalHoldReq, UpdateDocumentMetadataReq, UploadIntentReq, VerifyReq
from app.services import documents as svc

router = APIRouter(prefix="/v1/documents", tags=["documents"])


@router.get("")
async def list_documents(
    requestId: str | None = Query(default=None),
    documentType: str | None = Query(default=None),
    scanStatus: str | None = Query(default=None),
    verificationStatus: str | None = Query(default=None),
    legalHold: bool | None = Query(default=None),
    includeDeleted: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_documents(
            session,
            tenant_id=ctx.tenant_id,
            request_id=requestId,
            document_type=documentType,
            scan_status=scanStatus,
            verification_status=verificationStatus,
            legal_hold=legalHold,
            include_deleted=includeDeleted,
            limit=limit,
            offset=offset,
        )


@router.post("/upload-intent", status_code=201)
async def create_upload_intent(body: UploadIntentReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:upload", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_upload_intent(session, body, ctx)


@router.get("/{document_id}")
async def get_document(document_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_document(session, document_id, tenant_id=ctx.tenant_id)


@router.get("/{document_id}/versions")
async def get_document_versions(document_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_document_versions(session, document_id, tenant_id=ctx.tenant_id)


@router.patch("/{document_id}")
async def update_document_metadata(
    document_id: str, body: UpdateDocumentMetadataReq, ctx: AuthContext = Depends(require_auth)
):
    await pdp.check(ctx, "document:file:place_hold", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_document_metadata(session, document_id, body, ctx)


@router.post("/{document_id}/complete")
async def complete_upload(document_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:upload", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.complete_upload(session, document_id, ctx)


@router.post("/{document_id}/rescan")
async def rescan_document(document_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:upload", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.rescan_document(session, document_id, ctx)


@router.post("/{document_id}/download-url")
async def download_url(document_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:download", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.generate_download_url(session, document_id, tenant_id=ctx.tenant_id)


@router.post("/{document_id}/verify")
async def verify_document(document_id: str, body: VerifyReq, ctx: AuthContext = Depends(require_auth)):
    perm = "document:file:verify" if body.decision == "VERIFIED" else "document:file:reject"
    await pdp.check(ctx, perm, {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.verify_document(session, document_id, body, ctx)


@router.post("/{document_id}/legal-hold")
async def set_legal_hold(document_id: str, body: LegalHoldReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:place_hold", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.set_legal_hold(session, document_id, body, ctx)


@router.delete("/{document_id}")
async def delete_document(document_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:file:upload", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.delete_document(session, document_id, ctx)
