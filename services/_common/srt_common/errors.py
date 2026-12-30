"""RFC 9457 Problem+JSON errors and correlation middleware."""

from __future__ import annotations

import logging
import re
import time
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .telemetry import (
    SPAN_KIND_SERVER,
    configure_telemetry,
    emit_span,
    get_current_tenant_id,
    parse_or_create_traceparent,
    record_http_request,
    reset_telemetry_context,
    set_telemetry_context,
    should_emit_http_span,
)

logger = logging.getLogger(__name__)
_CORR_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _safe_correlation_id(raw: str | None) -> str:
    if raw:
        candidate = raw.strip()
        if _CORR_ID_RE.fullmatch(candidate):
            return candidate
    return str(uuid.uuid4())


def _safe_instance(request: Request) -> str:
    route_obj = request.scope.get("route")
    route_path = getattr(route_obj, "path", None)
    return str(route_path) if route_path else "UNMATCHED"


class ProblemError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        title: str,
        detail: str = "",
        errors: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(detail or title)
        self.status = status
        self.code = code
        self.title = title
        self.detail = detail
        self.errors = errors or []


def register_problem_handlers(app: FastAPI, service_name: str) -> None:
    configure_telemetry(app, service_name)

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        corr_id = _safe_correlation_id(request.headers.get("X-Correlation-Id"))
        trace_id, parent_span_id, span_id, flags, span_tp = parse_or_create_traceparent(
            request.headers.get("traceparent")
        )
        request.state.correlation_id = corr_id
        request.state.traceparent = span_tp
        request.state.trace_id = trace_id
        tokens = set_telemetry_context(
            traceparent=span_tp,
            tenant_id=request.headers.get("X-Tenant-Id"),
            correlation_id=corr_id,
        )
        start_mono = time.perf_counter()
        start_ns = time.time_ns()
        status_code = 500
        err_msg = ""
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Correlation-Id"] = corr_id
            response.headers["X-Service-Name"] = service_name
            response.headers["traceparent"] = span_tp
            response.headers["X-Trace-Id"] = trace_id
            return response
        except Exception as exc:
            err_msg = type(exc).__name__
            raise
        finally:
            duration_s = time.perf_counter() - start_mono
            end_ns = time.time_ns()
            route_obj = request.scope.get("route")
            route_path = getattr(route_obj, "path", None) or "UNMATCHED"
            record_http_request(request.method, route_path, status_code, duration_s)
            if should_emit_http_span(request.url.path, status_code):
                emit_span(
                    name=f"{request.method} {route_path}",
                    trace_id=trace_id,
                    span_id=span_id,
                    parent_span_id=parent_span_id,
                    flags=flags,
                    kind=SPAN_KIND_SERVER,
                    start_time_ns=start_ns,
                    end_time_ns=end_ns,
                    attributes={
                        "http.request.method": request.method,
                        "http.route": route_path,
                        "url.path": route_path,
                        "http.response.status_code": status_code,
                        "srt.correlation_id": corr_id,
                        "srt.tenant_id": get_current_tenant_id(),
                    },
                    error=status_code >= 500 or bool(err_msg),
                    error_message=err_msg,
                )
            reset_telemetry_context(tokens)

    @app.exception_handler(ProblemError)
    async def handle_problem_error(request: Request, exc: ProblemError):
        corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        detail = exc.detail if exc.status < 500 else ""
        if exc.status >= 500 and exc.detail:
            logger.warning("[%s] %s (%s): %s", corr_id, exc.code, exc.status, exc.detail)
        return JSONResponse(
            status_code=exc.status,
            media_type="application/problem+json",
            content={
                "type": f"https://srt.bank.example/errors/{exc.code}",
                "title": exc.title,
                "status": exc.status,
                "detail": detail,
                "instance": _safe_instance(request),
                "code": exc.code,
                "correlationId": corr_id,
                "errors": exc.errors,
            },
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException):
        corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        detail = str(exc.detail) if exc.status_code < 500 else "Internal server error"
        if exc.status_code >= 500:
            logger.warning("[%s] HTTP %s: %s", corr_id, exc.status_code, exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content={
                "type": f"https://srt.bank.example/errors/HTTP_{exc.status_code}",
                "title": detail,
                "status": exc.status_code,
                "detail": detail,
                "instance": _safe_instance(request),
                "code": f"HTTP_{exc.status_code}",
                "correlationId": corr_id,
                "errors": [],
            },
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError):
        corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        safe_errors = [
            {
                "field": ".".join(str(p) for p in err.get("loc", []) if p != "body"),
                "type": str(err.get("type", "validation_error")),
                "message": str(err.get("msg", "Invalid value")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            media_type="application/problem+json",
            content={
                "type": "https://srt.bank.example/errors/ERR_VALIDATION_FAILED",
                "title": "Request validation failed",
                "status": 422,
                "detail": "One or more request parameters failed validation.",
                "instance": _safe_instance(request),
                "code": "ERR_VALIDATION_FAILED",
                "correlationId": corr_id,
                "errors": safe_errors,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception):
        corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        logger.exception("[%s] Unhandled error on %s %s", corr_id, request.method, _safe_instance(request))
        return JSONResponse(
            status_code=500,
            media_type="application/problem+json",
            content={
                "type": "https://srt.bank.example/errors/ERR_INTERNAL_SERVER",
                "title": "Internal server error",
                "status": 500,
                "detail": "",
                "instance": _safe_instance(request),
                "code": "ERR_INTERNAL_SERVER",
                "correlationId": corr_id,
                "errors": [],
            },
        )
