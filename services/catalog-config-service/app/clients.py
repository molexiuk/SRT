"""HTTP adapters for queue validation and federated domain lookups."""

from __future__ import annotations

from typing import Any

import httpx

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError
from srt_common.telemetry import get_current_traceparent, new_child_traceparent

from app.config import CUSTOMER_URL, DOCUMENT_URL, PDP_URL, PRODUCT_URL, REQUEST_URL


def _auth_headers(ctx: AuthContext) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ctx.raw_token}",
        "X-Correlation-Id": ctx.correlation_id,
        "X-Tenant-Id": ctx.tenant_id,
        "traceparent": new_child_traceparent(ctx.traceparent or get_current_traceparent()),
    }


async def fetch_queues_map(ctx: AuthContext) -> dict[str, dict[str, Any]]:
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{PDP_URL}/v1/queues", headers=_auth_headers(ctx))
    except httpx.HTTPError as exc:
        raise ProblemError(
            503, "ERR_PDP_UNAVAILABLE", "Unable to validate queues against org-entitlement-service", str(exc)
        ) from exc
    if resp.status_code != 200:
        raise ProblemError(503, "ERR_PDP_ERROR", f"Queue lookup failed (HTTP {resp.status_code})")
    return {q["id"]: q for q in resp.json().get("items", [])}


def build_upstream_lookup_map(customer_code: str | None) -> dict[str, tuple[str, dict[str, Any]]]:
    return {
        "counterparties": (f"{CUSTOMER_URL}/v1/customers/lookup", {"kind": "INSTITUTION"}),
        "customers": (f"{CUSTOMER_URL}/v1/customers/lookup", {}),
        "individuals": (f"{CUSTOMER_URL}/v1/customers/lookup", {"kind": "INDIVIDUAL"}),
        "accounts": (f"{CUSTOMER_URL}/v1/accounts/lookup", {"customerCode": customer_code} if customer_code else {}),
        "products": (f"{PRODUCT_URL}/v1/products/lookup", {}),
        "document_types": (f"{DOCUMENT_URL}/v1/document-types/lookup", {}),
        "legal_entities": (f"{PDP_URL}/v1/org-units/lookup", {"nodeType": "LEGAL_ENTITY"}),
        "roles": (f"{PDP_URL}/v1/roles/lookup", {}),
        "users": (f"{PDP_URL}/v1/users/lookup", {}),
        "sensitivity_tiers": (f"{PDP_URL}/v1/sensitivity-tiers/lookup", {}),
        "reassignment_reason_codes": (f"{REQUEST_URL}/v1/reassignment-reason-codes/lookup", {}),
    }


async def proxy_lookup(
    ctx: AuthContext, *, url: str, params: dict[str, Any]
) -> dict[str, Any] | None:
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(url, params=params, headers=_auth_headers(ctx))
        if resp.status_code == 200:
            return resp.json()
    except httpx.HTTPError:
        return None
    return None
