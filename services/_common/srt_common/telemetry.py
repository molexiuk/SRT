"""W3C Trace Context propagation, opt-in OTLP/HTTP JSON tracing, and Prometheus /metrics."""

from __future__ import annotations

import atexit
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from contextvars import ContextVar, Token
from typing import Any

from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

logger = logging.getLogger(__name__)

_TRACEPARENT_RE = re.compile(
    r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(?:-.*)?$",
    re.IGNORECASE,
)

SPAN_KIND_SERVER = 2
SPAN_KIND_CLIENT = 3
SPAN_KIND_CONSUMER = 5

_HISTOGRAM_BUCKETS: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1.0,
    2.5,
    5.0,
    10.0,
)

_SKIP_SPAN_PATHS = frozenset({"/health/live", "/health/ready", "/metrics"})

_current_traceparent: ContextVar[str | None] = ContextVar("srt_traceparent", default=None)
_current_tenant_id: ContextVar[str | None] = ContextVar("srt_tenant_id", default=None)
_current_correlation_id: ContextVar[str | None] = ContextVar("srt_correlation_id", default=None)

_metrics_lock = threading.Lock()
_service_name = os.getenv("SERVICE_NAME", "srt-service")
_environment = os.getenv("APP_ENV", "local")

_http_requests_total: dict[tuple[str, str, str], int] = {}
_http_duration_sum: dict[tuple[str, str], float] = {}
_http_duration_count: dict[tuple[str, str], int] = {}
_http_duration_buckets: dict[tuple[str, str, float], int] = {}

_rmq_messages_total: dict[tuple[str, str, str], int] = {}
_rmq_duration_sum: dict[str, float] = {}
_rmq_duration_count: dict[str, int] = {}

_otlp_exported_total: dict[str, int] = {}

_exporter_lock = threading.Lock()
_span_queue: queue.Queue[dict[str, Any]] | None = None
_exporter_started = False
_exporter_endpoint: str | None = None
_last_export_warn_ts = 0.0
_exporter_stop = threading.Event()


def parse_traceparent(header: str | None) -> tuple[str, str, str] | None:
    """Parse a W3C traceparent header into lowercase (trace_id, span_id, flags)."""
    if not header:
        return None
    m = _TRACEPARENT_RE.match(header.strip())
    if not m:
        return None
    version, trace_id, span_id, flags = (g.lower() for g in m.groups())
    if version == "ff":
        return None
    if trace_id == "0" * 32 or span_id == "0" * 16:
        return None
    return trace_id, span_id, flags


def parse_or_create_traceparent(
    header: str | None,
) -> tuple[str, str | None, str, str, str]:
    """Return (trace_id, parent_span_id, span_id, flags, span_traceparent)."""
    parsed = parse_traceparent(header)
    span_id = secrets.token_hex(8)
    if parsed is None:
        trace_id = secrets.token_hex(16)
        parent_span_id: str | None = None
        flags = "01"
    else:
        trace_id, parent_span_id, flags = parsed
    return trace_id, parent_span_id, span_id, flags, f"00-{trace_id}-{span_id}-{flags}"


def new_child_traceparent(parent: str | None) -> str:
    """Mint a child W3C traceparent preserving trace_id and sampling flags."""
    return parse_or_create_traceparent(parent)[4]


def extract_trace_id(header: str | None) -> str | None:
    parsed = parse_traceparent(header)
    return parsed[0] if parsed else None


def is_sampled(flags: str) -> bool:
    try:
        return (int(flags, 16) & 0x01) == 1
    except ValueError:
        return False


def get_current_traceparent() -> str | None:
    return _current_traceparent.get()


def get_current_tenant_id() -> str | None:
    return _current_tenant_id.get()


def get_current_correlation_id() -> str | None:
    return _current_correlation_id.get()


def set_telemetry_context(
    *,
    traceparent: str | None = None,
    tenant_id: str | None = None,
    correlation_id: str | None = None,
) -> tuple[Token[str | None], Token[str | None], Token[str | None]]:
    return (
        _current_traceparent.set(traceparent),
        _current_tenant_id.set(tenant_id),
        _current_correlation_id.set(correlation_id),
    )


def reset_telemetry_context(
    tokens: tuple[Token[str | None], Token[str | None], Token[str | None]],
) -> None:
    _current_traceparent.reset(tokens[0])
    _current_tenant_id.reset(tokens[1])
    _current_correlation_id.reset(tokens[2])


def set_telemetry_tenant(tenant_id: str | None) -> None:
    if tenant_id:
        _current_tenant_id.set(tenant_id)


