"""RFC 9457 Problem+JSON errors and correlation middleware."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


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
    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        corr_id = request.headers.get("X-Correlation-Id") or str(uuid.uuid4())
        request.state.correlation_id = corr_id
        response = await call_next(request)
        response.headers["X-Correlation-Id"] = corr_id
        response.headers["X-Service-Name"] = service_name
        return response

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
