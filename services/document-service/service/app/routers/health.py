"""Liveness and dependency-aware readiness routes for document-service."""

from __future__ import annotations

from fastapi import APIRouter

from srt_common.health import build_readiness_response, check_postgres, check_rabbitmq, check_s3_bucket

from app.config import MINIO_BUCKET, SERVICE_NAME, SERVICE_VERSION
from app.db import SessionLocal
from app.storage import s3_internal

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def health_live():
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@router.get("/health/ready")
async def health_ready():
    db_check = await check_postgres(SessionLocal)
    rmq_check = await check_rabbitmq(required_consumers=[f"{SERVICE_NAME}-scope-projector"])
    storage_check = await check_s3_bucket(s3_internal, MINIO_BUCKET)
    return build_readiness_response(
        service_name=SERVICE_NAME,
        version=SERVICE_VERSION,
        checks={
            "postgres": (True, db_check),
            "rabbitmq": (True, rmq_check),
            "objectStorage": (True, storage_check),
        },
    )
