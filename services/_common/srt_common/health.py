"""Real dependency-aware liveness & readiness health check helpers for SRT services."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Callable
from urllib.parse import urlparse

from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def _timed_check(coro: Any, timeout: float) -> dict[str, Any]:
    start = time.monotonic()
    try:
        extra = await asyncio.wait_for(coro, timeout=timeout)
        elapsed_ms = round((time.monotonic() - start) * 1000, 1)
        out: dict[str, Any] = {"ok": True, "latencyMs": elapsed_ms}
        if isinstance(extra, dict):
            out.update(extra)
        return out
    except Exception as exc:
        elapsed_ms = round((time.monotonic() - start) * 1000, 1)
        logger.warning("Readiness dependency check failed (%s): %s", type(exc).__name__, exc)
        return {"ok": False, "latencyMs": elapsed_ms, "error": "Dependency check failed"}


async def check_postgres(session_factory: async_sessionmaker[AsyncSession], timeout: float = 1.5) -> dict[str, Any]:
    async def _probe() -> None:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))

    return await _timed_check(_probe(), timeout)


async def check_rabbitmq(
    *,
    rmq_url: str | None = None,
    required_consumers: list[str] | None = None,
    timeout: float = 1.5,
) -> dict[str, Any]:
    url = urlparse(rmq_url or os.getenv("RABBITMQ_URL", "amqp://srt:dev_rmq_password@rabbitmq:5672/"))
    host = url.hostname or "rabbitmq"
    port = url.port or 5672

    async def _tcp_probe() -> dict[str, Any]:
        _reader, writer = await asyncio.open_connection(host, port)
        writer.close()
        await writer.wait_closed()
        return {"brokerReachable": True}

    from .events import get_rmq_state

    result = await _timed_check(_tcp_probe(), timeout)
    state = get_rmq_state()
    result["relayMode"] = "external-worker"
    if required_consumers:
        consumers = {c: bool(state["consumersConnected"].get(c, False)) for c in required_consumers}
        result["consumers"] = consumers
        if not all(consumers.values()):
            result["ok"] = False
            result.setdefault("error", f"Consumer(s) not connected: {[k for k, v in consumers.items() if not v]}")
    return result


async def check_redis(redis_client: Any, timeout: float = 1.5) -> dict[str, Any]:
    if redis_client is None:
        return {"ok": False, "error": "Redis client not initialized"}

    async def _probe() -> None:
        pong = await redis_client.ping()
        if not pong:
            raise RuntimeError("Redis PING returned falsy response")

    return await _timed_check(_probe(), timeout)


async def check_s3_bucket(s3_client: Any, bucket: str, timeout: float = 2.0) -> dict[str, Any]:
    async def _probe() -> dict[str, Any]:
        await asyncio.to_thread(s3_client.head_bucket, Bucket=bucket)
        return {"bucket": bucket}

    return await _timed_check(_probe(), timeout)


async def check_temporal(temporal_client: Any, timeout: float = 2.0) -> dict[str, Any]:
    if temporal_client is None:
        return {"ok": False, "error": "Temporal client not connected"}

    async def _probe() -> None:
        healthy = await temporal_client.service_client.check_health()
        if healthy is False:
            raise RuntimeError("Temporal cluster health RPC returned false")

    return await _timed_check(_probe(), timeout)


def check_sync_condition(fn: Callable[[], Any], *, error_msg: str) -> dict[str, Any]:
    try:
        res = fn()
        if not res:
            return {"ok": False, "error": error_msg}
        return {"ok": True}
    except Exception as exc:
        logger.warning("Readiness sync check failed (%s): %s", type(exc).__name__, exc)
        return {"ok": False, "error": error_msg}


def build_readiness_response(
    *,
    service_name: str,
    version: str,
    checks: dict[str, tuple[bool, dict[str, Any]]],
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build a 200 (ok/degraded) or 503 (unhealthy) readiness JSONResponse.

    Each entry in `checks` maps check_name -> (is_required, check_result_dict).
    """
    required_failed = False
    optional_failed = False
    formatted: dict[str, dict[str, Any]] = {}

    for name, (required, result) in checks.items():
        entry = dict(result)
        if not required:
            entry["optional"] = True
        formatted[name] = entry
        if not entry.get("ok", False):
            if required:
                required_failed = True
            else:
                optional_failed = True

    if required_failed:
        status_text, http_status = "unhealthy", 503
    elif optional_failed:
        status_text, http_status = "degraded", 200
    else:
        status_text, http_status = "ok", 200

    payload: dict[str, Any] = {
        "status": status_text,
        "service": service_name,
        "version": version,
        "checks": formatted,
    }
    if extra:
        payload.update(extra)
    return JSONResponse(status_code=http_status, content=payload)
