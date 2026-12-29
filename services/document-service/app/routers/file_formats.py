"""Routes for the canonical file format policy registry."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateFileFormatReq, UpdateFileFormatReq
from app.services import file_formats as svc

router = APIRouter(prefix="/v1/file-formats", tags=["file-formats"])


@router.get("")
async def list_file_formats(enabledOnly: bool = Query(default=True), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        items = await svc.load_file_formats(session, enabled_only=enabledOnly, tenant_id=ctx.tenant_id)
    return {"items": items}


@router.post("", status_code=201)
async def create_file_format(body: CreateFileFormatReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:type:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_file_format(session, body, ctx)


@router.patch("/{mime_type:path}")
async def update_file_format(mime_type: str, body: UpdateFileFormatReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:type:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_file_format(session, mime_type, body, ctx)
