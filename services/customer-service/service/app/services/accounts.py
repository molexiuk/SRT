"""Customer account lookup, CRUD, and crosswalk services (tenant-scoped)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.events import emit_customer_event, insert_ext_ref, is_uuid, load_ext_refs
from app.schemas import CreateAccountCmd, ExternalRefInput, PatchAccountCmd
from app.serializers import serialize_account, serialize_customer

_PATCH_MAP = {
    "accountName": "account_name",
    "custodianBic": "custodian_bic",
    "status": "status",
    "active": "active",
}


async def lookup_accounts(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    customer_code: str | None = None,
    account_type: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    clauses = ["a.tenant_id = CAST(:tid AS UUID)", "c.tenant_id = CAST(:tid AS UUID)", "a.active = TRUE"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if customer_code:
        clauses.append("c.customer_code = :ccode")
        params["ccode"] = customer_code
    if account_type:
        clauses.append("a.account_type = :atype")
        params["atype"] = account_type
    if q:
        clauses.append(
            """(
                a.account_code ILIKE '%' || :q || '%'
                OR a.account_name ILIKE '%' || :q || '%'
                OR COALESCE(a.currency,'') ILIKE '%' || :q || '%'
                OR a.account_type ILIKE '%' || :q || '%'
                OR c.customer_code ILIKE '%' || :q || '%'
                OR c.display_name ILIKE '%' || :q || '%'
                OR COALESCE(c.short_name,'') ILIKE '%' || :q || '%'
                OR COALESCE(c.lei,'') ILIKE '%' || :q || '%'
                OR EXISTS (
                    SELECT 1 FROM customer_external_refs er
                    WHERE er.tenant_id = CAST(:tid AS UUID)
                      AND (
                          (er.entity_kind = 'ACCOUNT' AND er.entity_id = a.id)
                          OR (er.entity_kind = 'CUSTOMER' AND er.entity_id = c.id)
                      ) AND er.external_id ILIKE '%' || :q || '%'
                )
            )"""
        )
        params["q"] = q
    rows = (
        await session.execute(
            text(
                f"""
                SELECT a.account_code, a.account_name, a.account_type, a.currency, a.status,
                       c.customer_code, c.customer_kind, c.display_name, c.lei, c.kyc_status
                FROM customer_accounts a JOIN customers c ON c.id = a.customer_id
                WHERE {' AND '.join(clauses)} ORDER BY c.display_name, a.account_code LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()
    return {
        "items": [
            {
                "value": r["account_code"],
                "label": f"{r['display_name']} · {r['account_code']} — {r['account_name']}"
                + (f" ({r['currency'].strip()} · {r['account_type']})" if r["currency"] else f" ({r['account_type']})"),
                "meta": {
                    "accountName": r["account_name"],
                    "accountType": r["account_type"],
                    "currency": r["currency"].strip() if r["currency"] else None,
                    "status": r["status"],
                    "customerCode": r["customer_code"],
                    "customerKind": r["customer_kind"],
                    "customerName": r["display_name"],
                    "lei": r["lei"],
                    "kycStatus": r["kyc_status"],
                },
            }
            for r in rows
        ]
    }


