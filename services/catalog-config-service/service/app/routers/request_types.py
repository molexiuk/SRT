"""Request types routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import ActivateVersionReq, CreateRequestTypeReq, UpdateRequestTypeReq
from app.services import request_types as svc

router = APIRouter(prefix="/v1/request-types", tags=["request-types"])


@router.get("")
async def list_request_types(
    assetClass: str | None = Query(default=None),
    activeOnly: bool = Query(default=True),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_request_types(session, tenant_id=ctx.tenant_id, asset_class=assetClass, active_only=activeOnly)


@router.post("", status_code=201)
async def create_request_type(body: CreateRequestTypeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_request_type(session, body, ctx)


@router.patch("/{code}")
async def update_request_type(code: str, body: UpdateRequestTypeReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_request_type(session, code, body, ctx)


@router.post("/{code}/activate-version")
async def activate_request_type_version(code: str, body: ActivateVersionReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.activate_version(session, code, body, ctx)


@router.get("/{code}")
async def get_request_type(code: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_request_type(session, code, tenant_id=ctx.tenant_id)
