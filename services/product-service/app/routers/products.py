"""Asset class and product taxonomy routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import CreateProductCmd, PatchProductCmd
from app.services import products as svc

router = APIRouter(tags=["products"])


@router.get("/v1/asset-classes")
async def list_asset_classes(ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "product:record:read", {"type": "PRODUCT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_asset_classes(session, tenant_id=ctx.tenant_id)


@router.get("/v1/products/lookup")
async def lookup_products(
    q: str | None = Query(default=None),
    assetClass: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.lookup_products(session, tenant_id=ctx.tenant_id, q=q, asset_class=assetClass, limit=limit)


@router.get("/v1/products")
async def list_products(
    q: str | None = Query(default=None),
    assetClass: str | None = Query(default=None),
    requestTypeCode: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    await pdp.check(ctx, "product:record:read", {"type": "PRODUCT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_products(
            session, tenant_id=ctx.tenant_id, q=q, asset_class=assetClass, request_type_code=requestTypeCode, active=active, limit=limit
        )


@router.get("/v1/products/{product_id_or_code}")
async def get_product(product_id_or_code: str, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "product:record:read", {"type": "PRODUCT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_product(session, product_id_or_code, tenant_id=ctx.tenant_id)


@router.post("/v1/products", status_code=201)
async def create_product(body: CreateProductCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "product:record:write", {"type": "PRODUCT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_product(session, body, ctx)


@router.patch("/v1/products/{product_id}")
async def patch_product(product_id: str, body: PatchProductCmd, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "product:record:write", {"type": "PRODUCT"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.patch_product(session, product_id, body, ctx)
