"""SRT Request Service — FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.auth import DEFAULT_TENANT_ID
from srt_common.errors import register_problem_handlers
from srt_common.events import run_outbox_relay, run_rmq_consumer
from srt_common.rls import tenant_session

from app.config import RMQ_BINDING_KEYS, RMQ_QUEUE, SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import SessionLocal, engine, init_db
from app.routers import health, reason_codes, requests
from app.services.requests import handle_workflow_event

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with tenant_session(SessionLocal, DEFAULT_TENANT_ID) as session:
        await init_db(session)
    relay = asyncio.create_task(run_outbox_relay(SessionLocal, stop_event))
    consumer = asyncio.create_task(
        run_rmq_consumer(
            queue_name=RMQ_QUEUE,
            binding_keys=RMQ_BINDING_KEYS,
            consumer_name=SERVICE_NAME,
            session_factory=SessionLocal,
            handler=handle_workflow_event,
            stop_event=stop_event,
        )
    )
    yield
    stop_event.set()
    relay.cancel()
    consumer.cancel()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(reason_codes.router)
app.include_router(requests.router)
