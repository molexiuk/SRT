"""Routes for the canonical document types registry."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateDocumentTypeReq, UpdateDocumentTypeReq
from app.services import document_types as svc

router = APIRouter(prefix="/v1/document-types", tags=["document-types"])


@router.get("")
async def list_document_types(
    activeOnly: bool = Query(default=True),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_document_types(session, tenant_id=ctx.tenant_id, active_only=activeOnly, category=category, q=q)


@router.get("/lookup")
async def lookup_document_types(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_document_types(session, tenant_id=ctx.tenant_id, q=q, limit=limit)


@router.get("/{code}")
async def get_document_type(code: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_document_type(session, code, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_document_type(body: CreateDocumentTypeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:type:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_document_type(session, body, ctx)


@router.patch("/{code}")
async def update_document_type(code: str, body: UpdateDocumentTypeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "document:type:manage", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_document_type(session, code, body, ctx)
