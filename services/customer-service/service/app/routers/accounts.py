"""Customer account lookup, CRUD, and crosswalk routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateAccountCmd, ExternalRefInput, PatchAccountCmd
from app.services import accounts as svc

router = APIRouter(prefix="/v1/accounts", tags=["accounts"])


@router.get("/lookup")
async def lookup_accounts(
    q: str | None = Query(default=None),
    customerCode: str | None = Query(default=None),
    accountType: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_accounts(session, tenant_id=ctx.tenant_id, q=q, customer_code=customerCode, account_type=accountType, limit=limit)


@router.get("")
async def list_accounts(
    q: str | None = Query(default=None),
    customerId: str | None = Query(default=None),
    customerCode: str | None = Query(default=None),
    accountType: str | None = Query(default=None),
    status: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_accounts(
            session,
            tenant_id=ctx.tenant_id,
            q=q,
            customer_id=customerId,
            customer_code=customerCode,
            account_type=accountType,
            status=status,
            active=active,
            limit=limit,
        )


@router.get("/{account_id_or_code}")
async def get_account(account_id_or_code: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:read", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_account(session, account_id_or_code, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_account(body: CreateAccountCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_account(session, body, ctx)


@router.patch("/{account_id}")
async def patch_account(account_id: str, body: PatchAccountCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.patch_account(session, account_id, body, ctx)


@router.post("/{account_id}/external-refs", status_code=201)
async def link_account_external_ref(account_id: str, body: ExternalRefInput, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "customer:record:write", {"type": "CUSTOMER"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.link_account_external_ref(session, account_id, body, ctx)
