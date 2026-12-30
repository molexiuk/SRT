"""Testcontainers tests for Redis tenant-prefixed caches and RabbitMQ CloudEvents outbox/inbox."""

from __future__ import annotations

import json
import pathlib
import uuid

import aio_pika
import jsonschema
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from srt_common.events import EXCHANGE_NAME, build_cloudevent, enqueue_outbox_event
from srt_common.rls import tenant_session

from conftest import REPO_ROOT, TENANT_A, TENANT_B, make_sa_url


async def test_redis_tenant_prefix_isolation(redis_url: str) -> None:
    """Tenant-scoped PDP cache keys do not collide or cross-evict."""
    r = aioredis.from_url(redis_url, decode_responses=True)
    try:
        uid = str(uuid.uuid4())
        key_a = f"srt:ent:{TENANT_A}:u:{uid}"
        key_b = f"srt:ent:{TENANT_B}:u:{uid}"
        await r.set(key_a, json.dumps({"tenantId": TENANT_A, "roleCodes": ["OPS_A"]}), ex=60)
        await r.set(key_b, json.dumps({"tenantId": TENANT_B, "roleCodes": ["OPS_B"]}), ex=60)

        assert json.loads(await r.get(key_a))["tenantId"] == TENANT_A
        assert json.loads(await r.get(key_b))["tenantId"] == TENANT_B

        # Evicting Tenant B leaves Tenant A intact
        keys_b = [k async for k in r.scan_iter(match=f"srt:ent:{TENANT_B}:*")]
        await r.delete(*keys_b)
        assert await r.exists(key_b) == 0
        assert await r.exists(key_a) == 1
    finally:
        await r.aclose()


async def test_cloudevent_outbox_rmq_and_idempotent_inbox(pg_info: dict, rmq_url: str) -> None:
    """build_cloudevent conforms to Draft 2020-12 schema, relays via RabbitMQ, and deduplicates in inbox."""
    schema_path = REPO_ROOT / "contracts" / "events" / "event-envelope.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())

    url = make_sa_url(pg_info, user="svc_request", pw="dev_request_pw", db="request_db")
    eng = create_async_engine(url, pool_pre_ping=True)
    sf = async_sessionmaker(eng, expire_on_commit=False)
    req_id = str(uuid.uuid4())

    env = build_cloudevent(
        source_service="request-service",
        event_type="request.case.created.v1",
        subject=f"request/{req_id}",
        actor_user_id=str(uuid.uuid4()),
        correlation_id=str(uuid.uuid4()),
        tenant_id=TENANT_B,
        aggregate_version=1,
        data={"requestId": req_id, "requestNumber": "SR-TC-0001"},
    )
    validator.validate(env)

    try:
        # Persist in transactional outbox inside tenant_session
        async with tenant_session(sf, TENANT_B) as sess:
            await enqueue_outbox_event(
                sess,
                aggregate_type="request",
                aggregate_id=req_id,
                aggregate_version=1,
                envelope=env,
            )
            await sess.commit()
            sig = (
                await sess.execute(
                    text("SELECT tenant_id FROM outbox_tenant_signals WHERE tenant_id = CAST(:tid AS UUID)"),
                    {"tid": TENANT_B},
                )
            ).scalar()
            assert str(sig) == TENANT_B

        # Publish & consume via real RabbitMQ topic exchange
        conn = await aio_pika.connect_robust(rmq_url)
        try:
            ch = await conn.channel(publisher_confirms=True)
            ex = await ch.declare_exchange(EXCHANGE_NAME, aio_pika.ExchangeType.TOPIC, durable=True)
            q = await ch.declare_queue(f"q.tc.{uuid.uuid4().hex[:8]}", durable=False, auto_delete=True)
            await q.bind(ex, routing_key="request.case.created.v1")
            await ex.publish(
                aio_pika.Message(body=json.dumps(env).encode("utf-8"), content_type="application/json"),
                routing_key="request.case.created.v1",
            )
            incoming = await q.get(timeout=5.0)
            payload = json.loads(incoming.body.decode("utf-8"))
            assert payload["srttenantid"] == TENANT_B
            await incoming.ack()
        finally:
            await conn.close()

        # Verify idempotent inbox deduplication preserves tenant_id
        async with tenant_session(sf, TENANT_B) as sess:
            first = (
                await sess.execute(
                    text(
                        "INSERT INTO inbox_processed_events (event_id, routing_key, consumer_name, tenant_id) "
                        "VALUES (:eid, :rk, 'tc-consumer', CAST(:tid AS UUID)) "
                        "ON CONFLICT (tenant_id, consumer_name, event_id) DO NOTHING RETURNING event_id"
                    ),
                    {"eid": env["id"], "rk": env["type"], "tid": TENANT_B},
                )
            ).fetchone()
            second = (
                await sess.execute(
                    text(
                        "INSERT INTO inbox_processed_events (event_id, routing_key, consumer_name, tenant_id) "
                        "VALUES (:eid, :rk, 'tc-consumer', CAST(:tid AS UUID)) "
                        "ON CONFLICT (tenant_id, consumer_name, event_id) DO NOTHING RETURNING event_id"
                    ),
                    {"eid": env["id"], "rk": env["type"], "tid": TENANT_B},
                )
            ).fetchone()
            await sess.commit()
            assert first is not None
            assert second is None
    finally:
        await eng.dispose()
