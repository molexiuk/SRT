"""Org units and work queues directory routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.services import directory as svc

router = APIRouter(tags=["directory"])


@router.get("/v1/queues")
async def list_queues(
    search: str | None = Query(default=None),
    includeInactive: bool = Query(default=False),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_queues(session, search=search, include_inactive=includeInactive, tenant_id=ctx.tenant_id)


@router.get("/v1/org-units")
async def list_org_units(
    includeInactive: bool = Query(default=False),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_org_units(session, include_inactive=includeInactive, tenant_id=ctx.tenant_id)


@router.get("/v1/org-units/lookup")
async def lookup_org_units(
    nodeType: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_org_units(session, node_type=nodeType, q=q, limit=limit, tenant_id=ctx.tenant_id)


@router.get("/v1/roles/lookup")
async def lookup_roles(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_roles(session, q=q, limit=limit, tenant_id=ctx.tenant_id)


@router.get("/v1/users/lookup")
async def lookup_users(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_users(session, q=q, limit=limit, tenant_id=ctx.tenant_id)


@router.get("/v1/sensitivity-tiers/lookup")
async def lookup_sensitivity_tiers(
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    return svc.lookup_sensitivity_tiers(q=q, limit=limit)
