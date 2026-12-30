"""Database setup and idempotent seeding for customer-service."""

from __future__ import annotations

import json
import pathlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations
from srt_common.pdp_client import EntitlementClient

from app.config import DATABASE_URL
from app.seed import SEED_ACCOUNTS, SEED_CONTACTS, SEED_CUSTOMERS, SEED_EXTERNAL_REFS

SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
pdp = EntitlementClient()


async def init_and_seed(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    for cid, code, kind, dname, sname, ctype, tier, lei, kyc, jur, le_id, rm, email, parent_id, sens in SEED_CUSTOMERS:
        await session.execute(
            text(
                """
                INSERT INTO customers (
                    id, customer_code, customer_kind, display_name, short_name, client_type, tier,
                    lei, kyc_status, jurisdiction, primary_legal_entity_id, rm_owner_name,
                    primary_email, parent_customer_id, sensitivity_tier
                ) VALUES (
                    :id, :code, :kind, :dname, :sname, :ctype, :tier,
                    :lei, :kyc, :jur, :le_id, :rm, :email, :parent_id, :sens
                ) ON CONFLICT (id) DO NOTHING
                """
            ),
            {
                "id": cid, "code": code, "kind": kind, "dname": dname, "sname": sname,
                "ctype": ctype, "tier": tier, "lei": lei, "kyc": kyc, "jur": jur,
                "le_id": le_id, "rm": rm, "email": email, "parent_id": parent_id, "sens": sens,
            },
        )
    for aid, acode, cid, aname, atype, ccy, le_id, bic, masked, status, sens in SEED_ACCOUNTS:
        await session.execute(
            text(
                """
                INSERT INTO customer_accounts (
                    id, account_code, customer_id, account_name, account_type, currency,
                    legal_entity_id, custodian_bic, masked_account_number, status, sensitivity_tier
                ) VALUES (
                    :id, :acode, :cid, :aname, :atype, :ccy, :le_id, :bic, :masked, :status, :sens
                ) ON CONFLICT (id) DO NOTHING
                """
            ),
            {
                "id": aid, "acode": acode, "cid": cid, "aname": aname, "atype": atype,
                "ccy": ccy, "le_id": le_id, "bic": bic, "masked": masked, "status": status, "sens": sens,
            },
        )
    for ctid, cid, fname, email, role, sig, cb in SEED_CONTACTS:
        await session.execute(
            text(
                "INSERT INTO customer_contacts (id, customer_id, full_name, email, role_label, authorized_signatory, callback_verified) "
                "VALUES (:id, :cid, :fname, :email, :role, :sig, :cb) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": ctid, "cid": cid, "fname": fname, "email": email, "role": role, "sig": sig, "cb": cb},
        )
    for rid, ekind, eid, msys, ext_id, sstat, dlink, meta in SEED_EXTERNAL_REFS:
        await session.execute(
            text(
                """
                INSERT INTO customer_external_refs (
                    id, entity_kind, entity_id, master_system, external_id, sync_status, master_deep_link, metadata_json
                ) VALUES (:id, :ekind, :eid, :msys, :ext_id, :sstat, :dlink, CAST(:meta AS JSONB))
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": rid, "ekind": ekind, "eid": eid, "msys": msys, "ext_id": ext_id, "sstat": sstat, "dlink": dlink, "meta": json.dumps(meta)},
        )
    await session.commit()
