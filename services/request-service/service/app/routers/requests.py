"""Service request HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Response

from srt_common.auth import AuthContext, require_auth
from srt_common.errors import ProblemError
from srt_common.rls import tenant_session

from app.db import SessionLocal
from app.schemas import CommentCmd, CreateRequestCmd, LinkCmd, PatchRequestCmd, ReassignCmd, StatusCmd
from app.services import requests as svc

router = APIRouter(prefix="/v1/requests", tags=["requests"])


@router.get("")
async def list_requests(
    view: str = Query(default="my_queues"),
    ownerQueueId: str | None = Query(default=None),
    requestTypeCode: str | None = Query(default=None),
    accountCode: str | None = Query(default=None),
    tradeId: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_requests(
            session,
            ctx,
            view=view,
            owner_queue_id=ownerQueueId,
            request_type_code=requestTypeCode,
            account_code=accountCode,
            trade_id=tradeId,
            q=q,
            limit=limit,
        )


@router.post("", status_code=201)
async def create_request(
    body: CreateRequestCmd,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(require_auth),
):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        result = await svc.create_request(session, body, idempotency_key, ctx)
    response.headers["ETag"] = f'"{result["rowVersion"]}"'
    return result


@router.get("/{request_id}")
async def get_request(request_id: str, response: Response, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        result, ver = await svc.get_request(session, request_id, ctx)
    response.headers["ETag"] = f'"{ver}"'
    return result


@router.patch("/{request_id}")
async def patch_request(
    request_id: str,
    body: PatchRequestCmd,
    response: Response,
    if_match: str | None = Header(default=None, alias="If-Match"),
    ctx: AuthContext = Depends(require_auth),
):
    if not if_match or not if_match.strip():
        raise ProblemError(428, "ERR_PRECONDITION_REQUIRED", "If-Match header is required")
    try:
        expected_ver = int(if_match.strip().strip('"'))
    except ValueError as exc:
        raise ProblemError(400, "ERR_INVALID_IF_MATCH", "If-Match must be a quoted integer version") from exc
    if expected_ver < 1:
        raise ProblemError(400, "ERR_INVALID_IF_MATCH", "If-Match version must be positive")
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        result, ver = await svc.patch_request(session, request_id, body, expected_ver, ctx)
    response.headers["ETag"] = f'"{ver}"'
    return result


@router.post("/{request_id}/submit")
async def submit_request(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.submit_request(session, request_id, ctx)


@router.post("/{request_id}/claim")
async def claim_request(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.claim_request(session, request_id, ctx)


@router.post("/{request_id}/reassign")
async def reassign_request(request_id: str, body: ReassignCmd, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.reassign_request(session, request_id, body, ctx)


@router.post("/{request_id}/accept-handoff")
async def accept_handoff(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.accept_handoff(session, request_id, ctx)


@router.post("/{request_id}/status")
async def transition_status(request_id: str, body: StatusCmd, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.transition_status(session, request_id, body, ctx)


@router.get("/{request_id}/assignment-history")
async def assignment_history(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_assignment_history(session, request_id, ctx)


@router.get("/{request_id}/comments")
async def list_comments(request_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_comments(session, request_id, ctx)


@router.post("/{request_id}/comments", status_code=201)
async def add_comment(request_id: str, body: CommentCmd, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.add_comment(session, request_id, body, ctx)


@router.post("/{request_id}/links", status_code=201)
async def add_link(request_id: str, body: LinkCmd, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.add_link(session, request_id, body, ctx)
