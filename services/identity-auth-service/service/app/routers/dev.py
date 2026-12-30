"""Local-only persona listing and login routes."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException

from app.config import APP_ENV
from app.db import SessionLocal
from app.schemas import PersonaLoginBody
from app.seed import SEED_PERSONAS
from app.services import oauth as svc

router = APIRouter(prefix="/dev/personas", tags=["dev-personas"])


def _require_local_env() -> None:
    if APP_ENV != "local":
        raise HTTPException(status_code=404, detail="Disabled outside local environment")


@router.get("")
async def list_dev_personas():
    _require_local_env()
    return {"items": SEED_PERSONAS}


@router.post("/login")
async def dev_persona_login(body: PersonaLoginBody, authorization: str | None = Header(default=None)):
    _require_local_env()
    async with SessionLocal() as session:
        return await svc.login_dev_persona(session, body.personaId, authorization_header=authorization)
