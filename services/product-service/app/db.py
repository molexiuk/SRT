"""Database setup and seeding for product-service."""

from __future__ import annotations

import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL
from app.seed import SEED_ASSET_CLASSES, SEED_PRODUCTS

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient()


async def init_and_seed(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    for code, name, division, desc in SEED_ASSET_CLASSES:
        await session.execute(
            text(
                """
                INSERT INTO asset_classes (code, name, division, description)
                VALUES (:code, :name, :division, :desc) ON CONFLICT (tenant_id, code) DO NOTHING
                """
            ),
            {"code": code, "name": name, "division": division, "desc": desc},
        )
    for pid, pcode, name, aclass, cyc, venue, ccp, cal, rtypes, sens, barriers in SEED_PRODUCTS:
        await session.execute(
            text(
                """
                INSERT INTO products (
                    id, product_code, name, asset_class_code, settlement_cycle,
                    default_settlement_venue, default_ccp_venue, default_calendar_code,
                    supported_request_types, default_sensitivity_tier, default_barrier_tags
                ) VALUES (
                    :id, :pcode, :name, :aclass, :cyc, :venue, :ccp, :cal, :rtypes, :sens, :barriers
                ) ON CONFLICT (id) DO NOTHING
                """
            ),
            {
                "id": pid,
                "pcode": pcode,
                "name": name,
                "aclass": aclass,
                "cyc": cyc,
                "venue": venue,
                "ccp": ccp,
                "cal": cal,
                "rtypes": rtypes,
                "sens": sens,
                "barriers": barriers,
            },
        )
    await session.commit()
