"""OIDC discovery, JWKS, authorize, and token routes."""

from __future__ import annotations

from fastapi import APIRouter, Form, Query
from fastapi.responses import RedirectResponse

from app.keys import build_jwks
from app.services import oauth as svc

router = APIRouter(tags=["oidc"])


@router.get("/.well-known/openid-configuration")
async def oidc_discovery():
    return svc.build_discovery_document()


@router.get("/oauth/jwks.json")
async def jwks():
    return build_jwks()


@router.get("/oauth/authorize")
async def authorize(
    response_type: str = Query(...),
    client_id: str = Query(...),
    redirect_uri: str = Query(...),
    state: str = Query(...),
    code_challenge: str = Query(...),
    code_challenge_method: str = Query("S256"),
    persona: str = Query("mo_trade_support"),
):
    target = svc.create_authorization_redirect(
        response_type=response_type,
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        persona=persona,
    )
    return RedirectResponse(target, status_code=302)


@router.post("/oauth/token")
async def token(
    grant_type: str = Form(...),
    code: str | None = Form(default=None),
    code_verifier: str | None = Form(default=None),
    refresh_token: str | None = Form(default=None),
    subject_token: str | None = Form(default=None),
    client_id: str | None = Form(default=None),
):
    return svc.exchange_token(
        grant_type=grant_type,
        code=code,
        code_verifier=code_verifier,
        refresh_token=refresh_token,
        subject_token=subject_token,
        client_id=client_id,
    )
