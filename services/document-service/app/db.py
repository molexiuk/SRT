"""Database engine, session factory, schema initialization, indexes, and seeding."""

from __future__ import annotations

import json
import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL
from app.seed import SEED_DOCUMENT_TYPES, SEED_FILE_FORMATS

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient()


async def _seed_file_formats(session: AsyncSession) -> None:
    for fmt in SEED_FILE_FORMATS:
        await session.execute(
            text(
                """
                INSERT INTO allowed_file_formats (
                    mime_type, label, category, extensions, validator_kind, max_size_bytes, enabled
                ) VALUES (:mt, :lbl, :cat, :exts, :vk, 52428800, TRUE)
                ON CONFLICT (tenant_id, mime_type) DO NOTHING
                """
            ),
            {
                "mt": fmt["mime_type"],
                "lbl": fmt["label"],
                "cat": fmt["category"],
                "exts": fmt["extensions"],
                "vk": fmt["validator_kind"],
            },
        )


async def _seed_document_types(session: AsyncSession) -> None:
    for dt in SEED_DOCUMENT_TYPES:
        await session.execute(
            text(
                """
                INSERT INTO document_types (
                    code, label, description, category, allowed_mime_types,
                    max_size_bytes, default_retention_days, default_sensitivity_tier,
                    verification_checklist_json, active
                ) VALUES (
                    :code, :label, :desc, :cat, :mimes, :max_sz, :ret, :sens, CAST(:chk AS JSONB), TRUE
                ) ON CONFLICT (tenant_id, code) DO NOTHING
                """
            ),
            {
                "code": dt["code"],
                "label": dt["label"],
                "desc": dt["description"],
                "cat": dt["category"],
                "mimes": dt["allowed_mime_types"],
                "max_sz": dt["max_size_bytes"],
                "ret": dt["default_retention_days"],
                "sens": dt["default_sensitivity_tier"],
                "chk": json.dumps(dt["checklist"]),
            },
        )


async def init_db(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    await _seed_file_formats(session)
    await _seed_document_types(session)
    await session.commit()
