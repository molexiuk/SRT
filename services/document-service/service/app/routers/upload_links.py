"""Authenticated link management routes and public capability-token upload routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.errors import ProblemError
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.schemas import CreateUploadLinkReq, PublicUploadCompleteReq, PublicUploadIntentReq
from app.services import upload_links as svc

links_router = APIRouter(prefix="/v1/documents/upload-links", tags=["upload-links"])
public_router = APIRouter(prefix="/v1/public-upload", tags=["public-upload"])


def _require_upload_token(x_upload_token: str | None) -> str:
    if not x_upload_token or not (16 <= len(x_upload_token) <= 128):
        raise ProblemError(400, "ERR_UPLOAD_TOKEN_REQUIRED", "Missing or invalid X-Upload-Token header")
    return x_upload_token


@links_router.post("", status_code=201)
async def create_upload_link(body: CreateUploadLinkReq, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_upload_link(session, body, ctx)


@links_router.get("")
async def list_upload_links(requestId: str = Query(...), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_upload_links(session, requestId, ctx)


@links_router.post("/{link_id}/revoke")
async def revoke_upload_link(link_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.revoke_upload_link(session, link_id, ctx)


@public_router.get("")
async def inspect_public_upload_link(x_upload_token: str = Header(..., alias="X-Upload-Token")):
    token = _require_upload_token(x_upload_token)
    async with SessionLocal() as session:
        return await svc.inspect_public_upload_link(session, token)


@public_router.post("/intent", status_code=201)
async def public_upload_intent(
    body: PublicUploadIntentReq,
    x_upload_token: str = Header(..., alias="X-Upload-Token"),
):
    token = _require_upload_token(x_upload_token)
    async with SessionLocal() as session:
        return await svc.create_public_upload_intent(session, token, body)


@public_router.post("/complete")
async def public_upload_complete(
    body: PublicUploadCompleteReq,
    x_upload_token: str = Header(..., alias="X-Upload-Token"),
):
    token = _require_upload_token(x_upload_token)
    async with SessionLocal() as session:
        return await svc.complete_public_upload(session, token, body)
