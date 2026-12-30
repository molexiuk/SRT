"""Database, Redis cache, schema DDL, and idempotent seeding for org-entitlement-service."""

from __future__ import annotations

import logging
import pathlib
import uuid

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from srt_common.migrations import run_migrations

from app.config import DATABASE_URL, PDP_CACHE_PREFIX, REDIS_URL
from app.seed import (
    SEED_MEMBERSHIPS,
    SEED_ORG_UNITS,
    SEED_QUEUES,
    SEED_QUEUE_GRANTS,
    SEED_ROLES,
    SEED_ROLE_ASSIGNMENTS,
    SEED_TEAMS,
    SEED_USERS,
)

logger = logging.getLogger(__name__)
SERVICE_ROOT = pathlib.Path(__file__).resolve().parent.parent
engine = create_async_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
redis_client: aioredis.Redis | None = None


def init_redis() -> aioredis.Redis | None:
    global redis_client
    try:
        redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    except Exception:
        logger.exception("Failed initializing Redis client for PDP cache")
        redis_client = None
    return redis_client


def get_redis() -> aioredis.Redis | None:
    return redis_client


async def invalidate_pdp_cache(user_id: str | None = None, tenant_id: str | None = None) -> None:
    if not redis_client:
        return
    try:
        if user_id and tenant_id:
            await redis_client.delete(f"{PDP_CACHE_PREFIX}{tenant_id}:u:{user_id}")
        elif tenant_id:
            keys = [k async for k in redis_client.scan_iter(match=f"{PDP_CACHE_PREFIX}{tenant_id}:*")]
            if keys:
                await redis_client.delete(*keys)
        elif user_id:
            keys = [k async for k in redis_client.scan_iter(match=f"{PDP_CACHE_PREFIX}*:u:{user_id}")]
            if keys:
                await redis_client.delete(*keys)
        else:
            keys = [k async for k in redis_client.scan_iter(match=f"{PDP_CACHE_PREFIX}*")]
            if keys:
                await redis_client.delete(*keys)
    except Exception:
        logger.warning("PDP cache invalidation failed (tenant=%s, user=%s)", tenant_id, user_id, exc_info=True)


async def _seed_org_and_closure(session: AsyncSession) -> None:
    for oid, code, name, ntype, pid, le_id, reg in SEED_ORG_UNITS:
        await session.execute(
            text(
                """
                INSERT INTO org_units (id, code, name, node_type, parent_id, legal_entity_id, region_code)
                VALUES (:id, :code, :name, :ntype, :pid, :le_id, :reg)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": oid, "code": code, "name": name, "ntype": ntype, "pid": pid, "le_id": le_id, "reg": reg},
        )
    parent_map = {row[0]: row[4] for row in SEED_ORG_UNITS}
    for oid in parent_map:
        cur, depth = oid, 0
        while cur is not None:
            await session.execute(
                text(
                    """
                    INSERT INTO org_unit_closure (ancestor_id, descendant_id, depth)
                    VALUES (:anc, :desc, :depth)
                    ON CONFLICT (ancestor_id, descendant_id) DO NOTHING
                    """
                ),
                {"anc": cur, "desc": oid, "depth": depth},
            )
            cur = parent_map.get(cur)
            depth += 1


async def _seed_teams_and_queues(session: AsyncSession) -> None:
    for tid, code, name, oid, mgr in SEED_TEAMS:
        await session.execute(
            text(
                "INSERT INTO teams (id, code, name, org_unit_id, manager_user_id) "
                "VALUES (:id, :code, :name, :oid, :mgr) ON CONFLICT (id) DO NOTHING"
            ),
            {"id": tid, "code": code, "name": name, "oid": oid, "mgr": mgr},
        )
    for qid, code, name, tid, oid, reg, le_id, amode, cal in SEED_QUEUES:
        await session.execute(
            text(
                """
                INSERT INTO work_queues (
                    id, code, name, team_id, org_unit_id, region_code, legal_entity_id,
                    acceptance_mode, business_calendar_code
                ) VALUES (:id, :code, :name, :tid, :oid, :reg, :le_id, :amode, :cal)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": qid, "code": code, "name": name, "tid": tid, "oid": oid, "reg": reg, "le_id": le_id, "amode": amode, "cal": cal},
        )


async def _seed_users_and_roles(session: AsyncSession) -> None:
    for uid, sub, emp, email, name, oid in SEED_USERS:
        await session.execute(
            text(
                """
                INSERT INTO users (id, external_subject, employee_id, email, display_name, primary_org_unit_id)
                VALUES (:id, :sub, :emp, :email, :name, :oid) ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": uid, "sub": sub, "emp": emp, "email": email, "name": name, "oid": oid},
        )
    for uid, tid, prim, role in SEED_MEMBERSHIPS:
        await session.execute(
            text(
                """
                INSERT INTO team_memberships (user_id, team_id, is_primary, member_role)
                VALUES (:uid, :tid, :prim, :role) ON CONFLICT (user_id, team_id) DO NOTHING
                """
            ),
            {"uid": uid, "tid": tid, "prim": prim, "role": role},
        )
    for qid, ptype, pid, qrole in SEED_QUEUE_GRANTS:
        await session.execute(
            text(
                """
                INSERT INTO queue_access_grants (id, queue_id, principal_type, principal_id, queue_role)
                VALUES (:id, :qid, :ptype, :pid, :qrole)
                ON CONFLICT (queue_id, principal_type, principal_id, queue_role) DO NOTHING
                """
            ),
            {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{qid}:{pid}:{qrole}")), "qid": qid, "ptype": ptype, "pid": pid, "qrole": qrole},
        )
    for rid, code, name, perms in SEED_ROLES:
        await session.execute(
            text(
                """
                INSERT INTO roles (id, code, name, permissions)
                VALUES (:id, :code, :name, :perms)
                ON CONFLICT (id) DO UPDATE SET permissions = EXCLUDED.permissions
                """
            ),
            {"id": rid, "code": code, "name": name, "perms": perms},
        )
    for uid, rid, scope_oid, slevel in SEED_ROLE_ASSIGNMENTS:
        await session.execute(
            text(
                """
                INSERT INTO role_assignments (id, user_id, role_id, scope_org_unit_id, scope_level)
                VALUES (:id, :uid, :rid, :soid, :slevel) ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{uid}:{rid}")), "uid": uid, "rid": rid, "soid": scope_oid, "slevel": slevel},
        )


async def init_and_seed(session: AsyncSession) -> None:
    await run_migrations(SERVICE_ROOT, DATABASE_URL)
    await _seed_org_and_closure(session)
    await _seed_teams_and_queues(session)
    await _seed_users_and_roles(session)
    await session.execute(
        text(
            """
            INSERT INTO tenant_memberships (tenant_id, user_id, primary_org_unit_id, policy_epoch, active)
            SELECT '00000000-0000-4000-9000-000000000001', id, primary_org_unit_id, policy_epoch, active
            FROM users
            ON CONFLICT (tenant_id, user_id) DO NOTHING
            """
        )
    )
    await session.commit()
