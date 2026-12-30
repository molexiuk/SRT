"""CloudEvents v1.0 builder + Transactional Outbox enqueue + Idempotent RabbitMQ Consumer.

Outbox relay polling lives in the standalone ``services/outbox-relay`` worker.
Schema DDL lives exclusively in each owning service's Alembic migrations.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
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

_RMQ_CONSUMERS_CONNECTED: dict[str, bool] = {}

EXCHANGE_NAME = "srt.events.v1"
DLX_NAME = "srt.dlx.v1"


def get_rmq_state() -> dict[str, Any]:
    return {"consumersConnected": dict(_RMQ_CONSUMERS_CONNECTED)}


def _get_signing_config() -> tuple[str, str]:
    kid = os.getenv("EVENTS_SIGNING_KID", "srt-hmac-v1")
    secret = os.getenv("EVENTS_SIGNING_SECRET", "")
    if not secret:
        if os.getenv("APP_ENV", "local").lower() != "local":
            raise RuntimeError("EVENTS_SIGNING_SECRET must be set when APP_ENV != 'local'")
        secret = "dev_events_hmac_secret_change_in_prod"
    return kid, secret


def sign_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    """Compute HMAC-SHA256 over the canonical unsigned envelope fields."""
    kid, secret = _get_signing_config()
    unsigned = {k: v for k, v in envelope.items() if k not in ("srtsig", "srtsigkid")}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    envelope["srtsigkid"] = kid
    envelope["srtsig"] = sig
    return envelope


def verify_envelope_signature(envelope: dict[str, Any]) -> bool:
    """Verify HMAC-SHA256 envelope signature (fail closed when EVENTS_SIGNING_REQUIRED=true)."""
    sig = envelope.get("srtsig")
    if not isinstance(sig, str) or not sig:
        return False
    _, secret = _get_signing_config()
    unsigned = {k: v for k, v in envelope.items() if k not in ("srtsig", "srtsigkid")}
    canonical = json.dumps(unsigned, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def _require_tenant_uuid(raw: str | None, context: str) -> str:
    if not raw or not str(raw).strip():
        raise ValueError(f"{context}: missing required tenant_id / srttenantid")
    return str(uuid.UUID(str(raw).strip()))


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
    resolved_tenant = _require_tenant_uuid(tenant_id, f"build_cloudevent({event_type})")
    envelope = {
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
        "srttenantid": resolved_tenant,
        "srtsensitivity": sensitivity,
        "srtbarriertags": barrier_tags or [],
        "srtaggregateversion": aggregate_version,
        "data": data,
    }
    return sign_envelope(envelope)


async def enqueue_outbox_event(
    session: AsyncSession,
    *,
    aggregate_type: str,
    aggregate_id: str,
    aggregate_version: int,
    envelope: dict[str, Any],
) -> None:
    resolved_tenant = _require_tenant_uuid(
        envelope.get("srttenantid"),
        f"enqueue_outbox_event({envelope.get('type', 'unknown')})",
    )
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
            "tenant_id": resolved_tenant,
            "envelope_json": json.dumps(envelope),
        },
    )


async def run_rmq_consumer(
    *,
    queue_name: str,
    binding_keys: list[str],
    consumer_name: str,
    session_factory: async_sessionmaker[AsyncSession],
    handler: Callable[[dict[str, Any], AsyncSession], Awaitable[None]],
    stop_event: asyncio.Event,
) -> None:
    """Durable RabbitMQ consumer with tenant-scoped idempotent inbox deduplication."""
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
                        tenant_id = _require_tenant_uuid(
                            envelope.get("srttenantid"),
                            f"run_rmq_consumer({consumer_name}:{routing_key})",
                        )
                        require_sig = os.getenv("EVENTS_SIGNING_REQUIRED", "true").lower() == "true"
                        if require_sig and not verify_envelope_signature(envelope):
                            raise ValueError(
                                f"Invalid or missing CloudEvent signature for event {event_id} ({routing_key})"
                            )
                        hdr_tid = (message.headers or {}).get("srt_tenant_id")
                        if hdr_tid is not None and str(hdr_tid) != tenant_id:
                            raise ValueError(
                                f"AMQP header srt_tenant_id ({hdr_tid}) mismatches envelope ({tenant_id})"
                            )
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
                                        ON CONFLICT (tenant_id, consumer_name, event_id) DO NOTHING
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
