"""Versioned workflow DAG template routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import PublishVersionReq, WorkflowDraftReq, WorkflowUpdateReq
from app.services import workflow_templates as svc

router = APIRouter(prefix="/v1/workflow-templates", tags=["workflow-templates"])


@router.get("")
async def list_workflow_templates(requestTypeCode: str = Query(...), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_workflow_templates(session, requestTypeCode, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_workflow_template_draft(body: WorkflowDraftReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_workflow_template_draft(session, body, ctx)


@router.put("/{version_id}")
async def update_workflow_template_draft(
    version_id: str, body: WorkflowUpdateReq, ctx: AuthContext = Depends(require_auth)
):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_workflow_template_draft(session, version_id, body, ctx)


@router.post("/{version_id}/publish")
async def publish_workflow_template(
    version_id: str, body: PublishVersionReq | None = None, ctx: AuthContext = Depends(require_auth)
):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    activate = True if body is None else body.activate
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.publish_workflow_template(session, version_id, activate, ctx)


@router.get("/{version_id}")
async def get_workflow_template(version_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_workflow_template(session, version_id, tenant_id=ctx.tenant_id)
