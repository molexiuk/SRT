"""SRT Workflow & Task Service (Temporal) — FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.errors import register_problem_handlers
from srt_common.events import run_outbox_relay, run_rmq_consumer

from app.config import RMQ_BINDING_KEYS, RMQ_QUEUE, SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import SessionLocal, engine, init_db
from app.routers import health, tasks, workflows
from app.services.event_bridge import handle_rmq_event
from app.temporal_runtime import run_temporal_worker

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with SessionLocal() as session:
        await init_db(session)
    worker_task = asyncio.create_task(run_temporal_worker(stop_event))
    relay_task = asyncio.create_task(run_outbox_relay(SessionLocal, stop_event))
    consumer_task = asyncio.create_task(
        run_rmq_consumer(
            queue_name=RMQ_QUEUE,
            binding_keys=RMQ_BINDING_KEYS,
            consumer_name=SERVICE_NAME,
            session_factory=SessionLocal,
            handler=handle_rmq_event,
            stop_event=stop_event,
        )
    )
    yield
    stop_event.set()
    for t in (worker_task, relay_task, consumer_task):
        t.cancel()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(workflows.router)
app.include_router(tasks.router)
