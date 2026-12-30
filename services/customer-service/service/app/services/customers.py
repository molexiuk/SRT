"""Customer (institution & individual), contact, crosswalk, and hydration services (tenant-scoped)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext
from srt_common.errors import ProblemError

from app.adapters import master_adapter
from app.events import emit_customer_event, insert_ext_ref, is_uuid, load_ext_refs
from app.schemas import CreateContactCmd, CreateCustomerCmd, ExternalRefInput, PatchCustomerCmd
from app.serializers import serialize_account, serialize_contact, serialize_customer, serialize_ext_ref

_PATCH_MAP = {
    "displayName": "display_name",
    "shortName": "short_name",
    "tier": "tier",
    "kycStatus": "kyc_status",
    "rmOwnerName": "rm_owner_name",
    "primaryEmail": "primary_email",
    "active": "active",
}


def _escape_ilike(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


async def lookup_customers(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    kind: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    clauses = ["tenant_id = CAST(:tid AS UUID)", "active = TRUE"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if kind:
        clauses.append("customer_kind = :kind")
        params["kind"] = kind
    if q:
        clauses.append(
            """(
                customer_code ILIKE '%' || :q || '%' ESCAPE '\\'
                OR display_name ILIKE '%' || :q || '%' ESCAPE '\\'
                OR COALESCE(lei,'') ILIKE '%' || :q || '%' ESCAPE '\\'
                OR EXISTS (
                    SELECT 1 FROM customer_external_refs er
                    WHERE er.tenant_id = CAST(:tid AS UUID)
                      AND er.entity_kind = 'CUSTOMER' AND er.entity_id = customers.id
                      AND er.external_id ILIKE '%' || :q || '%' ESCAPE '\\'
                )
            )"""
        )
        params["q"] = _escape_ilike(q[:128])
    rows = (
        await session.execute(
            text(
                f"SELECT customer_code, customer_kind, display_name, lei, tier, kyc_status, jurisdiction "
                f"FROM customers WHERE {' AND '.join(clauses)} ORDER BY display_name LIMIT :limit"
            ),
            params,
        )
    ).mappings().all()
    items = []
    for r in rows:
        if r["lei"]:
            label = f"{r['display_name']} (LEI: {r['lei']})"
        elif r["customer_kind"] == "INDIVIDUAL":
            label = f"{r['display_name']} (Individual)"
        else:
            label = r["display_name"]
        items.append(
            {
                "value": r["customer_code"],
                "label": label,
                "meta": {
                    "customerKind": r["customer_kind"],
                    "tier": r["tier"],
                    "kycStatus": r["kyc_status"],
                    "lei": r["lei"],
                    "jurisdiction": r["jurisdiction"],
                },
            }
        )
    return {"items": items}


async def resolve_external_ref(
    session: AsyncSession, *, tenant_id: str, master_system: str, external_id: str
) -> dict[str, Any]:
    ref = (
        await session.execute(
            text(
                "SELECT * FROM customer_external_refs "
                "WHERE tenant_id = CAST(:tid AS UUID) AND UPPER(master_system) = UPPER(:ms) AND external_id = :eid"
            ),
            {"tid": tenant_id, "ms": master_system, "eid": external_id},
        )
    ).mappings().first()
    if not ref:
        raise ProblemError(
            404, "ERR_EXTERNAL_REF_NOT_FOUND", "No indexed customer or account matches that master-system ID"
        )
    entity_id = str(ref["entity_id"])
    if ref["entity_kind"] == "CUSTOMER":
        crow = (
            await session.execute(
                text("SELECT * FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": entity_id, "tid": tenant_id},
            )
        ).mappings().first()
        if not crow:
            raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Indexed customer record missing")
        refs = await load_ext_refs(session, "CUSTOMER", entity_id, tenant_id=tenant_id)
        accts = (
            await session.execute(
                text(
                    "SELECT * FROM customer_accounts "
                    "WHERE tenant_id = CAST(:tid AS UUID) AND customer_id = :cid AND active = TRUE "
                    "ORDER BY account_code"
                ),
                {"tid": tenant_id, "cid": entity_id},
            )
        ).mappings().all()
        return {
            "entityKind": "CUSTOMER",
            "matchedRef": serialize_ext_ref(ref),
            "customer": serialize_customer(crow, accounts=[serialize_account(a) for a in accts], external_refs=refs),
        }

    arow = (
        await session.execute(
            text("SELECT * FROM customer_accounts WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": entity_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not arow:
        raise ProblemError(404, "ERR_ACCOUNT_NOT_FOUND", "Indexed account record missing")
    crow = (
        await session.execute(
            text("SELECT * FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": str(arow["customer_id"]), "tid": tenant_id},
        )
    ).mappings().first()
    refs = await load_ext_refs(session, "ACCOUNT", entity_id, tenant_id=tenant_id)
    return {
        "entityKind": "ACCOUNT",
        "matchedRef": serialize_ext_ref(ref),
        "account": serialize_account(arow, external_refs=refs),
        "ownerCustomer": serialize_customer(crow) if crow else None,
    }


async def list_customers(
    session: AsyncSession,
    *,
    tenant_id: str,
    q: str | None = None,
    kind: str | None = None,
    tier: str | None = None,
    kyc_status: str | None = None,
    active: bool | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    clauses = ["tenant_id = CAST(:tid AS UUID)"]
    params: dict[str, Any] = {"tid": tenant_id, "limit": limit}
    if q:
        clauses.append("(customer_code ILIKE '%' || :q || '%' ESCAPE '\\' OR display_name ILIKE '%' || :q || '%' ESCAPE '\\' OR COALESCE(lei,'') ILIKE '%' || :q || '%' ESCAPE '\\')")
        params["q"] = _escape_ilike(q[:128])
    if kind:
        clauses.append("customer_kind = :kind")
        params["kind"] = kind
    if tier:
        clauses.append("tier = :tier")
        params["tier"] = tier
    if kyc_status:
        clauses.append("kyc_status = :kyc")
        params["kyc"] = kyc_status
    if active is not None:
        clauses.append("active = :active")
        params["active"] = active
    rows = (
        await session.execute(
            text(f"SELECT * FROM customers WHERE {' AND '.join(clauses)} ORDER BY customer_kind, display_name LIMIT :limit"),
            params,
        )
    ).mappings().all()
    return {"items": [serialize_customer(r) for r in rows]}


async def get_customer(session: AsyncSession, customer_id_or_code: str, *, tenant_id: str) -> dict[str, Any]:
    if is_uuid(customer_id_or_code):
        where, ref = "tenant_id = CAST(:tid AS UUID) AND id = :ref", customer_id_or_code
    else:
        where, ref = "tenant_id = CAST(:tid AS UUID) AND customer_code = :ref", customer_id_or_code.upper()
    row = (
        await session.execute(text(f"SELECT * FROM customers WHERE {where}"), {"tid": tenant_id, "ref": ref})
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Customer not found")
    cid = str(row["id"])
    contacts = (
        await session.execute(
            text(
                "SELECT * FROM customer_contacts "
                "WHERE tenant_id = CAST(:tid AS UUID) AND customer_id = :cid AND active = TRUE "
                "ORDER BY full_name"
            ),
            {"tid": tenant_id, "cid": cid},
        )
    ).mappings().all()
    accts = (
        await session.execute(
            text(
                "SELECT * FROM customer_accounts "
                "WHERE tenant_id = CAST(:tid AS UUID) AND customer_id = :cid AND active = TRUE "
                "ORDER BY account_code"
            ),
            {"tid": tenant_id, "cid": cid},
        )
    ).mappings().all()
    refs = await load_ext_refs(session, "CUSTOMER", cid, tenant_id=tenant_id)
    return serialize_customer(
        row,
        contacts=[serialize_contact(c) for c in contacts],
        accounts=[serialize_account(a) for a in accts],
        external_refs=refs,
    )


async def create_customer(session: AsyncSession, body: CreateCustomerCmd, ctx: AuthContext) -> dict[str, Any]:
    cid = str(uuid.uuid4())
    try:
        row = (
            await session.execute(
                text(
                    """
                    INSERT INTO customers (
                        tenant_id, id, customer_code, customer_kind, display_name, short_name, client_type, tier,
                        lei, kyc_status, jurisdiction, primary_legal_entity_id, rm_owner_name,
                        primary_email, parent_customer_id, sensitivity_tier
                    ) VALUES (
                        CAST(:tid AS UUID), :id, :code, :kind, :dname, :sname, :ctype, :tier,
                        :lei, :kyc, :jur, :le_id, :rm, :email, :parent_id, :sens
                    ) RETURNING *
                    """
                ),
                {
                    "tid": ctx.tenant_id, "id": cid, "code": body.customerCode.upper(), "kind": body.customerKind,
                    "dname": body.displayName, "sname": body.shortName, "ctype": body.clientType,
                    "tier": body.tier, "lei": body.lei, "kyc": body.kycStatus, "jur": body.jurisdiction,
                    "le_id": body.primaryLegalEntityId, "rm": body.rmOwnerName,
                    "email": body.primaryEmail, "parent_id": body.parentCustomerId, "sens": body.sensitivityTier,
                },
            )
        ).mappings().one()
        refs_out = [
            await insert_ext_ref(session, tenant_id=ctx.tenant_id, entity_kind="CUSTOMER", entity_id=cid, ref=eref)
            for eref in body.externalRefs
        ]
        await emit_customer_event(
            session,
            event_type="customer.record.created.v1",
            aggregate_type="customer",
            aggregate_id=cid,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=1,
            data={"customerId": cid, "customerCode": row["customer_code"], "customerKind": row["customer_kind"], "kycStatus": row["kyc_status"]},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_CUSTOMER_EXISTS", "Duplicate customerCode, LEI, or master-system external reference") from exc
    return serialize_customer(row, contacts=[], accounts=[], external_refs=refs_out)


async def patch_customer(
    session: AsyncSession, customer_id: str, body: PatchCustomerCmd, ctx: AuthContext
) -> dict[str, Any]:
    updates: list[str] = ["row_version = row_version + 1", "updated_at = NOW()"]
    params: dict[str, Any] = {"id": customer_id, "tid": ctx.tenant_id}
    raw = body.model_dump(exclude_none=True)
    for key, col in _PATCH_MAP.items():
        if key in raw:
            updates.append(f"{col} = :{key}")
            params[key] = raw[key]
    row = (
        await session.execute(
            text(f"UPDATE customers SET {', '.join(updates)} WHERE id = :id AND tenant_id = CAST(:tid AS UUID) RETURNING *"),
            params,
        )
    ).mappings().first()
    if not row:
        raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Customer not found")
    await emit_customer_event(
        session,
        event_type="customer.record.updated.v1",
        aggregate_type="customer",
        aggregate_id=customer_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(row["row_version"]),
        data={"customerId": customer_id, "customerCode": row["customer_code"], "changedFields": sorted(raw.keys())},
    )
    await session.commit()
    return serialize_customer(row)


async def add_contact(
    session: AsyncSession, customer_id: str, body: CreateContactCmd, ctx: AuthContext
) -> dict[str, Any]:
    exists = (
        await session.execute(
            text("SELECT id, row_version FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": customer_id, "tid": ctx.tenant_id},
        )
    ).mappings().first()
    if not exists:
        raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Customer not found")
    ctid = str(uuid.uuid4())
    row = (
        await session.execute(
            text(
                "INSERT INTO customer_contacts (tenant_id, id, customer_id, full_name, email, role_label, authorized_signatory, callback_verified) "
                "VALUES (CAST(:tid AS UUID), :id, :cid, :fn, :em, :rl, :sig, :cb) RETURNING *"
            ),
            {"tid": ctx.tenant_id, "id": ctid, "cid": customer_id, "fn": body.fullName, "em": body.email, "rl": body.roleLabel, "sig": body.authorizedSignatory, "cb": body.callbackVerified},
        )
    ).mappings().one()
    await emit_customer_event(
        session,
        event_type="customer.contact.added.v1",
        aggregate_type="customer",
        aggregate_id=customer_id,
        actor_user_id=ctx.user_id,
        correlation_id=ctx.correlation_id,
        tenant_id=ctx.tenant_id,
        aggregate_version=int(exists["row_version"]),
        data={"customerId": customer_id, "contactId": ctid, "roleLabel": body.roleLabel, "authorizedSignatory": body.authorizedSignatory, "callbackVerified": body.callbackVerified},
    )
    await session.commit()
    return serialize_contact(row)


async def link_customer_external_ref(
    session: AsyncSession, customer_id: str, body: ExternalRefInput, ctx: AuthContext
) -> dict[str, Any]:
    try:
        exists = (
            await session.execute(
                text("SELECT id, row_version FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
                {"id": customer_id, "tid": ctx.tenant_id},
            )
        ).mappings().first()
        if not exists:
            raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Customer not found")
        ref_out = await insert_ext_ref(session, tenant_id=ctx.tenant_id, entity_kind="CUSTOMER", entity_id=customer_id, ref=body)
        await emit_customer_event(
            session,
            event_type="customer.external_ref.linked.v1",
            aggregate_type="customer",
            aggregate_id=customer_id,
            actor_user_id=ctx.user_id,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=int(exists["row_version"]),
            data={"customerId": customer_id, "masterSystem": ref_out["masterSystem"], "externalId": ref_out["externalId"]},
        )
        await session.commit()
    except IntegrityError as exc:
        raise ProblemError(409, "ERR_EXTERNAL_REF_EXISTS", "That master-system externalId is already linked") from exc
    return ref_out


async def hydrate_customer(session: AsyncSession, customer_id: str, *, tenant_id: str) -> dict[str, Any]:
    crow = (
        await session.execute(
            text("SELECT customer_code FROM customers WHERE id = :id AND tenant_id = CAST(:tid AS UUID)"),
            {"id": customer_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not crow:
        raise ProblemError(404, "ERR_CUSTOMER_NOT_FOUND", "Customer not found")
    refs = await load_ext_refs(session, "CUSTOMER", customer_id, tenant_id=tenant_id)
    result = await master_adapter.hydrate(crow["customer_code"], refs)
    return {**result, "externalRefs": refs}
