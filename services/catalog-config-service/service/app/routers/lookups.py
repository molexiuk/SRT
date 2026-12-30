"""Federated lookup proxy route."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth

from app.services import lookups as svc

router = APIRouter(prefix="/v1/lookups", tags=["lookups"])


@router.get("/{source_key}")
async def lookup_source(
    source_key: str,
    q: str | None = Query(default=None),
    customerCode: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    ctx: AuthContext = Depends(require_auth),
):
    return await svc.resolve_lookup(ctx, source_key=source_key, q=q, customer_code=customerCode, limit=limit)