def _resolve_otlp_traces_url() -> str | None:
    explicit = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
    if explicit:
        return explicit
    base = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip().rstrip("/")
    if not base:
        return None
    if base.endswith("/v1/traces"):
        return base
    return f"{base}/v1/traces"


def _otlp_attr(key: str, value: Any) -> dict[str, Any]:
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _build_otlp_payload(spans: list[dict[str, Any]]) -> bytes:
    body = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _otlp_attr("service.name", _service_name),
                        _otlp_attr("deployment.environment", _environment),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "srt_common.telemetry", "version": "1.0.0"},
                        "spans": spans,
                    }
                ],
            }
        ]
    }
    return json.dumps(body).encode("utf-8")


def _flush_spans(url: str, spans: list[dict[str, Any]]) -> None:
    global _last_export_warn_ts
    payload = _build_otlp_payload(spans)
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            resp.read()
        with _metrics_lock:
            _otlp_exported_total["ok"] = _otlp_exported_total.get("ok", 0) + len(spans)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        with _metrics_lock:
            _otlp_exported_total["error"] = _otlp_exported_total.get("error", 0) + len(spans)
        now = time.monotonic()
        if now - _last_export_warn_ts >= 60.0:
            _last_export_warn_ts = now
            logger.warning("OTLP trace export to %s failed (rate-limited): %s", url, exc)


def _exporter_loop(url: str, q: queue.Queue[dict[str, Any]]) -> None:
    batch: list[dict[str, Any]] = []
    last_flush = time.monotonic()
    while not _exporter_stop.is_set() or not q.empty():
        try:
            item = q.get(timeout=0.5)
            batch.append(item)
        except queue.Empty:
            pass
        if batch and (len(batch) >= 64 or time.monotonic() - last_flush >= 2.0 or _exporter_stop.is_set()):
            _flush_spans(url, batch)
            batch = []
            last_flush = time.monotonic()


def _ensure_exporter() -> None:
    global _span_queue, _exporter_started, _exporter_endpoint
    if _exporter_started:
        return
    url = _resolve_otlp_traces_url()
    if not url:
        return
    with _exporter_lock:
        if _exporter_started:
            return
        _exporter_endpoint = url
        _span_queue = queue.Queue(maxsize=2048)
        thread = threading.Thread(
            target=_exporter_loop,
            args=(url, _span_queue),
            name="srt-otlp-exporter",
            daemon=True,
        )
        thread.start()
        _exporter_started = True
        atexit.register(_shutdown_exporter)


def _shutdown_exporter() -> None:
    _exporter_stop.set()


def emit_span(
    *,
    name: str,
    trace_id: str,
    span_id: str,
    parent_span_id: str | None,
    flags: str,
    kind: int,
    start_time_ns: int,
    end_time_ns: int,
    attributes: dict[str, Any] | None = None,
    error: bool = False,
    error_message: str = "",
) -> None:
    """Enqueue an OTLP span if an OTLP endpoint is configured and trace is sampled."""
    if not _exporter_started or _span_queue is None or not is_sampled(flags):
        return
    span: dict[str, Any] = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": name,
        "kind": kind,
        "startTimeUnixNano": str(start_time_ns),
        "endTimeUnixNano": str(max(end_time_ns, start_time_ns)),
        "attributes": [_otlp_attr(k, v) for k, v in (attributes or {}).items() if v is not None],
        "status": {"code": 2, "message": error_message[:256]} if error else {"code": 1},
    }
    if parent_span_id:
        span["parentSpanId"] = parent_span_id
    try:
        _span_queue.put_nowait(span)
    except queue.Full:
        with _metrics_lock:
            _otlp_exported_total["dropped"] = _otlp_exported_total.get("dropped", 0) + 1


def should_emit_http_span(path: str, status_code: int) -> bool:
    if status_code >= 400:
        return True
    return path not in _SKIP_SPAN_PATHS


def record_http_request(method: str, route: str, status_code: int, duration_s: float) -> None:
    status_class = f"{status_code // 100}xx"
    m = method.upper()
    r = route or "UNMATCHED"
    with _metrics_lock:
        key_c = (m, r, status_class)
        _http_requests_total[key_c] = _http_requests_total.get(key_c, 0) + 1
        key_d = (m, r)
        _http_duration_sum[key_d] = _http_duration_sum.get(key_d, 0.0) + duration_s
        _http_duration_count[key_d] = _http_duration_count.get(key_d, 0) + 1
        for bound in _HISTOGRAM_BUCKETS:
            if duration_s <= bound:
                kb = (m, r, bound)
                _http_duration_buckets[kb] = _http_duration_buckets.get(kb, 0) + 1


