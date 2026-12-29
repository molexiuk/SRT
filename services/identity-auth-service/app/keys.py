"""RS256 key generation, JWKS export, and JWT minting/verification helpers."""

from __future__ import annotations

import base64
import time
import uuid
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config import ACCESS_TOKEN_TTL_SECONDS, AUDIENCE, DEFAULT_TENANT_ID, ISSUER, KEY_ID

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
    ttl_seconds: int = ACCESS_TOKEN_TTL_SECONDS,
    act_sub: str = "bff-web",
    client_id: str = "srt-web-bff",
) -> str:
    now = int(time.time())
    tenant_id = persona.get("tenant_id", DEFAULT_TENANT_ID)
    allowed_tenants = persona.get("allowed_tenant_ids", [tenant_id])
    claims = {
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
        "exp": now + min(ttl_seconds, ACCESS_TOKEN_TTL_SECONDS),
        "email": persona["email"],
        "name": persona["display_name"],
        "employee_id": persona["employee_id"],
        "idp_groups": persona["idp_groups"],
        "amr": ["pwd"],
        "act": {"sub": act_sub},
    }
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KEY_ID})


def mint_service_jwt(
    ttl_seconds: int = ACCESS_TOKEN_TTL_SECONDS,
    client_id: str = "workflow-task-service",
) -> str:
    now = int(time.time())
    cid = (client_id or "workflow-task-service").strip()
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": f"svc_{cid.replace('-', '_')}",
        "srt_user_id": "00000000-0000-4000-8000-000000000105",
        "srt_tenant_id": DEFAULT_TENANT_ID,
        "srt_tenant_ids": ["*"],
        "token_use": "service",
        "client_id": cid,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + ttl_seconds,
        "email": f"{cid}@internal.srt",
        "name": cid,
        "idp_groups": ["SRT_INTERNAL_SERVICE"],
    }
    return jwt.encode(claims, _PRIVATE_PEM, algorithm="RS256", headers={"kid": KEY_ID})


def decode_subject_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, _PUBLIC_KEY, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER)
