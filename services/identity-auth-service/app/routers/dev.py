"""Local/dev persona listing and login routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.config import APP_ENV
from app.schemas import PersonaLoginBody
from app.seed import SEED_PERSONAS
from app.services import oauth as svc

router = APIRouter(prefix="/dev/personas", tags=["dev-personas"])


def _require_dev_env() -> None:
    if APP_ENV not in ("local", "dev"):
        raise HTTPException(status_code=404, detail="Disabled outside local/dev")


@router.get("")
async def list_dev_personas():
    _require_dev_env()
    return {"items": SEED_PERSONAS}


@router.post("/login")
async def dev_persona_login(body: PersonaLoginBody):
    _require_dev_env()
    return svc.login_dev_persona(body.personaId)
