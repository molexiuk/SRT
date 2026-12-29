"""SRT Notification Service — FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.errors import register_problem_handlers
from srt_common.events import run_rmq_consumer

from app.config import RMQ_BINDING_KEYS, RMQ_QUEUE, SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import SessionLocal, engine, init_db, init_redis
from app.routers import health, notifications
from app.services.notifications import handle_incoming_event

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    redis_client = init_redis()
    async with SessionLocal() as session:
        await init_db(session)
    consumer = asyncio.create_task(
        run_rmq_consumer(
            queue_name=RMQ_QUEUE,
            binding_keys=RMQ_BINDING_KEYS,
            consumer_name=SERVICE_NAME,
            session_factory=SessionLocal,
            handler=handle_incoming_event,
            stop_event=stop_event,
        )
    )
    yield
    stop_event.set()
    consumer.cancel()
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(notifications.router)
