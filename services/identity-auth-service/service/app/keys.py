"""RS256 key generation, JWKS export, and JWT minting/verification helpers."""

from __future__ import annotations

import base64
import re
import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from srt_common.errors import ProblemError

from app.config import (
    ACCESS_TOKEN_TTL_SECONDS,
    AUDIENCE,
    DEFAULT_TENANT_ID,
    ISSUER,
    KEY_ID,
    MAX_SERVICE_TOKEN_TTL_SECONDS,
)

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUBLIC_KEY = _PRIVATE_KEY.public_key()
_PRIVATE_PEM = _PRIVATE_KEY.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.NoEncryption(),
)


def _b64uint(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def build_jwks() -> dict[str, Any]:
    nums = _PUBLIC_KEY.public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "kid": KEY_ID,
                "use": "sig",
                "alg": "RS256",
                "n": _b64uint(nums.n),
                "e": _b64uint(nums.e),
            }
        ]
    }


def mint_jwt(
    persona: dict[str, Any],
    *,
    ttl_seconds: int = ACCESS_TOKEN_TTL_SECONDS,
    act_claim: dict[str, Any] | None = None,
    client_id: str = "bff-web",
) -> str:
    now = int(time.time())
    tenant_id = str(persona["tenant_id"])
    allowed_tenants = [str(t) for t in persona["allowed_tenant_ids"]]
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": persona["subject"],
        "srt_user_id": persona["srt_user_id"],
        "srt_tenant_id": tenant_id,
        "srt_tenant_ids": allowed_tenants,
        "token_use": "user",
        "client_id": client_id,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + max(1, min(int(ttl_seconds), ACCESS_TOKEN_TTL_SECONDS)),
        "email": persona["email"],
        "name": persona["display_name"],
        "employee_id": persona["employee_id"],
        "idp_groups": persona["idp_groups"],
        "amr": ["pwd"],
    }
    if act_claim:
        claims["act"] = act_claim
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KEY_ID})


def mint_id_token(
    persona: dict[str, Any],
    *,
    client_id: str,
    nonce: str | None = None,
    ttl_seconds: int = ACCESS_TOKEN_TTL_SECONDS,
) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": ISSUER,
        "aud": client_id,
        "sub": persona["subject"],
        "srt_user_id": persona["srt_user_id"],
        "srt_tenant_id": str(persona["tenant_id"]),
        "token_use": "id",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + max(1, min(int(ttl_seconds), ACCESS_TOKEN_TTL_SECONDS)),
        "email": persona["email"],
        "name": persona["display_name"],
    }
    if nonce:
        claims["nonce"] = nonce
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KEY_ID})


def mint_service_jwt(
    *,
    client_id: str,
    allowed_tenant_ids: list[str],
    ttl_seconds: int = MAX_SERVICE_TOKEN_TTL_SECONDS,
) -> str:
    cid = (client_id or "").strip()
    if not _CLIENT_ID_RE.match(cid):
        raise ProblemError(400, "ERR_INVALID_CLIENT", "Invalid client_id format")
    if not allowed_tenant_ids or "*" in allowed_tenant_ids:
        raise ProblemError(403, "ERR_CLIENT_TENANT_SCOPE", "Service client must declare explicit tenant IDs")
    now = int(time.time())
    bounded_ttl = max(1, min(int(ttl_seconds), MAX_SERVICE_TOKEN_TTL_SECONDS))
    primary_tenant = allowed_tenant_ids[0] if allowed_tenant_ids else DEFAULT_TENANT_ID
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": f"svc_{cid.replace('-', '_').replace('.', '_')}",
        "srt_user_id": "00000000-0000-4000-8000-000000000105",
        "srt_tenant_id": primary_tenant,
        "srt_tenant_ids": [str(t) for t in allowed_tenant_ids],
        "token_use": "service",
        "client_id": cid,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + bounded_ttl,
        "email": f"{cid}@internal.srt",
        "name": cid,
        "idp_groups": ["SRT_INTERNAL_SERVICE"],
    }
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KEY_ID})


def decode_subject_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            _PUBLIC_KEY,
            algorithms=["RS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["sub", "exp", "iat", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise ProblemError(401, "ERR_INVALID_SUBJECT_TOKEN", "Invalid or expired subject_token") from exc
