"""Database engine, session factory, and schema initialization for workflow-task-service."""

from __future__ import annotations

import pathlib

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient()


async def init_db(_session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
