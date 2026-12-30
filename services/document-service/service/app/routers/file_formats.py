"""Routes for the canonical file format policy registry."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.errors import ProblemError
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateFileFormatReq, UpdateFileFormatReq
from app.services import file_formats as svc

_MIME_RE = re.compile(r"^[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+$", re.IGNORECASE)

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


@router.patch("")
async def update_file_format(
    body: UpdateFileFormatReq,
    mimeType: str = Query(..., min_length=3, max_length=128),
    ctx: AuthContext = Depends(require_auth),
):
    if not _MIME_RE.fullmatch(mimeType):
        raise ProblemError(400, "ERR_INVALID_MIME", "Invalid mimeType")
    await pdp.check(ctx, "document:type:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_file_format(session, mimeType, body, ctx)
