"""Database and Redis client setup for notification-service."""

from __future__ import annotations

import pathlib

import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations

from app.config import DATABASE_URL, REDIS_URL

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
redis_client: aioredis.Redis | None = None


def init_redis() -> aioredis.Redis:
    global redis_client
    redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    return redis_client


def get_redis() -> aioredis.Redis | None:
    return redis_client


async def init_db(_session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
