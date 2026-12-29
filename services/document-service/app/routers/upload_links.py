"""Authenticated link management routes and public capability-token upload routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateUploadLinkReq, PublicUploadCompleteReq, PublicUploadIntentReq
from app.services import upload_links as svc

links_router = APIRouter(prefix="/v1/documents/upload-links", tags=["upload-links"])
public_router = APIRouter(prefix="/v1/public-upload", tags=["public-upload"])


@links_router.post("", status_code=201)
async def create_upload_link(body: CreateUploadLinkReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:upload_link:create", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_upload_link(session, body, ctx)


@links_router.get("")
async def list_upload_links(requestId: str = Query(...), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_upload_links(session, requestId, tenant_id=ctx.tenant_id)


@links_router.post("/{link_id}/revoke")
async def revoke_upload_link(link_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:upload_link:revoke", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.revoke_upload_link(session, link_id, tenant_id=ctx.tenant_id)


@public_router.get("/{token}")
async def inspect_public_upload_link(token: str):
    async with SessionLocal() as session:
        return await svc.inspect_public_upload_link(session, token)


@public_router.post("/{token}/intent", status_code=201)
async def public_upload_intent(token: str, body: PublicUploadIntentReq):
    async with SessionLocal() as session:
        return await svc.create_public_upload_intent(session, token, body)


@public_router.post("/{token}/complete")
async def public_upload_complete(token: str, body: PublicUploadCompleteReq):
    async with SessionLocal() as session:
        return await svc.complete_public_upload(session, token, body)
