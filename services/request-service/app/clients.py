"""HTTP adapters to catalog-config-service and customer-service."""

from __future__ import annotations

from typing import Any

import httpx

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError
from srt_common.telemetry import get_current_traceparent, new_child_traceparent

from app.config import CATALOG_URL, CUSTOMER_URL


def _auth_headers(ctx: AuthContext) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ctx.raw_token}",
        "X-Correlation-Id": ctx.correlation_id,
        "X-Tenant-Id": ctx.tenant_id,
        "traceparent": new_child_traceparent(ctx.traceparent or get_current_traceparent()),
    }


async def validate_and_route_via_catalog(
    ctx: AuthContext,
    *,
    request_type_code: str,
    form_schema_version_id: str,
    legal_entity_id: str,
    priority: str,
    payload: dict[str, Any],
    submit: bool,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    headers = _auth_headers(ctx)
    async with httpx.AsyncClient(timeout=5.0) as client:
        rtype_resp = await client.get(f"{CATALOG_URL}/v1/request-types/{request_type_code}", headers=headers)
        if rtype_resp.status_code != 200:
            raise ProblemError(400, "ERR_UNKNOWN_REQUEST_TYPE", f"Unknown request type {request_type_code}")
        rtype = rtype_resp.json()

        val_resp = await client.post(
            f"{CATALOG_URL}/v1/form-schemas/{form_schema_version_id}/validate",
            json={"payload": payload, "mode": "SUBMIT" if submit else "DRAFT"},
            headers=headers,
        )
        if val_resp.status_code != 200:
            raise ProblemError(400, "ERR_SCHEMA_VALIDATION_FAILED", "Form schema lookup failed")
        validation = val_resp.json()
        if not validation.get("valid"):
            raise ProblemError(
                400, "ERR_FORM_INVALID", "Dynamic form validation failed", errors=validation.get("errors", [])
            )

        route_resp = await client.post(
            f"{CATALOG_URL}/v1/routing/evaluate",
            json={
                "requestTypeCode": request_type_code,
                "legalEntityId": legal_entity_id,
                "priority": priority,
                "promotedColumns": validation["promotedColumns"],
                "payload": payload,
            },
            headers=headers,
        )
        if route_resp.status_code != 200:
            raise ProblemError(502, "ERR_ROUTING_FAILED", "Routing evaluation failed")
        route = route_resp.json()
    return rtype, validation, route


async def resolve_customer_account(
    ctx: AuthContext, *, account_code: str, counterparty_id: str | None
) -> str | None:
    """Validate accountCode against customer-service and return resolved owner customerCode."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        acct_resp = await client.get(f"{CUSTOMER_URL}/v1/accounts/{account_code}", headers=_auth_headers(ctx))
    if acct_resp.status_code == 404:
        raise ProblemError(400, "ERR_ACCOUNT_NOT_FOUND", f"Account {account_code} was not found in customer-service.")
    if acct_resp.status_code != 200:
        raise ProblemError(502, "ERR_ACCOUNT_VALIDATION_FAILED", f"Account lookup failed (HTTP {acct_resp.status_code}).")
    acct_data = acct_resp.json()
    if not acct_data.get("active", True):
        raise ProblemError(400, "ERR_ACCOUNT_INACTIVE", f"Account {account_code} is inactive.")
    owner_code = (acct_data.get("ownerCustomer") or {}).get("customerCode")
    if counterparty_id and owner_code and owner_code != counterparty_id:
        raise ProblemError(
            400,
            "ERR_ACCOUNT_CUSTOMER_MISMATCH",
            f"Account {account_code} belongs to {owner_code}, not {counterparty_id}.",
        )
    return owner_code
