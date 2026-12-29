"""Versioned form schema routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from srt_common.auth import AuthContext, require_auth
from srt_common.rls import tenant_session

from app.db import SessionLocal, pdp
from app.schemas import FormSchemaDraftReq, FormSchemaUpdateReq, PublishVersionReq, ValidateReq
from app.services import form_schemas as svc

router = APIRouter(prefix="/v1/form-schemas", tags=["form-schemas"])


@router.get("")
async def list_form_schemas(requestTypeCode: str = Query(...), ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.list_form_schemas(session, requestTypeCode, tenant_id=ctx.tenant_id)


@router.post("", status_code=201)
async def create_form_schema_draft(body: FormSchemaDraftReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.create_form_schema_draft(session, body, ctx)


@router.put("/{version_id}")
async def update_form_schema_draft(version_id: str, body: FormSchemaUpdateReq, ctx: AuthContext = Depends(require_auth)):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.update_form_schema_draft(session, version_id, body, ctx)


@router.post("/{version_id}/publish")
async def publish_form_schema(
    version_id: str, body: PublishVersionReq | None = None, ctx: AuthContext = Depends(require_auth)
):
    await pdp.check(ctx, "catalog:config:author", {"type": "CATALOG"})
    activate = True if body is None else body.activate
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.publish_form_schema(session, version_id, activate, ctx)


@router.get("/{version_id}")
async def get_form_schema(version_id: str, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.get_form_schema(session, version_id, tenant_id=ctx.tenant_id)


@router.post("/{version_id}/validate")
async def validate_form_payload(version_id: str, body: ValidateReq, ctx: AuthContext = Depends(require_auth)):
    async with tenant_session(SessionLocal, ctx.tenant_id) as session:
        return await svc.validate_form_payload(session, version_id, body, tenant_id=ctx.tenant_id)
