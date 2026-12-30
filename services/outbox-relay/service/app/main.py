"""Standalone per-service transactional outbox relay worker.

Holds ONLY a single owning service's DATABASE_URL and never accesses event
payloads outside a strict tenant_session(SessionLocal, tenant_id) transaction
backed by PostgreSQL FORCE ROW LEVEL SECURITY on outbox_events.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import pathlib
import signal
import time
import uuid

import aio_pika
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.rls import tenant_session

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("srt.outbox_relay")

EXCHANGE_NAME = "srt.events.v1"
DLX_NAME = "srt.dlx.v1"

SERVICE_NAME = os.getenv("SERVICE_NAME", "unknown-service")
DATABASE_URL = os.environ["DATABASE_URL"]
RABBITMQ_URL = os.getenv("RABBITMQ_URL", "amqp://srt:dev_rmq_password@rabbitmq:5672/")
POLL_INTERVAL = float(os.getenv("POLL_INTERVAL", "0.5"))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "50"))
MAX_ATTEMPTS = int(os.getenv("MAX_ATTEMPTS", "10"))
HEARTBEAT_FILE = pathlib.Path(os.getenv("HEARTBEAT_FILE", "/tmp/relay.heartbeat"))


def _touch_heartbeat() -> None:
    try:
        HEARTBEAT_FILE.write_text(str(time.time()), encoding="utf-8")
    except OSError:
        pass


async def _relay_tenant_batch(
    session_factory: async_sessionmaker[AsyncSession],
    exchange: aio_pika.abc.AbstractExchange,
    tenant_id: str,
) -> tuple[int, Exception | None]:
    published = 0
    rmq_error: Exception | None = None
    async with tenant_session(session_factory, tenant_id) as session:
        locked = (
            await session.execute(
                text(
                    "SELECT tenant_id FROM outbox_tenant_signals "
                    "WHERE tenant_id = CAST(:tid AS UUID) FOR UPDATE SKIP LOCKED"
                ),
                {"tid": tenant_id},
            )
        ).fetchone()
        if locked is None:
            return 0, None

        rows = (
            await session.execute(
                text(
                    """
                    SELECT id, tenant_id, routing_key, envelope_json, attempts
                    FROM outbox_events
                    WHERE status = 'PENDING'
                    ORDER BY created_at ASC
                    LIMIT :lim
                    FOR UPDATE SKIP LOCKED
                    """
                ),
                {"lim": BATCH_SIZE},
            )
        ).fetchall()

        for row_id, row_tenant_id, routing_key, envelope_json, attempts in rows:
            try:
                envelope = json.loads(envelope_json) if isinstance(envelope_json, str) else envelope_json
                env_tenant = str(envelope.get("srttenantid", "")).strip()
                row_tid_str = str(row_tenant_id)
                if row_tid_str != tenant_id or env_tenant != tenant_id:
                    logger.error(
                        "[%s] Dropping cross-tenant outbox row=%s row_tid=%s env_tid=%s session_tid=%s",
                        SERVICE_NAME,
                        row_id,
                        row_tid_str,
                        env_tenant,
                        tenant_id,
                    )
                    await session.execute(
                        text(
                            "UPDATE outbox_events "
                            "SET status = 'FAILED', attempts = attempts + 1, "
                            "last_error = 'TENANT_ENVELOPE_MISMATCH' "
                            "WHERE id = :id"
                        ),
                        {"id": str(row_id)},
                    )
                    continue

                body = json.dumps(envelope).encode("utf-8")
                msg_headers = {"srt_tenant_id": tenant_id}
                if envelope.get("srtsigkid"):
                    msg_headers["srt_sig_kid"] = str(envelope["srtsigkid"])
                msg = aio_pika.Message(
                    body=body,
                    content_type="application/json",
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    headers=msg_headers,
                )
                await exchange.publish(msg, routing_key=routing_key)
                await session.execute(
                    text(
                        "UPDATE outbox_events "
                        "SET status = 'PUBLISHED', published_at = NOW(), last_error = NULL "
                        "WHERE id = :id"
                    ),
                    {"id": str(row_id)},
                )
                published += 1
            except Exception as exc:
                next_attempts = int(attempts or 0) + 1
                next_status = "FAILED" if next_attempts >= MAX_ATTEMPTS else "PENDING"
                err_text = str(exc)[:1000]
                await session.execute(
                    text(
                        "UPDATE outbox_events "
                        "SET status = :st, attempts = :att, last_error = :err "
                        "WHERE id = :id"
                    ),
                    {"id": str(row_id), "st": next_status, "att": next_attempts, "err": err_text},
                )
                rmq_error = exc
                break

        if rmq_error is None:
            remaining = (
                await session.execute(
                    text("SELECT 1 FROM outbox_events WHERE status = 'PENDING' LIMIT 1")
                )
            ).fetchone()
            if remaining is None:
                await session.execute(
                    text("DELETE FROM outbox_tenant_signals WHERE tenant_id = CAST(:tid AS UUID)"),
                    {"tid": tenant_id},
                )
        await session.commit()
    return published, rmq_error


async def run() -> None:
    engine = create_async_engine(DATABASE_URL, pool_pre_ping=True, pool_size=3, max_overflow=2)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:  # Windows local dev
            pass

    connection = None
    exchange = None
    logger.info("Starting outbox-relay worker for service=%s", SERVICE_NAME)
    try:
        while not stop_event.is_set():
            try:
                if connection is None or connection.is_closed:
                    connection = await aio_pika.connect_robust(RABBITMQ_URL)
                    channel = await connection.channel(publisher_confirms=True)
                    exchange = await channel.declare_exchange(
                        EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True
                    )
                    await channel.declare_exchange(
                        DLX_NAME, aio_pika.ExchangeType.TOPIC, durable=True
                    )

                async with session_factory() as discovery:
                    tid_rows = (
                        await discovery.execute(
                            text(
                                "SELECT tenant_id FROM outbox_tenant_signals "
                                "ORDER BY signaled_at ASC LIMIT 50"
                            )
                        )
                    ).fetchall()

                for (raw_tid,) in tid_rows:
                    try:
                        tid = str(uuid.UUID(str(raw_tid)))
                    except (ValueError, TypeError):
                        logger.error("[%s] Skipping invalid tenant_id in outbox_tenant_signals: %r", SERVICE_NAME, raw_tid)
                        continue
                    _, rmq_error = await _relay_tenant_batch(session_factory, exchange, tid)
                    if rmq_error is not None:
                        raise rmq_error

                _touch_heartbeat()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("[%s] Outbox relay error (will retry): %s", SERVICE_NAME, exc)
                if connection and not connection.is_closed:
                    await connection.close()
                connection = None
                await asyncio.sleep(2.0)
                continue

            try:
                await asyncio.wait_for(stop_event.wait(), timeout=POLL_INTERVAL)
            except asyncio.TimeoutError:
                pass
    finally:
        if connection and not connection.is_closed:
            await connection.close()
        await engine.dispose()
        logger.info("Stopped outbox-relay worker for service=%s", SERVICE_NAME)


if __name__ == "__main__":
    asyncio.run(run())
