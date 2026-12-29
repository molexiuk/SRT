"""Database engine, session factory, and schema initialization for request-service."""

from __future__ import annotations

import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient()


async def init_db(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    seed_reasons = [
        ("MISROUTED_PRODUCT", "Misrouted Product", "Request belongs to a different product or asset class queue.", 10),
        ("MISROUTED_REGION", "Misrouted Region", "Request belongs to a different regional desk (EMEA/AMER/APAC).", 20),
        ("MISROUTED_LEGAL_ENTITY", "Misrouted Legal Entity", "Booking legal entity is covered by another queue.", 30),
        ("UPSTREAM_CAUSE_FOUND", "Upstream Cause Found", "Root cause sits with an upstream trade or static data team.", 40),
        ("SPECIALIST_ESCALATION", "Specialist Escalation", "Escalated to a specialist or senior remediation queue.", 50),
        ("FOLLOW_THE_SUN_HANDOFF", "Follow-the-Sun Handoff", "Regional shift handoff across business calendars.", 60),
        ("CAPACITY_BALANCE", "Capacity Balance", "Rebalanced due to queue load or desk coverage.", 70),
    ]
    for code, label, desc, order in seed_reasons:
        await session.execute(
            text(
                "INSERT INTO reassignment_reason_codes (code, label, description, sort_order, active) "
                "VALUES (:c, :l, :d, :o, TRUE) ON CONFLICT (tenant_id, code) DO NOTHING"
            ),
            {"c": code, "l": label, "d": desc, "o": order},
        )
    await session.commit()
