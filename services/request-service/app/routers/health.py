"""Liveness and dependency-aware readiness routes for request-service."""

from __future__ import annotations

from fastapi import APIRouter

from srt_common.health import build_readiness_response, check_postgres, check_rabbitmq

from app.config import SERVICE_NAME, SERVICE_VERSION
from app.db import SessionLocal

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def health_live():
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@router.get("/health/ready")
async def health_ready():
    db_check = await check_postgres(SessionLocal)
    rmq_check = await check_rabbitmq(require_relay=True, required_consumers=[SERVICE_NAME])
    return build_readiness_response(
        service_name=SERVICE_NAME,
        version=SERVICE_VERSION,
        checks={
            "postgres": (True, db_check),
            "rabbitmq": (True, rmq_check),
        },
    )
