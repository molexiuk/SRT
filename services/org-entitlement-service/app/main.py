"""SRT Org & Entitlement Service (PDP) — FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.auth import DEFAULT_TENANT_ID
from srt_common.errors import register_problem_handlers
from srt_common.events import run_outbox_relay, run_rmq_consumer
from srt_common.rls import tenant_session

from app.config import (
    RMQ_INVALIDATION_BINDINGS,
    RMQ_INVALIDATION_QUEUE,
    SERVICE_NAME,
    SERVICE_TITLE,
    SERVICE_VERSION,
)
from app.db import SessionLocal, engine, init_and_seed, init_redis, invalidate_pdp_cache
from app.routers import admin, authz, directory, health
from app.services.pdp import handle_invalidation_event

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    redis_client = init_redis()
    async with tenant_session(SessionLocal, DEFAULT_TENANT_ID) as session:
        await init_and_seed(session)
    await invalidate_pdp_cache()
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, stop_event))
    inv_task = asyncio.create_task(
        run_rmq_consumer(
            queue_name=RMQ_INVALIDATION_QUEUE,
            binding_keys=RMQ_INVALIDATION_BINDINGS,
            consumer_name=SERVICE_NAME,
            session_factory=SessionLocal,
            handler=handle_invalidation_event,
            stop_event=stop_event,
        )
    )
    yield
    stop_event.set()
    relay_task.cancel()
    inv_task.cancel()
    if redis_client:
        await redis_client.aclose()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(authz.router)
app.include_router(directory.router)
app.include_router(admin.router)
