"""RFC 9457 Problem+JSON errors and correlation middleware."""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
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
        corr_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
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
            err_msg = str(exc)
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
                        "url.path": request.url.path,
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
        return JSONResponse(
            status_code=exc.status,
            media_type="application/problem+json",
            content={
                "type": f"https://srt.bank.example/errors/{exc.code}",
                "title": exc.title,
                "status": exc.status,
                "detail": exc.detail,
                "instance": str(request.url.path),
                "code": exc.code,
                "correlationId": corr_id,
                "errors": exc.errors,
            },
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException):
        corr_id = getattr(request.state, "correlation_id", str(uuid.uuid4()))
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content={
                "type": f"https://srt.bank.example/errors/HTTP_{exc.status_code}",
                "title": str(exc.detail),
                "status": exc.status_code,
                "detail": str(exc.detail),
                "instance": str(request.url.path),
                "code": f"HTTP_{exc.status_code}",
                "correlationId": corr_id,
                "errors": [],
            },
        )