def record_rmq_message(consumer: str, routing_key: str, outcome: str, duration_s: float) -> None:
    with _metrics_lock:
        kc = (consumer, routing_key, outcome)
        _rmq_messages_total[kc] = _rmq_messages_total.get(kc, 0) + 1
        _rmq_duration_sum[consumer] = _rmq_duration_sum.get(consumer, 0.0) + duration_s
        _rmq_duration_count[consumer] = _rmq_duration_count.get(consumer, 0) + 1


def _esc(val: str) -> str:
    return val.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_prometheus_metrics() -> str:
    lines: list[str] = [
        "# HELP srt_service_info Service build/runtime metadata.",
        "# TYPE srt_service_info gauge",
        f'srt_service_info{{service="{_esc(_service_name)}",environment="{_esc(_environment)}"}} 1',
    ]
    with _metrics_lock:
        if _http_requests_total:
            lines.append("# HELP srt_http_requests_total Total HTTP requests handled.")
            lines.append("# TYPE srt_http_requests_total counter")
            for (method, route, status_class), count in sorted(_http_requests_total.items()):
                lines.append(
                    f'srt_http_requests_total{{service="{_esc(_service_name)}",method="{_esc(method)}",route="{_esc(route)}",status_class="{_esc(status_class)}"}} {count}'
                )
        if _http_duration_count:
            lines.append("# HELP srt_http_request_duration_seconds HTTP request latency in seconds.")
            lines.append("# TYPE srt_http_request_duration_seconds histogram")
            for (method, route), count in sorted(_http_duration_count.items()):
                base = f'service="{_esc(_service_name)}",method="{_esc(method)}",route="{_esc(route)}"'
                for bound in _HISTOGRAM_BUCKETS:
                    bcount = _http_duration_buckets.get((method, route, bound), 0)
                    lines.append(f'srt_http_request_duration_seconds_bucket{{{base},le="{bound}"}} {bcount}')
                lines.append(f'srt_http_request_duration_seconds_bucket{{{base},le="+Inf"}} {count}')
                lines.append(f"srt_http_request_duration_seconds_sum{{{base}}} {_http_duration_sum[(method, route)]:.6f}")
                lines.append(f"srt_http_request_duration_seconds_count{{{base}}} {count}")
        if _rmq_messages_total:
            lines.append("# HELP srt_rmq_messages_total Total RabbitMQ messages consumed.")
            lines.append("# TYPE srt_rmq_messages_total counter")
            for (consumer, routing_key, outcome), count in sorted(_rmq_messages_total.items()):
                lines.append(
                    f'srt_rmq_messages_total{{service="{_esc(_service_name)}",consumer="{_esc(consumer)}",routing_key="{_esc(routing_key)}",outcome="{_esc(outcome)}"}} {count}'
                )
            lines.append("# HELP srt_rmq_message_duration_seconds RabbitMQ message processing latency in seconds.")
            lines.append("# TYPE srt_rmq_message_duration_seconds summary")
            for consumer, count in sorted(_rmq_duration_count.items()):
                lines.append(
                    f'srt_rmq_message_duration_seconds_sum{{service="{_esc(_service_name)}",consumer="{_esc(consumer)}"}} {_rmq_duration_sum[consumer]:.6f}'
                )
                lines.append(
                    f'srt_rmq_message_duration_seconds_count{{service="{_esc(_service_name)}",consumer="{_esc(consumer)}"}} {count}'
                )
        if _otlp_exported_total:
            lines.append("# HELP srt_traces_exported_total OTLP spans exported/failed/dropped.")
            lines.append("# TYPE srt_traces_exported_total counter")
            for outcome, count in sorted(_otlp_exported_total.items()):
                lines.append(
                    f'srt_traces_exported_total{{service="{_esc(_service_name)}",outcome="{_esc(outcome)}"}} {count}'
                )
    return "\n".join(lines) + "\n"


def configure_telemetry(app: FastAPI, service_name: str) -> None:
    """Configure service telemetry metadata, optional OTLP exporter, and /metrics route."""
    global _service_name, _environment
    _service_name = service_name
    _environment = os.getenv("APP_ENV", "local")
    _ensure_exporter()

    if getattr(app.state, "_srt_metrics_installed", False):
        return
    app.state._srt_metrics_installed = True

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(
            content=render_prometheus_metrics(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
