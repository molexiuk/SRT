"""SRT Customer Index Service — FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.auth import DEFAULT_TENANT_ID
from srt_common.errors import register_problem_handlers
from srt_common.events import run_outbox_relay
from srt_common.rls import tenant_session

from app.config import SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import SessionLocal, engine, init_and_seed
from app.routers import accounts, customers, health

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with tenant_session(SessionLocal, DEFAULT_TENANT_ID) as session:
        await init_and_seed(session)
    relay = asyncio.create_task(run_outbox_relay(SessionLocal, stop_event))
    yield
    stop_event.set()
    relay.cancel()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(customers.router)
app.include_router(accounts.router)
