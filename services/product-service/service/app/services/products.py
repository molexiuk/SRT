"""Product taxonomy and asset class business logic (tenant-scoped)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_product_event
from app.schemas import CreateProductCmd, PatchProductCmd
from app.serializers import serialize_asset_class, serialize_product

_PATCH_FIELD_MAP = {
    "name": "name",
    "settlementCycle": "settlement_cycle",
    "defaultSettlementVenue": "default_settlement_venue",
    "defaultCcpVenue": "default_ccp_venue",
    "defaultCalendarCode": "default_calendar_code",
    "supportedRequestTypes": "supported_request_types",
    "active": "active",
}


def _is_uuid(val: str) -> bool:
    try:
        uuid.UUID(val)
        return True
    except ValueError:
        return False


def _escape_ilike(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def list_asset_classes(session: AsyncSession, *, tenant_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            text(
                "SELECT code, name, division, description, active FROM asset_classes "
                "WHERE tenant_id = CAST(:tid AS UUID) AND active = TRUE ORDER BY division, code"
            ),
            {"tid": tenant_id},
        )
    ).mappings().all()
    return {"items": [serialize_asset_class(r) for r in rows]}


async def lookup_products(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    asset_class: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    clauses = ["tenant_id = CAST(:tid AS UUID)", "active = TRUE"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if q:
        clauses.append("(product_code ILIKE '%' || :q || '%' ESCAPE '\\' OR name ILIKE '%' || :q || '%' ESCAPE '\\')")
        params["q"] = _escape_ilike(q[:128])
    if asset_class:
        clauses.append("asset_class_code = :ac")
        params["ac"] = asset_class
    rows = (
        await session.execute(
            text(
                f"""
                SELECT product_code, name, asset_class_code, settlement_cycle, default_settlement_venue, default_ccp_venue
                FROM products WHERE {' AND '.join(clauses)} ORDER BY name LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": r["product_code"],
                "label": f"{r['name']} ({r['asset_class_code']} · {r['settlement_cycle']})",
                "meta": {
                    "assetClass": r["asset_class_code"],
                    "settlementCycle": r["settlement_cycle"],
                    "defaultSettlementVenue": r["default_settlement_venue"],
                    "defaultCcpVenue": r["default_ccp_venue"],
                },
            }
            for r in rows
        ]
    }


async def list_products(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    asset_class: str | None = None,
    request_type_code: str | None = None,
    active: bool | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    clauses = ["tenant_id = CAST(:tid AS UUID)"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if q:
        clauses.append("(product_code ILIKE '%' || :q || '%' ESCAPE '\\' OR name ILIKE '%' || :q || '%' ESCAPE '\\')")
        params["q"] = _escape_ilike(q[:128])
    if asset_class:
        clauses.append("asset_class_code = :ac")
        params["ac"] = asset_class
    if request_type_code:
        clauses.append(":rtc = ANY(supported_request_types)")
        params["rtc"] = request_type_code
    if active is not None:
        clauses.append("active = :active")
        params["active"] = active
    rows = (
        await session.execute(
            text(f"SELECT * FROM products WHERE {' AND '.join(clauses)} ORDER BY asset_class_code, name LIMIT :limit"),
            params,
        )
    ).mappings().all()
    return {"items": [serialize_product(r) for r in rows]}


async def get_product(session: AsyncSession, product_id_or_code: str, *, tenant_id: str) -> dict[str, Any]:
    if _is_uuid(product_id_or_code):
        where, ref = "tenant_id = CAST(:tid AS UUID) AND id = :ref", product_id_or_code
    else:
        where, ref = "tenant_id = CAST(:tid AS UUID) AND product_code = :ref", product_id_or_code.upper()
    row = (
        await session.execute(text(f"SELECT * FROM products WHERE {where}"), {"tid": tenant_id, "ref": ref})
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_PRODUCT_NOT_FOUND", "Product not found")
    return serialize_product(row)


async def create_product(session: AsyncSession, body: CreateProductCmd, ctx: AuthContext) -> dict[str, Any]:
    pid = str(uuid.uuid4())
    try:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO products (
                        tenant_id, id, product_code, name, asset_class_code, settlement_cycle,
                        default_settlement_venue, default_ccp_venue, default_calendar_code,
                        supported_request_types, default_sensitivity_tier, default_barrier_tags
                    ) VALUES (
                        CAST(:tid AS UUID), :id, :pcode, :name, :aclass, :cyc, :venue, :ccp, :cal, :rtypes, :sens, :barriers
                    ) RETURNING *
                    """
                ),
                {
                    "tid": ctx.tenant_id,
                    "id": pid,
                    "pcode": body.productCode.upper(),
                    "name": body.name,
                    "aclass": body.assetClassCode.upper(),
                    "cyc": body.settlementCycle,
                    "venue": body.defaultSettlementVenue,
                    "ccp": body.defaultCcpVenue,
                    "cal": body.defaultCalendarCode,
                    "rtypes": body.supportedRequestTypes,
                    "sens": body.defaultSensitivityTier,
                    "barriers": body.defaultBarrierTags,
                },
            )
        ).mappings().one()
        await emit_product_event(
            session,
            event_type="product.record.created.v1",
            product_id=pid,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=1,
            data={"productId": pid, "productCode": row["product_code"], "assetClassCode": row["asset_class_code"]},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(
            409, "ERR_PRODUCT_INVALID_OR_EXISTS", "Product code already exists or assetClassCode is invalid"
        ) from exc
    return serialize_product(row)


async def patch_product(
    session: AsyncSession, product_id: str, body: PatchProductCmd, ctx: AuthContext
) -> dict[str, Any]:
    updates: list[str] = ["row_version = row_version + 1", "updated_at = NOW()"]
    params: dict[str, Any] = {"id": product_id, "tid": ctx.tenant_id}
    raw = body.model_dump(exclude_none=True)
    for key, col in _PATCH_FIELD_MAP.items():
        if key in raw:
            updates.append(f"{col} = :{key}")
            params[key] = raw[key]
    row = (
        await session.execute(
            text(f"UPDATE products SET {', '.join(updates)} WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"),
            params,
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_PRODUCT_NOT_FOUND", "Product not found")
    await emit_product_event(
        session,
        event_type="product.record.updated.v1",
        product_id=product_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["row_version"]),
        data={"productId": product_id, "productCode": row["product_code"], "changedFields": sorted(raw.keys())},
    )
    await session.commit()
    return serialize_product(row)
