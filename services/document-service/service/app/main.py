"""SRT Document Service — standalone FastAPI composition root."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from srt_common.auth import DEFAULT_TENANT_ID
from srt_common.errors import register_problem_handlers
from srt_common.events import run_rmq_consumer
from srt_common.rls import tenant_session

from app.config import RMQ_SCOPE_BINDING_KEYS, RMQ_SCOPE_QUEUE, SERVICE_NAME, SERVICE_TITLE, SERVICE_VERSION
from app.db import SessionLocal, engine, init_db
from app.routers import document_types, documents, file_formats, health, upload_links
from app.services.cleanup import run_object_cleanup_sweeper
from app.services.scope_projection import handle_scope_event
from app.storage import ensure_bucket_exists

stop_event = asyncio.Event()


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with tenant_session(SessionLocal, DEFAULT_TENANT_ID) as session:
        await init_db(session)
    await ensure_bucket_exists()
    consumer = asyncio.create_task(
        run_rmq_consumer(
            queue_name=RMQ_SCOPE_QUEUE,
            binding_keys=RMQ_SCOPE_BINDING_KEYS,
            consumer_name=f"{SERVICE_NAME}-scope-projector",
            session_factory=SessionLocal,
            handler=handle_scope_event,
            stop_event=stop_event,
        )
    )
    sweeper = asyncio.create_task(run_object_cleanup_sweeper(stop_event))
    yield
    stop_event.set()
    consumer.cancel()
    sweeper.cancel()
    await engine.dispose()


app = FastAPI(title=SERVICE_TITLE, version=SERVICE_VERSION, lifespan=lifespan)
register_problem_handlers(app, SERVICE_NAME)

app.include_router(health.router)
app.include_router(file_formats.router)
app.include_router(document_types.router)
# Register static /v1/documents/upload-links before dynamic /v1/documents/{document_id}
app.include_router(upload_links.links_router)
app.include_router(documents.router)
app.include_router(upload_links.public_router)
