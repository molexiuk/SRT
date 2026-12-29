"""CloudEvents v1.0 builder + Transactional Outbox + RabbitMQ Relay + Idempotent Inbox."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

import aio_pika
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .rls import tenant_session
from .telemetry import (
    SPAN_KIND_CONSUMER,
    emit_span,
    get_current_traceparent,
    parse_or_create_traceparent,
    record_rmq_message,
    reset_telemetry_context,
    set_telemetry_context,
)

logger = logging.getLogger(__name__)

_RMQ_RELAY_CONNECTED = False
_RMQ_CONSUMERS_CONNECTED: dict[str, bool] = {}


def get_rmq_state() -> dict[str, Any]:
    return {
        "relayConnected": _RMQ_RELAY_CONNECTED,
        "consumersConnected": dict(_RMQ_CONSUMERS_CONNECTED),
    }

EXCHANGE_NAME = "srt.events.v1"
DLX_NAME = "srt.dlx.v1"

OUTBOX_DDL = """
CREATE TABLE IF NOT EXISTS outbox_events (
    id                 UUID PRIMARY KEY,
    event_id           UUID NOT NULL UNIQUE,
    routing_key        VARCHAR(128) NOT NULL,
    aggregate_type     VARCHAR(64) NOT NULL,
    aggregate_id       UUID NOT NULL,
    aggregate_version  INTEGER NOT NULL,
    envelope_json      JSONB NOT NULL,
    status             VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    attempts           INTEGER NOT NULL DEFAULT 0,
    last_error         TEXT,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox_events (created_at) WHERE status = 'PENDING';
"""

INBOX_DDL = """
CREATE TABLE IF NOT EXISTS inbox_processed_events (
    event_id       UUID PRIMARY KEY,
    routing_key    VARCHAR(128) NOT NULL,
    consumer_name  VARCHAR(100) NOT NULL,
    processed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


async def exec_ddl(session: AsyncSession, sql: str) -> None:
    """Execute a multi-statement DDL script via asyncpg's simple query protocol."""
    conn = await session.connection()
    raw = await conn.get_raw_connection()
    await raw.driver_connection.execute(sql)


def build_cloudevent(
    *,
    source_service: str,
    event_type: str,
    subject: str,
    actor_user_id: str,
    correlation_id: str,
    aggregate_version: int,
    data: dict[str, Any],
    on_behalf_of: str | None = None,
    org_id: str | None = None,
    tenant_id: str | None = None,
    sensitivity: str = "PUBLIC_INTERNAL",
    barrier_tags: list[str] | None = None,
    traceparent: str | None = None,
) -> dict[str, Any]:
    return {
        "specversion": "1.0",
        "id": str(uuid.uuid4()),
        "source": f"urn:srt:{source_service}",
        "type": event_type,
        "subject": subject,
        "time": datetime.now(timezone.utc).isoformat(),
        "datacontenttype": "application/json",
        "srtcorrelationid": correlation_id,
        "srttraceparent": traceparent if traceparent is not None else get_current_traceparent(),
        "srtactorid": actor_user_id,
        "srtonbehalfof": on_behalf_of,
        "srtorgid": org_id,
        "srttenantid": tenant_id or os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001"),
        "srtsensitivity": sensitivity,
        "srtbarriertags": barrier_tags or [],
        "srtaggregateversion": aggregate_version,
        "data": data,
    }


async def enqueue_outbox_event(
    session: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: str,
    aggregate_version: int,
    envelope: dict[str, Any],
) -> None:
    await session.execute(
        text(
            """
            INSERT INTO outbox_events (
                id, event_id, routing_key, aggregate_type, aggregate_id,
                aggregate_version, tenant_id, envelope_json, status
            ) VALUES (
                :id, :event_id, :routing_key, :aggregate_type, :aggregate_id,
                :aggregate_version, CAST(:tenant_id AS UUID), CAST(:envelope_json AS JSONB), 'PENDING'
            )
            """
        ),
        {
            "id": str(uuid.uuid4()),
            "event_id": envelope["id"],
            "routing_key": envelope["type"],
            "aggregate_type": aggregate_type,
            "aggregate_id": aggregate_id,
            "aggregate_version": aggregate_version,
            "tenant_id": envelope.get("srttenantid") or os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001"),
            "envelope_json": json.dumps(envelope),
        },
    )


async def run_outbox_relay(
    session_factory: async_sessionmaker[AsyncSession],
    stop_event: asyncio.Event,
    poll_interval: float = 0.5,
) -> None:
    """Background task polling outbox_events with SKIP LOCKED and publisher confirms."""
    rmq_url = os.getenv("RABBITMQ_URL", "amqp://srt:dev_rmq_password@rabbitmq:5672/")
    connection = None
    channel = None
    exchange = None

    global _RMQ_RELAY_CONNECTED
    while not stop_event.is_set():
        try:
            if connection is None or connection.is_closed:
                connection = await aio_pika.connect_robust(rmq_url)
                channel = await connection.channel(publisher_confirms=True)
                exchange = await channel.declare_exchange(
                    EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True
                )
                await channel.declare_exchange(
                    DLX_NAME, aio_pika.ExchangeType.TOPIC, durable=True
                )
                _RMQ_RELAY_CONNECTED = True

            async with session_factory() as session:
                res = await session.execute(
                    text(
                        """
                        SELECT id, routing_key, envelope_json
                        FROM outbox_events
                        WHERE status = 'PENDING'
                        ORDER BY created_at ASC
                        LIMIT 50
                        FOR UPDATE SKIP LOCKED
                        """
                    )
                )
                rows = res.fetchall()
                for row_id, routing_key, envelope_json in rows:
                    body = (
                        envelope_json
                        if isinstance(envelope_json, str)
                        else json.dumps(envelope_json)
                    ).encode("utf-8")
                    msg = aio_pika.Message(
                        body=body,
                        content_type="application/json",
                        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    )
                    await exchange.publish(msg, routing_key=routing_key)
                    await session.execute(
                        text(
                            "UPDATE outbox_events SET status = 'PUBLISHED', published_at = NOW() WHERE id = :id"
                        ),
                        {"id": str(row_id)},
                    )
                if rows:
                    await session.commit()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            _RMQ_RELAY_CONNECTED = False
            logger.warning("Outbox relay error (will retry): %s", exc)
            if connection and not connection.is_closed:
                await connection.close()
            connection = None
            await asyncio.sleep(2.0)
            continue

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
        except asyncio.TimeoutError:
            pass

            if connection and not connection.is_closed:
                await connection.close()
    _RMQ_RELAY_CONNECTED = False


async def run_rmq_consumer(
    *,
    queue_name: str,
    binding_keys: list[str],
    consumer_name: str,
    session_factory: async_sessionmaker[AsyncSession],
    handler: Callable[[dict[str, Any], AsyncSession], Awaitable[None]],
    stop_event: asyncio.Event,
) -> None:
    """Durable RabbitMQ consumer with idempotent inbox deduplication."""
    rmq_url = os.getenv("RABBITMQ_URL", "amqp://srt:dev_rmq_password@rabbitmq:5672/")
    while not stop_event.is_set():
        connection = None
        try:
            connection = await aio_pika.connect_robust(rmq_url)
            channel = await connection.channel()
            await channel.set_qos(prefetch_count=20)
            exchange = await channel.declare_exchange(
                EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True
            )
            dlx = await channel.declare_exchange(
                DLX_NAME, aio_pika.ExchangeType.TOPIC, durable=True
            )
            dlq = await channel.declare_queue("q.dlq.srt.v1", durable=True)
            await dlq.bind(dlx, routing_key="#")

            queue = await channel.declare_queue(
                queue_name,
                durable=True,
                arguments={"x-dead-letter-exchange": DLX_NAME},
            )
            for key in binding_keys:
                await queue.bind(exchange, routing_key=key)
            _RMQ_CONSUMERS_CONNECTED[consumer_name] = True

            async with queue.iterator() as it:
                async for message in it:
                    if stop_event.is_set():
                        break
                    try:
                        envelope = json.loads(message.body.decode("utf-8"))
                        event_id = envelope["id"]
                        routing_key = message.routing_key or envelope.get("type", "unknown")
                        tenant_id = envelope.get("srttenantid") or os.getenv("DEFAULT_TENANT_ID", "00000000-0000-4000-9000-000000000001")
                        corr_id = envelope.get("srtcorrelationid") or ""
                        trace_id, parent_span_id, span_id, flags, span_tp = parse_or_create_traceparent(
                            envelope.get("srttraceparent")
                        )
                        tokens = set_telemetry_context(
                            traceparent=span_tp,
                            tenant_id=tenant_id,
                            correlation_id=corr_id or None,
                        )
                        start_mono = time.perf_counter()
                        start_ns = time.time_ns()
                        outcome = "ok"
                        err_msg = ""
                        try:
                            async with tenant_session(session_factory, tenant_id) as session:
                                inserted = await session.execute(
                                    text(
                                        """
                                        INSERT INTO inbox_processed_events (event_id, routing_key, consumer_name, tenant_id)
                                        VALUES (:event_id, :routing_key, :consumer_name, CAST(:tenant_id AS UUID))
                                        ON CONFLICT (event_id) DO NOTHING
                                        RETURNING event_id
                                        """
                                    ),
                                    {
                                        "event_id": event_id,
                                        "routing_key": routing_key,
                                        "consumer_name": consumer_name,
                                        "tenant_id": tenant_id,
                                    },
                                )
                                if inserted.fetchone() is None:
                                    outcome = "duplicate"
                                    await message.ack()
                                    continue
                                await handler(envelope, session)
                                await session.commit()
                            await message.ack()
                        except Exception as inner_exc:
                            outcome = "error"
                            err_msg = str(inner_exc)
                            raise
                        finally:
                            record_rmq_message(consumer_name, routing_key, outcome, time.perf_counter() - start_mono)
                            emit_span(
                                name=f"RMQ {routing_key}",
                                trace_id=trace_id,
                                span_id=span_id,
                                parent_span_id=parent_span_id,
                                flags=flags,
                                kind=SPAN_KIND_CONSUMER,
                                start_time_ns=start_ns,
                                end_time_ns=time.time_ns(),
                                attributes={
                                    "messaging.system": "rabbitmq",
                                    "messaging.destination.name": EXCHANGE_NAME,
                                    "messaging.rabbitmq.destination.routing_key": routing_key,
                                    "messaging.consumer.group.name": consumer_name,
                                    "messaging.message.id": event_id,
                                    "srt.tenant_id": tenant_id,
                                    "srt.correlation_id": corr_id or None,
                                    "srt.outcome": outcome,
                                },
                                error=outcome == "error",
                                error_message=err_msg,
                            )
                            reset_telemetry_context(tokens)
                    except Exception as exc:
                        logger.exception("Consumer %s failed on message: %s", consumer_name, exc)
                        await message.nack(requeue=False)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            _RMQ_CONSUMERS_CONNECTED[consumer_name] = False
            logger.warning("RMQ consumer %s reconnecting: %s", consumer_name, exc)
            await asyncio.sleep(2.5)
        finally:
            _RMQ_CONSUMERS_CONNECTED[consumer_name] = False
            if connection and not connection.is_closed:
                await connection.close()
