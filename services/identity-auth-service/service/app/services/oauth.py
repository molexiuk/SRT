"""Persistent OAuth2/OIDC grant handlers, client authentication, and refresh rotation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.errors import ProblemError

from app.config import (
    ACCESS_TOKEN_TTL_SECONDS,
    AUTH_CODE_TTL_SECONDS,
    ISSUER,
    REFRESH_TOKEN_TTL_SECONDS,
    REGISTERED_CLIENTS,
)
from app.keys import decode_subject_token, mint_id_token, mint_jwt, mint_service_jwt
from app.seed import PERSONAS_BY_ID, PERSONAS_BY_SUB


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_discovery_document() -> dict[str, Any]:
    return {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/oauth/authorize",
        "token_endpoint": f"{ISSUER}/oauth/token",
        "revocation_endpoint": f"{ISSUER}/oauth/revoke",
        "jwks_uri": f"{ISSUER}/oauth/jwks.json",
        "userinfo_endpoint": f"{ISSUER}/oauth/userinfo",
        "id_token_signing_alg_values_supported": ["RS256"],
        "grant_types_supported": [
            "authorization_code",
            "refresh_token",
            "client_credentials",
            "urn:ietf:params:oauth:grant-type:token-exchange",
        ],
    }


def authenticate_client(
    *,
    authorization_header: str | None,
    form_client_id: str | None,
    form_client_secret: str | None,
    required_grant: str | None = None,
) -> tuple[str, dict[str, Any]]:
    client_id = form_client_id
    client_secret = form_client_secret
    if authorization_header and authorization_header.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(authorization_header.split(" ", 1)[1].strip(), validate=True).decode("utf-8")
            basic_id, sep, basic_secret = decoded.partition(":")
            if not sep:
                raise ValueError("Missing colon in Basic credentials")
            client_id, client_secret = basic_id, basic_secret
        except Exception as exc:
            raise ProblemError(401, "ERR_INVALID_CLIENT", "Invalid HTTP Basic client credentials") from exc

    if not client_id or not client_secret:
        raise ProblemError(401, "ERR_INVALID_CLIENT", "Confidential client credentials required")
    client = REGISTERED_CLIENTS.get(client_id)
    if not client:
        raise ProblemError(401, "ERR_INVALID_CLIENT", "Unknown or invalid OAuth client")
    provided_hash = _hash_token(client_secret)
    if not hmac.compare_digest(provided_hash, client["secret_sha256"]):
        raise ProblemError(401, "ERR_INVALID_CLIENT", "Invalid client credentials")
    if required_grant and required_grant not in client["grant_types"]:
        raise ProblemError(403, "ERR_UNAUTHORIZED_CLIENT", f"Client is not permitted for grant {required_grant}")
    return client_id, client


async def _issue_refresh_token(
    session: AsyncSession,
    *,
    persona_id: str,
    client_id: str,
    family_id: str | None = None,
) -> tuple[str, str]:
    raw = secrets.token_urlsafe(32)
    h = _hash_token(raw)
    fam = family_id or str(uuid.uuid4())
    exp = datetime.now(timezone.utc) + timedelta(seconds=REFRESH_TOKEN_TTL_SECONDS)
    await session.execute(
        text(
            """
            INSERT INTO oauth_refresh_tokens (token_hash, family_id, persona_id, client_id, expires_at)
            VALUES (:h, CAST(:fam AS UUID), :pid, :cid, :exp)
            """
        ),
        {"h": h, "fam": fam, "pid": persona_id, "cid": client_id, "exp": exp},
    )
    return raw, h


async def create_authorization_redirect(
    session: AsyncSession,
    *,
    response_type: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    code_challenge_method: str,
    persona: str,
    nonce: str | None = None,
) -> str:
    if response_type != "code" or code_challenge_method != "S256":
        raise ProblemError(400, "ERR_UNSUPPORTED_RESPONSE", "Only response_type=code with PKCE S256 is supported")
    client = REGISTERED_CLIENTS.get(client_id)
    if not client or "authorization_code" not in client["grant_types"]:
        raise ProblemError(400, "ERR_INVALID_CLIENT", "Unknown or unauthorized client_id")
    if redirect_uri not in client["redirect_uris"]:
        raise ProblemError(400, "ERR_INVALID_REDIRECT_URI", "redirect_uri is not registered for this client")
    if persona not in PERSONAS_BY_ID:
        raise ProblemError(400, "ERR_UNKNOWN_PERSONA", "Unknown persona")

    code = secrets.token_urlsafe(32)
    exp = datetime.now(timezone.utc) + timedelta(seconds=AUTH_CODE_TTL_SECONDS)
    await session.execute(
        text(
            """
            INSERT INTO oauth_auth_codes (
                code_hash, persona_id, client_id, redirect_uri, code_challenge, nonce, expires_at
            ) VALUES (:ch, :pid, :cid, :ruri, :cc, :nonce, :exp)
            """
        ),
        {
            "ch": _hash_token(code),
            "pid": persona,
            "cid": client_id,
            "ruri": redirect_uri,
            "cc": code_challenge,
            "nonce": nonce,
            "exp": exp,
        },
    )
    await session.commit()
    parsed = urlparse(redirect_uri)
    qs = urlencode({"code": code, "state": state})
    new_query = f"{parsed.query}&{qs}" if parsed.query else qs
    return urlunparse(parsed._replace(query=new_query))


async def exchange_token(
    session: AsyncSession,
    *,
    grant_type: str,
    authorization_header: str | None = None,
    code: str | None = None,
    code_verifier: str | None = None,
    redirect_uri: str | None = None,
    refresh_token: str | None = None,
    subject_token: str | None = None,
    subject_token_type: str | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> dict[str, Any]:
    if grant_type == "authorization_code":
        auth_cid, _ = authenticate_client(
            authorization_header=authorization_header,
            form_client_id=client_id,
            form_client_secret=client_secret,
            required_grant="authorization_code",
        )
        if not code:
            raise ProblemError(400, "ERR_INVALID_GRANT", "Missing authorization code")
        row = (
            await session.execute(
                text(
                    """
                    UPDATE oauth_auth_codes
                    SET used_at = NOW()
                    WHERE code_hash = :ch AND used_at IS NULL AND expires_at > NOW()
                    RETURNING persona_id, client_id, redirect_uri, code_challenge, nonce
                    """
                ),
                {"ch": _hash_token(code)},
            )
        ).mappings().first()
        await session.commit()
        if not row or row["client_id"] != auth_cid:
            raise ProblemError(400, "ERR_INVALID_GRANT", "Authorization code expired, reused, or invalid")
        if not redirect_uri or row["redirect_uri"] != redirect_uri:
            raise ProblemError(400, "ERR_INVALID_REDIRECT_URI", "redirect_uri does not match authorization request")
        try:
            digest = hashlib.sha256((code_verifier or "").encode("ascii")).digest()
        except UnicodeEncodeError as exc:
            raise ProblemError(400, "ERR_PKCE_FAILED", "code_verifier must contain ASCII characters only") from exc
        computed = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        if not secrets.compare_digest(computed, row["code_challenge"]):
            raise ProblemError(400, "ERR_PKCE_FAILED", "PKCE verification failed")

        persona = PERSONAS_BY_ID[row["persona_id"]]
        access = mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS, client_id=auth_cid, act_claim={"sub": auth_cid})
        id_tok = mint_id_token(persona, client_id=auth_cid, nonce=row["nonce"], ttl_seconds=ACCESS_TOKEN_TTL_SECONDS)
        rt_raw, _ = await _issue_refresh_token(session, persona_id=persona["persona_id"], client_id=auth_cid)
        await session.commit()
        return {
            "access_token": access,
            "id_token": id_tok,
            "refresh_token": rt_raw,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "refresh_token":
        auth_cid, _ = authenticate_client(
            authorization_header=authorization_header,
            form_client_id=client_id,
            form_client_secret=client_secret,
            required_grant="refresh_token",
        )
        if not refresh_token:
            raise ProblemError(400, "ERR_INVALID_REFRESH", "Missing refresh_token")
        tok_hash = _hash_token(refresh_token)
        row = (
            await session.execute(
                text(
                    "SELECT token_hash, family_id, persona_id, client_id, expires_at, revoked_at, replaced_by_hash "
                    "FROM oauth_refresh_tokens WHERE token_hash = :h FOR UPDATE"
                ),
                {"h": tok_hash},
            )
        ).mappings().first()
        if not row or row["client_id"] != auth_cid:
            raise ProblemError(400, "ERR_INVALID_REFRESH", "Refresh token invalid")
        if row["revoked_at"] is not None or row["replaced_by_hash"] is not None:
            # Refresh-token reuse detected: revoke the entire family immediately.
            await session.execute(
                text("UPDATE oauth_refresh_tokens SET revoked_at = NOW() WHERE family_id = :fam AND revoked_at IS NULL"),
                {"fam": row["family_id"]},
            )
            await session.commit()
            raise ProblemError(401, "ERR_REFRESH_REUSE", "Refresh token reuse detected; session family revoked")
        if row["expires_at"] <= datetime.now(timezone.utc):
            raise ProblemError(400, "ERR_INVALID_REFRESH", "Refresh token expired")

        persona = PERSONAS_BY_ID[row["persona_id"]]
        new_rt_raw, new_rt_hash = await _issue_refresh_token(
            session, persona_id=persona["persona_id"], client_id=auth_cid, family_id=str(row["family_id"])
        )
        await session.execute(
            text(
                "UPDATE oauth_refresh_tokens SET revoked_at = NOW(), replaced_by_hash = :next_h WHERE token_hash = :h"
            ),
            {"h": tok_hash, "next_h": new_rt_hash},
        )
        await session.commit()
        return {
            "access_token": mint_jwt(
                persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS, client_id=auth_cid, act_claim={"sub": auth_cid}
            ),
            "refresh_token": new_rt_raw,
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "urn:ietf:params:oauth:grant-type:token-exchange":
        auth_cid, _ = authenticate_client(
            authorization_header=authorization_header,
            form_client_id=client_id,
            form_client_secret=client_secret,
            required_grant="urn:ietf:params:oauth:grant-type:token-exchange",
        )
        if not subject_token:
            raise ProblemError(400, "ERR_MISSING_SUBJECT_TOKEN", "subject_token is required")
        if subject_token_type and subject_token_type != "urn:ietf:params:oauth:token-type:access_token":
            raise ProblemError(400, "ERR_INVALID_TOKEN_TYPE", "Unsupported subject_token_type")
        claims = decode_subject_token(subject_token)
        if claims.get("token_use") != "user":
            raise ProblemError(400, "ERR_INVALID_SUBJECT_TOKEN", "subject_token must be a user access token")
        persona = PERSONAS_BY_SUB.get(claims["sub"])
        if not persona:
            raise ProblemError(400, "ERR_UNKNOWN_SUBJECT", "Subject not found")
        act_claim: dict[str, Any] = {"sub": auth_cid}
        if isinstance(claims.get("act"), dict):
            act_claim["act"] = claims["act"]
        return {
            "access_token": mint_jwt(
                persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS, client_id=auth_cid, act_claim=act_claim
            ),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    if grant_type == "client_credentials":
        auth_cid, client = authenticate_client(
            authorization_header=authorization_header,
            form_client_id=client_id,
            form_client_secret=client_secret,
            required_grant="client_credentials",
        )
        return {
            "access_token": mint_service_jwt(
                client_id=auth_cid,
                allowed_tenant_ids=client["allowed_tenant_ids"],
                ttl_seconds=ACCESS_TOKEN_TTL_SECONDS,
            ),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        }

    raise ProblemError(400, "ERR_UNSUPPORTED_GRANT", f"Unsupported grant_type: {grant_type}")


async def revoke_token(
    session: AsyncSession,
    *,
    token: str,
    authorization_header: str | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
) -> None:
    auth_cid, _ = authenticate_client(
        authorization_header=authorization_header,
        form_client_id=client_id,
        form_client_secret=client_secret,
    )
    tok_hash = _hash_token(token)
    row = (
        await session.execute(
            text("SELECT family_id, client_id FROM oauth_refresh_tokens WHERE token_hash = :h"),
            {"h": tok_hash},
        )
    ).mappings().first()
    if row and row["client_id"] == auth_cid:
        await session.execute(
            text("UPDATE oauth_refresh_tokens SET revoked_at = NOW() WHERE family_id = :fam AND revoked_at IS NULL"),
            {"fam": row["family_id"]},
        )
        await session.commit()


async def login_dev_persona(
    session: AsyncSession, persona_id: str, *, authorization_header: str | None = None
) -> dict[str, Any]:
    persona = PERSONAS_BY_ID.get(persona_id)
    if not persona:
        raise ProblemError(404, "ERR_UNKNOWN_PERSONA", f"Unknown persona: {persona_id}")
    if authorization_header:
        client_id, _ = authenticate_client(
            authorization_header=authorization_header,
            form_client_id=None,
            form_client_secret=None,
            required_grant="refresh_token",
        )
    else:
        client_id = "bff-web"
    access = mint_jwt(persona, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS, client_id=client_id, act_claim={"sub": client_id})
    id_tok = mint_id_token(persona, client_id=client_id, ttl_seconds=ACCESS_TOKEN_TTL_SECONDS)
    rt_raw, _ = await _issue_refresh_token(session, persona_id=persona["persona_id"], client_id=client_id)
    await session.commit()
    return {
        "access_token": access,
        "id_token": id_tok,
        "refresh_token": rt_raw,
        "token_type": "Bearer",
        "expires_in": ACCESS_TOKEN_TTL_SECONDS,
        "persona": persona,
    }
