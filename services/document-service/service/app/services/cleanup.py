"""Durable tenant-scoped S3/MinIO orphan & deleted object cleanup sweeper."""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.storage import delete_object_strict

logger = logging.getLogger(__name__)
MAX_CLEANUP_ATTEMPTS = 12


async def enqueue_object_cleanup(
    session: AsyncSession,
    *,
    tenant_id: str,
    object_key: str,
    reason: str,
) -> str:
    qid = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO object_cleanup_queue (id, tenant_id, object_key, reason) "
            "VALUES (:id, CAST(:tid AS UUID), :key, :reason)"
        ),
        {"id": qid, "tid": tenant_id, "key": object_key, "reason": reason[:64]},
    )
    return qid


async def mark_cleanup_done(session: AsyncSession, *, tenant_id: str, cleanup_id: str) -> None:
    await session.execute(
        text("DELETE FROM object_cleanup_queue WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
        {"id": cleanup_id, "tid": tenant_id},
    )


async def run_object_cleanup_sweeper(stop_event: asyncio.Event, poll_interval: float = 30.0) -> None:
    """Retry pending S3 deletions strictly inside tenant_session under FORCE RLS."""
    while not stop_event.is_set():
        try:
            async with SessionLocal() as discovery:
                tid_rows = (
                    await discovery.execute(
                        text("SELECT tenant_id FROM object_cleanup_signals ORDER BY signaled_at ASC LIMIT 25")
                    )
                ).fetchall()
            for (raw_tid,) in tid_rows:
                tid = str(uuid.UUID(str(raw_tid)))
                async with tenant_session(SessionLocal, tid) as session:
                    locked = (
                        await session.execute(
                            text(
                                "SELECT tenant_id FROM object_cleanup_signals "
                                "WHERE tenant_id = CAST(:tid AS UUID) FOR UPDATE SKIP LOCKED"
                            ),
                            {"tid": tid},
                        )
                    ).fetchone()
                    if locked is None:
                        continue
                    items = (
                        await session.execute(
                            text(
                                "SELECT id, object_key, attempts FROM object_cleanup_queue "
                                "WHERE next_attempt_at <= NOW() AND attempts < :max_att "
                                "ORDER BY created_at ASC LIMIT 20 FOR UPDATE SKIP LOCKED"
                            ),
                            {"max_att": MAX_CLEANUP_ATTEMPTS},
                        )
                    ).fetchall()
                    for item_id, obj_key, attempts in items:
                        try:
                            await delete_object_strict(str(obj_key))
                            await session.execute(
                                text("DELETE FROM object_cleanup_queue WHERE id = :id"),
                                {"id": str(item_id)},
                            )
                        except Exception as exc:
                            next_att = int(attempts or 0) + 1
                            delay_sec = min(3600, 30 * (2 ** min(next_att, 7)))
                            logger.warning(
                                "Object cleanup failed (tenant=%s key=%s attempt=%s): %s",
                                tid, obj_key, next_att, exc,
                            )
                            await session.execute(
                                text(
                                    "UPDATE object_cleanup_queue "
                                    "SET attempts = :att, last_error = :err, "
                                    "next_attempt_at = NOW() + make_interval(secs => :delay) "
                                    "WHERE id = :id"
                                ),
                                {"id": str(item_id), "att": next_att, "err": str(exc)[:500], "delay": delay_sec},
                            )
                    rem = (await session.execute(text("SELECT 1 FROM object_cleanup_queue LIMIT 1"))).fetchone()
                    if rem is None:
                        await session.execute(
                            text("DELETE FROM object_cleanup_signals WHERE tenant_id = CAST(:tid AS UUID)"),
                            {"tid": tid},
                        )
                    await session.commit()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Object cleanup sweeper error (will retry): %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
        except asyncio.TimeoutError:
            pass
