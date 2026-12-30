"""Database bootstrap for identity-auth-service."""

from __future__ import annotations

import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations

from app.config import DATABASE_URL
from app.seed import SEED_PERSONAS

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def bootstrap_db() -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    async with SessionLocal() as session:
        for p in SEED_PERSONAS:
            await session.execute(
                text(
                    """
                    INSERT INTO dev_personas (persona_id, subject, employee_id, email, display_name, idp_groups, description)
                    VALUES (:persona_id, :subject, :employee_id, :email, :display_name, :idp_groups, :description)
                    ON CONFLICT (persona_id) DO NOTHING
                    """
                ),
                {
                    "persona_id": p["persona_id"],
                    "subject": p["subject"],
                    "employee_id": p["employee_id"],
                    "email": p["email"],
                    "display_name": p["display_name"],
                    "idp_groups": p["idp_groups"],
                    "description": p["description"],
                },
            )
        await session.commit()