async def list_accounts(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    customer_id: str | None = None,
    customer_code: str | None = None,
    account_type: str | None = None,
    status: str | None = None,
    active: bool | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    clauses = ["a.tenant_id = CAST(:tid AS UUID)", "c.tenant_id = CAST(:tid AS UUID)"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if q:
        clauses.append("(a.account_code ILIKE '%' || :q || '%' OR a.account_name ILIKE '%' || :q || '%')")
        params["q"] = q
    if customer_id:
        clauses.append("a.customer_id = :cid")
        params["cid"] = customer_id
    if customer_code:
        clauses.append("c.customer_code = :ccode")
        params["ccode"] = customer_code
    if account_type:
        clauses.append("a.account_type = :atype")
        params["atype"] = account_type
    if status:
        clauses.append("a.status = :st")
        params["st"] = status
    if active is not None:
        clauses.append("a.active = :active")
        params["active"] = active
    rows = (
        await session.execute(
            text(
                f"""
                SELECT a.* FROM customer_accounts a
                JOIN customers c ON c.id = a.customer_id
                WHERE {' AND '.join(clauses)} ORDER BY a.account_code LIMIT :limit
                """
            ),
            params,
        )
    ).mappings().all()
    return {"items": [serialize_account(r) for r in rows]}


async def get_account(session: AsyncSession, account_id_or_code: str, *, tenant_id: str) -> dict[str, Any]:
    if is_uuid(account_id_or_code):
        where, ref = "tenant_id = CAST(:tid AS UUID) AND id = :ref", account_id_or_code
    else:
        where, ref = "tenant_id = CAST(:tid AS UUID) AND account_code = :ref", account_id_or_code.upper()
    row = (
        await session.execute(text(f"SELECT * FROM customer_accounts WHERE {where}"), {"tid": tenant_id, "ref": ref})
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_ACCOUNT_NOT_FOUND", "Account not found")
    aid = str(row["id"])
    owner = (
        await session.execute(
            text("SELECT * FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": str(row["customer_id"]), "tid": tenant_id},
        )
    ).mappings().first()
    refs = await load_ext_refs(session, "ACCOUNT", aid, tenant_id=tenant_id)
    out = serialize_account(row, external_refs=refs)
    if owner:
        out["ownerCustomer"] = serialize_customer(owner)
    return out


async def create_account(session: AsyncSession, body: CreateAccountCmd, ctx: AuthContext) -> dict[str, Any]:
    aid = str(uuid.uuid4())
    try:
        owner = (
            await session.execute(
                text("SELECT id FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": body.customerId, "tid": ctx.tenant_id},
            )
        ).mappings().first()
        if not owner:
            raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Owner customer not found")
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO customer_accounts (
                        tenant_id, id, account_code, customer_id, account_name, account_type, currency,
                        legal_entity_id, custodian_bic, masked_account_number, status, sensitivity_tier
                    ) VALUES (
                        CAST(:tid AS UUID), :id, :acode, :cid, :aname, :atype, :ccy, :le_id, :bic, :masked, :status, :sens
                    ) RETURNING *
                    """
                ),
                {
                    "tid": ctx.tenant_id, "id": aid, "acode": body.accountCode.upper(), "cid": body.customerId,
                    "aname": body.accountName, "atype": body.accountType,
                    "ccy": body.currency.upper() if body.currency else None,
                    "le_id": body.legalEntityId, "bic": body.custodianBic,
                    "masked": body.maskedAccountNumber, "status": body.status, "sens": body.sensitivityTier,
                },
            )
        ).mappings().one()
        refs_out = [
            await insert_ext_ref(session, tenant_id=ctx.tenant_id, entity_kind="ACCOUNT", entity_id=aid, ref=eref)
            for eref in body.externalRefs
        ]
        await emit_customer_event(
            session,
            event_type="customer.account.created.v1",
            aggregate_type="account",
            aggregate_id=aid,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=1,
            data={"accountId": aid, "accountCode": row["account_code"], "customerId": body.customerId, "accountType": row["account_type"]},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_ACCOUNT_EXISTS", "Duplicate accountCode or master-system external reference") from exc
    return serialize_account(row, external_refs=refs_out)


async def patch_account(
    session: AsyncSession, account_id: str, body: PatchAccountCmd, ctx: AuthContext
) -> dict[str, Any]:
    updates: list[str] = ["row_version = row_version + 1", "updated_at = NOW()"]
    params: dict[str, Any] = {"id": account_id, "tid": ctx.tenant_id}
    raw = body.model_dump(exclude_none=True)
    for key, col in _PATCH_MAP.items():
        if key in raw:
            updates.append(f"{col} = :{key}")
            params[key] = raw[key]
    row = (
        await session.execute(
            text(f"UPDATE customer_accounts SET {', '.join(updates)} WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"),
            params,
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_ACCOUNT_NOT_FOUND", "Account not found")
    await emit_customer_event(
        session,
        event_type="customer.account.updated.v1",
        aggregate_type="account",
        aggregate_id=account_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["row_version"]),
        data={"accountId": account_id, "accountCode": row["account_code"], "changedFields": sorted(raw.keys())},
    )
    await session.commit()
    return serialize_account(row)


async def link_account_external_ref(
    session: AsyncSession, account_id: str, body: ExternalRefInput, ctx: AuthContext
) -> dict[str, Any]:
    try:
        exists = (
            await session.execute(
                text("SELECT id, row_version FROM customer_accounts WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": account_id, "tid": ctx.tenant_id},
            )
        ).mappings().first()
        if not exists:
            raise ProblemError(404, "ERR_ACCOUNT_NOT_FOUND", "Account not found")
        ref_out = await insert_ext_ref(session, tenant_id=ctx.tenant_id, entity_kind="ACCOUNT", entity_id=account_id, ref=body)
        await emit_customer_event(
            session,
            event_type="customer.external_ref.linked.v1",
            aggregate_type="account",
            aggregate_id=account_id,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=int(exists["row_version"]),
            data={"accountId": account_id, "masterSystem": ref_out["masterSystem"], "externalId": ref_out["externalId"]},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_EXTERNAL_REF_EXISTS", "That master-system externalId is already linked") from exc
    return ref_out
