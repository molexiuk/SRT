"""Customer, lookup, resolve, contact, crosswalk, and hydrate routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateContactCmd, CreateCustomerCmd, ExternalRefInput, PatchCustomerCmd
from app.services import customers as svc

router = APIRouter(prefix="/v1/customers", tags=["customers"])


@router.get("/lookup")
async def lookup_customers(
    q: str | None = Query(default=None),
    kind: str | None = Query(default=None, pattern="^(INSTITUTION|INDIVIDUAL)$"),
    limit: int = Query(default=20, ge=1, le=50),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_customers(session, tenant_id=ctx.tenant_id, q=q, kind=kind, limit=limit)


@router.get("/resolve")
async def resolve_external_ref(
    masterSystem: str = Query(...),
    externalId: str = Query(...),
    ctx: AuthContext = Depends(require_auth),
):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.resolve_external_ref(session, tenant_id=ctx.tenant_id, master_system=masterSystem, external_id=externalId)


@router.get("")
async def list_customers(
    q: str | None = Query(default=None),
    kind: str | None = Query(default=None, pattern="^(INSTITUTION|INDIVIDUAL)$"),
    tier: str | None = Query(default=None),
    kycStatus: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_customers(session, tenant_id=ctx.tenant_id, q=q, kind=kind, tier=tier, kyc_status=kycStatus, active=active, limit=limit)


@router.get("/{customer_id_or_code}")
async def get_customer(customer_id_or_code: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_customer(session, customer_id_or_code, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_customer(body: CreateCustomerCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_customer(session, body, ctx)


@router.patch("/{customer_id}")
async def patch_customer(customer_id: str, body: PatchCustomerCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.patch_customer(session, customer_id, body, ctx)


@router.post("/{customer_id}/contacts", status_code=201)
async def add_contact(customer_id: str, body: CreateContactCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.add_contact(session, customer_id, body, ctx)


@router.post("/{customer_id}/external-refs", status_code=201)
async def link_customer_external_ref(customer_id: str, body: ExternalRefInput, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.link_customer_external_ref(session, customer_id, body, ctx)


@router.post("/{customer_id}/hydrate")
async def hydrate_customer(customer_id: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.hydrate_customer(session, customer_id, tenant_id=ctx.tenant_id)
