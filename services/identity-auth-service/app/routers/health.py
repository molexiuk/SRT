"""Liveness and dependency-aware readiness routes for identity-auth-service."""

from __future__ import annotations

from fastapi import APIRouter

from srt_common.health import build_readiness_response, check_postgres, check_sync_condition

from app.config import APP_ENV, SERVICE_NAME, SERVICE_VERSION
from app.db import SessionLocal
from app.keys import build_jwks

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def health_live():
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@router.get("/health/ready")
async def health_ready():
    db_check = await check_postgres(SessionLocal)
    jwks_check = check_sync_condition(
        lambda: bool(build_jwks().get("keys")),
        error_msg="JWKS signing key missing",
    )
    return build_readiness_response(
        service_name=SERVICE_NAME,
        version=SERVICE_VERSION,
        checks={
            "postgres": (True, db_check),
            "jwks": (True, jwks_check),
        },
        extra={"env": APP_ENV},
    )
