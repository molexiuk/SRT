"""RS256 JWKS JWT verification and canonical caller context for every microservice."""

from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from fastapi import Header, Request
from jwt.algorithms import RSAAlgorithm

from .errors import ProblemError
from .telemetry import set_telemetry_tenant

_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_JWKS_TTL_SECONDS = 300.0
DEFAULT_TENANT_ID = os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001")
GLOBAL_TEMPLATE_TENANT_ID = "00000000-0000-4000-9000-000000000000"


@dataclass
class AuthContext:
    user_id: str
    subject: str
    email: str
    name: str
    idp_groups: list[str] = field(default_factory=list)
    on_behalf_of_user_id: str | None = None
    correlation_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    raw_token: str = ""
    traceparent: str | None = None
    tenant_id: str = DEFAULT_TENANT_ID
    allowed_tenant_ids: list[str] = field(default_factory=lambda: [DEFAULT_TENANT_ID])
    is_service_principal: bool = False
    client_id: str | None = None


def _validate_uuid_str(val: str) -> str:
    try:
        return str(uuid.UUID(val.strip()))
    except (ValueError, AttributeError) as exc:
        raise ProblemError(400, "ERR_INVALID_TENANT_ID", "X-Tenant-Id must be a valid UUID") from exc


async def _fetch_jwks(jwks_url: str, force: bool = False) -> dict[str, Any]:
    now = time.monotonic()
    cached = _JWKS_CACHE.get(jwks_url)
    if not force and cached and now < cached[0]:
        return cached[1]
    async with httpx.AsyncClient(timeout=3.0) as client:
        resp = await client.get(jwks_url)
        resp.raise_for_status()
        jwks = resp.json()
    keys_by_kid = {k["kid"]: k for k in jwks.get("keys", []) if "kid" in k}
    _JWKS_CACHE[jwks_url] = (now + _JWKS_TTL_SECONDS, keys_by_kid)
    return keys_by_kid


async def verify_bearer_jwt(token: str) -> dict[str, Any]:
    jwks_url = os.getenv("OIDC_JWKS_URL", "http://identity-auth-service:8101/oauth/jwks.json")
    issuer = os.getenv("OIDC_ISSUER", "http://identity-auth-service:8101")
    audience = os.getenv("OIDC_AUDIENCE", "srt-platform")

    try:
        unverified_header = jwt.get_unverified_header(token)
        kid = unverified_header.get("kid")
    except jwt.PyJWTError as exc:
        raise ProblemError(401, "ERR_INVALID_TOKEN", "Invalid JWT header", str(exc)) from exc

    keys = await _fetch_jwks(jwks_url)
    jwk = keys.get(kid) if kid else None
    if not jwk:
        keys = await _fetch_jwks(jwks_url, force=True)
        jwk = keys.get(kid) if kid else None
    if not jwk:
        raise ProblemError(401, "ERR_UNKNOWN_SIGNING_KEY", "JWT signing key not found in JWKS")

    public_key = RSAAlgorithm.from_jwk(jwk)
    try:
        return jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience=audience,
            issuer=issuer,
            options={"require": ["sub", "exp", "iat", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise ProblemError(401, "ERR_TOKEN_REJECTED", "JWT verification failed", str(exc)) from exc


async def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
    x_act_as_delegator: str | None = Header(default=None),
    x_tenant_id: str | None = Header(default=None),
    traceparent: str | None = Header(default=None),
) -> AuthContext:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ProblemError(401, "ERR_MISSING_TOKEN", "Missing Bearer Authorization header")
    token = authorization.split(" ", 1)[1].strip()
    claims = await verify_bearer_jwt(token)
    corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))

    groups = list(claims.get("idp_groups", []))
    is_svc = claims.get("token_use") == "service"
    token_tenant_raw = claims.get("srt_tenant_id")
    if not token_tenant_raw:
        raise ProblemError(401, "ERR_MISSING_TENANT_CLAIM", "JWT missing required srt_tenant_id claim")
    token_tenant = _validate_uuid_str(str(token_tenant_raw))
    raw_allowed = claims.get("srt_tenant_ids")
    if isinstance(raw_allowed, list) and raw_allowed:
        allowed_tenants = [str(t) for t in raw_allowed if str(t) != "*"]
    else:
        allowed_tenants = [token_tenant]
    if not allowed_tenants:
        raise ProblemError(401, "ERR_MISSING_TENANT_CLAIM", "JWT has no valid tenant scope")

    if x_tenant_id and x_tenant_id.strip():
        resolved_tenant = _validate_uuid_str(x_tenant_id)
        if resolved_tenant not in allowed_tenants:
            raise ProblemError(
                403,
                "ERR_TENANT_ACCESS_DENIED",
                f"Caller is not authorized for tenant {resolved_tenant}",
            )
    else:
        resolved_tenant = token_tenant

    raw_user_id = claims.get("srt_user_id")
    if not raw_user_id:
        raise ProblemError(401, "ERR_MISSING_USER_CLAIM", "JWT missing required srt_user_id claim")
    try:
        user_id_str = str(uuid.UUID(str(raw_user_id).strip()))
    except (ValueError, AttributeError) as exc:
        raise ProblemError(401, "ERR_INVALID_USER_CLAIM", "JWT srt_user_id must be a valid UUID") from exc

    on_behalf_of: str | None = None
    if x_act_as_delegator and x_act_as_delegator.strip():
        try:
            on_behalf_of = str(uuid.UUID(x_act_as_delegator.strip()))
        except (ValueError, AttributeError) as exc:
            raise ProblemError(400, "ERR_INVALID_DELEGATOR", "X-Act-As-Delegator must be a valid UUID") from exc

    resolved_traceparent = traceparent or getattr(request.state, "traceparent", None)
    set_telemetry_tenant(resolved_tenant)

    return AuthContext(
        user_id=user_id_str,
        subject=claims["sub"],
        email=claims.get("email", ""),
        name=claims.get("name", ""),
        idp_groups=groups,
        on_behalf_of_user_id=on_behalf_of,
        correlation_id=corr_id,
        raw_token=token,
        traceparent=resolved_traceparent,
        tenant_id=resolved_tenant,
        allowed_tenant_ids=allowed_tenants,
        is_service_principal=is_svc,
        client_id=claims.get("client_id"),
    )
