"""OAuth2/OIDC grant handlers and dev persona login service."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from typing import Any

from srt_common.errors import ProblemError

from app.config import ACCESS_TOKEN_TTL_SECONDS, AUTH_CODE_TTL_SECONDS, ISSUER, REFRESH_TOKEN_TTL_SECONDS
from app.keys import decode_subject_token, mint_jwt, mint_service_jwt
from app.seed import PERSONAS_BY_ID, PERSONAS_BY_SUB

_AUTH_CODES: dict[str, dict[str, Any]] = {}
_REFRESH_TOKENS: dict[str, dict[str, Any]] = {}


def build_discovery_document() -> dict[str, Any]:
    return {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/oauth/authorize",
        "token_endpoint": f"{ISSUER}/oauth/token",
        "jwks_uri": f"{ISSUER}/oauth/jwks.json",
        "userinfo_endpoint": f"{ISSUER}/oauth/userinfo",
        "id_token_signing_alg_values_supported": ["RS256"],
        "grant_types_supported": [
            "authorization_code",
            "refresh_token",
            "urn:ietf:params:oauth:grant-type:token-exchange",
        ],
    }


def _issue_refresh_token(persona_id: str) -> str:
    rt = secrets.token_urlsafe(32)
    _REFRESH_TOKENS[rt] = {"persona_id": persona_id, "exp": time.time() + REFRESH_TOKEN_TTL_SECONDS}
    return rt


def create_authorization_redirect(
    *,
    response_type: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str,
    persona: str,
) -> str:
    if response_type != "code" or code_challenge_method != "S256":
        raise ProblemError(400, "ERR_UNSUPPORTED_RESPONSE", "Only response_type=code with PKCE S256 is supported")
    if persona not in PERSONAS_BY_ID:
        raise ProblemError(400, "ERR_UNKNOWN_PERSONA", "Unknown persona")
    code = secrets.token_urlsafe(32)
    _AUTH_CODES[code] = {
        "persona_id": persona,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": code_challenge,
        "exp": time.time() + AUTH_CODE_TTL_SECONDS,
    }
    sep = "&" if "?" in redirect_uri else "?"
    return f"{redirect_uri}{sep}code={code}&state={state}"


def exchange_token(
    *,
    grant_type: str,
    code: str | None = None,
    code_verifier: str | None = None,
    refresh_token: str | None = None,
    subject_token: str | None = None,
    client_id: str | None = None,
) -> dict[str, Any]:
    if grant_type == "authorization_code":
        entry = _AUTH_CODES.pop(code or "", None)
        if not entry or entry["exp"] < time.time():
            raise ProblemError(400, "ERR_INVALID_GRANT", "Authorization code expired or invalid")
        digest = hashlib.sha256((code_verifier or "").encode("ascii")).digest()
        computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        if not secrets.compare_digest(computed, entry["code_challenge"]):
            raise ProblemError(400, "ERR_PKCE_FAILED", "PKCE verification failed")
        persona = PERSONAS_BY_ID[entry["persona_id"]]
        access = mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS)
        return {
            "access_token": access,
            "id_token": access,
            "refresh_token": _issue_refresh_token(persona["persona_id"]),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "refresh_token":
        entry = _REFRESH_TOKENS.get(refresh_token or "")
        if not entry or entry["exp"] < time.time():
            raise ProblemError(400, "ERR_INVALID_REFRESH", "Refresh token expired or invalid")
        persona = PERSONAS_BY_ID[entry["persona_id"]]
        return {
            "access_token": mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "urn:ietf:params:oauth:grant-type:token-exchange":
        if not subject_token:
            raise ProblemError(400, "ERR_MISSING_SUBJECT_TOKEN", "subject_token is required")
        claims = decode_subject_token(subject_token)
        persona = PERSONAS_BY_SUB.get(claims["sub"])
        if not persona:
            raise ProblemError(400, "ERR_UNKNOWN_SUBJECT", "Subject not found")
        return {
            "access_token": mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS, act_sub="bff-web-obo"),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "client_credentials":
        return {
            "access_token": mint_service_jwt(
                ttl_seconds=ACCESS_TOKEN_TTL_SECONDS,
                client_id=client_id or "workflow-task-service",
            ),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    raise ProblemError(400, "ERR_UNSUPPORTED_GRANT", f"Unsupported grant_type: {grant_type}")


def login_dev_persona(persona_id: str) -> dict[str, Any]:
    persona = PERSONAS_BY_ID.get(persona_id)
    if not persona:
        raise ProblemError(404, "ERR_UNKNOWN_PERSONA", f"Unknown persona: {persona_id}")
    access = mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS)
    return {
        "access_token": access,
        "id_token": access,
        "refresh_token": _issue_refresh_token(persona["persona_id"]),
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        "persona": persona,
    }
