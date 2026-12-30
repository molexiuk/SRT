"""Federated domain lookup aggregator with static fallback."""

from __future__ import annotations

from typing import Any

from srt_common.auth import AuthContext
from srt_common.rls import tenant_session

from app.clients import build_upstream_lookup_map, proxy_lookup
from app.db import SessionLocal
from app.seed import FALLBACK_LOOKUPS
from app.services import calendars as calendars_svc


async def resolve_lookup(
    ctx: AuthContext,
    *,
    source_key: str,
    q: str | None = None,
    customer_code: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    if source_key == "business_calendars":
        async with tenant_session(SessionLocal, ctx.tenant_id) as session:
            return await calendars_svc.lookup_calendars(session, tenant_id=ctx.tenant_id, q=q, limit=limit)
    upstream = build_upstream_lookup_map(customer_code).get(source_key)
    if upstream:
        url, extra_params = upstream
        params: dict[str, Any] = {"limit": limit, **extra_params}
        if q:
            params["q"] = q
        proxied = await proxy_lookup(ctx, url=url, params=params)
        if proxied is not None:
            return proxied
    items = FALLBACK_LOOKUPS.get(source_key, [])
    if q:
        ql = q.lower()
        items = [i for i in items if ql in i["label"].lower() or ql in i["value"].lower()]
    return {"items": items[:limit]}
