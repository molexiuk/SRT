"""SRT Identity & Auth Service — FastAPI composition root."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.errors import register_problem_handlers

from app.config import SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import bootstrap_db, engine
from app.routers import dev, health, oidc

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        await bootstrap_db()
    except Exception:
        logger.exception("Identity DB bootstrap failed during startup")
    yield
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(oidc.router)
app.include_router(dev.router)
