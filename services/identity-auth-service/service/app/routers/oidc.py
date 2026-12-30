"""OIDC discovery, JWKS, userinfo, authorize (local only), token, and revoke routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query, Response
from fastapi.responses import RedirectResponse

from srt_common.auth import AuthContext, require_auth

from app.config import APP_ENV
from app.db import SessionLocal
from app.keys import build_jwks
from app.services import oauth as svc

router = APIRouter(tags=["oidc"])


@router.get("/.well-known/openid-configuration")
async def oidc_discovery():
    return svc.build_discovery_document()


@router.get("/oauth/jwks.json")
async def jwks():
    return build_jwks()


@router.get("/oauth/userinfo")
async def userinfo(ctx: AuthContext = Depends(require_auth)):
    return {
        "sub": ctx.subject,
        "email": ctx.email,
        "name": ctx.name,
        "idp_groups": ctx.idp_groups,
    }


@router.get("/oauth/authorize")
async def authorize(
    response_type: str = Query(...),
    client_id: str = Query(...),
    redirect_uri: str = Query(...),
    state: str = Query(...),
    code_challenge: str = Query(...),
    code_challenge_method: str = Query("S256"),
    persona: str = Query("mo_trade_support"),
    nonce: str | None = Query(default=None),
):
    if APP_ENV != "local":
        raise HTTPException(status_code=404, detail="Disabled outside local environment")
    async with SessionLocal() as session:
        target = await svc.create_authorization_redirect(
            session,
            response_type=response_type,
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            persona=persona,
            nonce=nonce,
        )
    return RedirectResponse(target, status_code=302)


@router.post("/oauth/token")
async def token(
    grant_type: str = Form(...),
    authorization: str | None = Header(default=None),
    code: str | None = Form(default=None),
    code_verifier: str | None = Form(default=None),
    redirect_uri: str | None = Form(default=None),
    refresh_token: str | None = Form(default=None),
    subject_token: str | None = Form(default=None),
    subject_token_type: str | None = Form(default=None),
    client_id: str | None = Form(default=None),
    client_secret: str | None = Form(default=None),
):
    async with SessionLocal() as session:
        return await svc.exchange_token(
            session,
            grant_type=grant_type,
            authorization_header=authorization,
            code=code,
            code_verifier=code_verifier,
            redirect_uri=redirect_uri,
            refresh_token=refresh_token,
            subject_token=subject_token,
            subject_token_type=subject_token_type,
            client_id=client_id,
            client_secret=client_secret,
        )


@router.post("/oauth/revoke", status_code=200)
async def revoke(
    token: str = Form(...),
    authorization: str | None = Header(default=None),
    client_id: str | None = Form(default=None),
    client_secret: str | None = Form(default=None),
):
    async with SessionLocal() as session:
        await svc.revoke_token(
            session,
            token=token,
            authorization_header=authorization,
            client_id=client_id,
            client_secret=client_secret,
        )
    return Response(status_code=200)
