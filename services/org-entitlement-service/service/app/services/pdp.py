"""Policy Decision Point (PDP) entitlement loader and evaluation service."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from srt_common.auth import AuthContext, DEFAULT_TENANT_ID
from srt_common.errors import ProblemError
from srt_common.events import build_cloudevent, enqueue_outbox_event

from app.config import ENABLE_BARRIERS, PDP_CACHE_PREFIX, PDP_CACHE_TTL_SEC, SENSITIVITY_RANK, SENSITIVITY_TIERS, SERVICE_NAME
from app.db import get_redis, invalidate_pdp_cache
from app.schemas import AuthzCheckReq, BatchCheckReq, QueryScopeReq, TargetQueueCompatReq

logger = logging.getLogger(__name__)


async def handle_invalidation_event(envelope: dict[str, Any], _session: AsyncSession) -> None:
    tenant_id = envelope.get("srttenantid")
    if not tenant_id:
        logger.warning("Ignoring PDP invalidation event without srttenantid: %s", envelope.get("id"))
        return
    data = envelope.get("data", {})
    await invalidate_pdp_cache(data.get("userId"), tenant_id=tenant_id)


async def load_user_entitlements(
    session: AsyncSession, user_id: str, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, Any] | None:
    redis_client = get_redis()
    cache_key = f"{PDP_CACHE_PREFIX}{tenant_id}:u:{user_id}"
    if redis_client:
        try:
            cached = await redis_client.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception:
            logger.warning("PDP Redis cache operation failed for %s", cache_key, exc_info=True)

    urow = (
        await session.execute(
            text(
                """
                SELECT u.id, u.email, u.display_name, tm.primary_org_unit_id, tm.policy_epoch,
                       u.active AS user_active, tm.active AS membership_active,
                       o.code AS org_code, o.name AS org_name
                FROM users u
                JOIN tenant_memberships tm ON tm.user_id = u.id AND tm.tenant_id = CAST(:tid AS UUID)
                JOIN org_units o ON o.id = tm.primary_org_unit_id AND o.tenant_id = CAST(:tid AS UUID)
                WHERE u.id = :uid
                """
            ),
            {"uid": user_id, "tid": tenant_id},
        )
    ).mappings().first()
    if not urow or not urow["user_active"] or not urow["membership_active"]:
        return None

    teams = (
        await session.execute(
            text(
                """
                SELECT t.id, t.code, t.name, tm.member_role
                FROM team_memberships tm
                JOIN teams t ON t.id = tm.team_id
                WHERE tm.user_id = :uid AND tm.tenant_id = CAST(:tid AS UUID)
                  AND t.tenant_id = CAST(:tid AS UUID) AND t.active = TRUE
                """
            ),
            {"uid": user_id, "tid": tenant_id},
        )
    ).mappings().all()
    team_ids = [str(t["id"]) for t in teams]

    queues = (
        await session.execute(
            text(
                """
                SELECT DISTINCT q.id, q.code, q.name, g.queue_role
                FROM queue_access_grants g
                JOIN work_queues q ON q.id = g.queue_id
                WHERE g.tenant_id = CAST(:tid AS UUID) AND q.tenant_id = CAST(:tid AS UUID)
                  AND q.active = TRUE
                  AND (
                      (g.principal_type = 'USER' AND g.principal_id = :uid)
                      OR (g.principal_type = 'TEAM' AND g.principal_id = ANY(CAST(:tids AS UUID[])))
                  )
                """
            ),
            {"uid": user_id, "tids": team_ids, "tid": tenant_id},
        )
    ).mappings().all()

    roles_res = (
        await session.execute(
            text(
                """
                SELECT r.code, r.permissions, ra.scope_org_unit_id, ra.scope_level, ra.allowed_legal_entities
                FROM role_assignments ra
                JOIN roles r ON r.id = ra.role_id
                WHERE ra.user_id = :uid AND ra.tenant_id = CAST(:tid AS UUID)
                  AND r.tenant_id = CAST(:tid AS UUID)
                """
            ),
            {"uid": user_id, "tid": tenant_id},
        )
    ).mappings().all()

    permissions: set[str] = set()
    role_codes: list[str] = []
    allowed_org_ids: set[str] = {str(urow["primary_org_unit_id"])}
    perm_le_scopes: dict[str, set[str] | None] = {}
    for r in roles_res:
        role_codes.append(r["code"])
        role_perms = r["permissions"] or []
        permissions.update(role_perms)
        le_list = {str(x) for x in (r["allowed_legal_entities"] or [])}
        for p in role_perms:
            if not le_list:
                perm_le_scopes[p] = None
            elif p not in perm_le_scopes:
                perm_le_scopes[p] = set(le_list)
            elif perm_le_scopes[p] is not None:
                perm_le_scopes[p].update(le_list)
        if r["scope_org_unit_id"]:
            soid = str(r["scope_org_unit_id"])
            allowed_org_ids.add(soid)
            if r["scope_level"] == "SUBTREE":
                desc = (
                    await session.execute(
                        text(
                            "SELECT descendant_id FROM org_unit_closure "
                            "WHERE ancestor_id = :anc AND tenant_id = CAST(:tid AS UUID)"
                        ),
                        {"anc": soid, "tid": tenant_id},
                    )
                ).scalars().all()
                allowed_org_ids.update(str(d) for d in desc)

    restricted_perm_les = {
        p: sorted(les) for p, les in perm_le_scopes.items() if les is not None
    }

    cleared_barriers: list[str] = []
    if ENABLE_BARRIERS:
        brows = (
            await session.execute(
                text(
                    """
                    SELECT barrier_code FROM user_barrier_clearances
                    WHERE user_id = :uid AND tenant_id = CAST(:tid AS UUID)
                      AND revoked_at IS NULL
                      AND (valid_until IS NULL OR valid_until > NOW())
                    """
                ),
                {"uid": user_id, "tid": tenant_id},
            )
        ).scalars().all()
        cleared_barriers = list(brows)

    profile = {
        "userId": str(urow["id"]),
        "tenantId": tenant_id,
        "email": urow["email"],
        "displayName": urow["display_name"],
        "orgUnit": {"id": str(urow["primary_org_unit_id"]), "code": urow["org_code"], "name": urow["org_name"]},
        "teams": [{"id": str(t["id"]), "code": t["code"], "name": t["name"], "role": t["member_role"]} for t in teams],
        "queues": [{"id": str(q["id"]), "code": q["code"], "name": q["name"], "role": q["queue_role"]} for q in queues],
        "roleCodes": sorted(set(role_codes)),
        "permissions": sorted(permissions),
        "allowedOrgIds": sorted(allowed_org_ids),
        "allowedTeamIds": team_ids,
        "allowedQueueIds": sorted({str(q["id"]) for q in queues}),
        "clearedBarrierTags": cleared_barriers,
        "restrictedPermissionLegalEntities": restricted_perm_les,
        "policyEpoch": int(urow["policy_epoch"]),
        "informationBarriersEnabled": ENABLE_BARRIERS,
    }
    if redis_client:
        try:
            await redis_client.set(cache_key, json.dumps(profile), ex=PDP_CACHE_TTL_SEC)
        except Exception:
            logger.warning("PDP Redis cache operation failed for %s", cache_key, exc_info=True)
    return profile


async def has_active_delegation(
    session: AsyncSession,
    *,
    delegator_user_id: str,
    delegate_user_id: str,
    permission: str,
    tenant_id: str = DEFAULT_TENANT_ID,
) -> bool:
    if permission in ("workflow:task:approve", "workflow:task:reject"):
        allowed_scopes = ("ALL", "APPROVALS")
    elif permission.startswith("workflow:task:"):
        allowed_scopes = ("ALL", "QUEUE")
    else:
        allowed_scopes = ("ALL",)
    row = (
        await session.execute(
            text(
                """
                SELECT 1 FROM delegations
                WHERE tenant_id = CAST(:tid AS UUID)
                  AND delegator_user_id = :dr AND delegate_user_id = :de
                  AND revoked_at IS NULL
                  AND valid_from <= NOW() AND valid_until > NOW()
                  AND scope_type = ANY(CAST(:scopes AS TEXT[]))
                LIMIT 1
                """
            ),
            {"tid": tenant_id, "dr": delegator_user_id, "de": delegate_user_id, "scopes": list(allowed_scopes)},
        )
    ).scalar()
    return bool(row)


_MASK_AS_NOT_FOUND_CODES = frozenset({"ERR_BARRIER_RESTRICTED", "ERR_ORG_SCOPE_DENY", "ERR_LEGAL_ENTITY_DENY"})


def _annotate_denial(decision: dict[str, Any]) -> dict[str, Any]:
    if not decision.get("allowed") and decision.get("decisionCode") in _MASK_AS_NOT_FOUND_CODES:
        decision["maskAsNotFound"] = True
        decision["httpStatusHint"] = 404
    return decision


def evaluate_check(
    profile: dict[str, Any],
    permission: str,
    resource: dict[str, Any],
    actor_id: str,
    obo_id: str | None,
    *,
    delegation_valid: bool | None = None,
) -> dict[str, Any]:
    epoch = profile["policyEpoch"]
    if obo_id and obo_id != actor_id and delegation_valid is not True:
        return {"allowed": False, "decisionCode": "ERR_INVALID_DELEGATION", "policyEpoch": epoch}

    if ENABLE_BARRIERS:
        res_barriers = set(resource.get("barrierTags") or [])
        if res_barriers and not res_barriers.issubset(set(profile["clearedBarrierTags"])):
            return _annotate_denial({"allowed": False, "decisionCode": "ERR_BARRIER_RESTRICTED", "policyEpoch": epoch})

    makers = set(resource.get("makerUserIds") or [])
    if permission in ("workflow:task:approve", "workflow:task:reject", "document:file:verify", "document:file:reject") and makers:
        if actor_id in makers or (obo_id and obo_id in makers):
            return {"allowed": False, "decisionCode": "ERR_SOD_VIOLATION", "policyEpoch": epoch}

    perms = set(profile["permissions"])
    if permission not in perms:
        return {"allowed": False, "decisionCode": "ERR_MISSING_PERMISSION", "policyEpoch": epoch}

    res_le = resource.get("legalEntityId")
    le_restrictions = (profile.get("restrictedPermissionLegalEntities") or {}).get(permission)
    if res_le and le_restrictions is not None and res_le not in le_restrictions:
        return _annotate_denial({"allowed": False, "decisionCode": "ERR_LEGAL_ENTITY_DENY", "policyEpoch": epoch})

    rtype = resource.get("type", "REQUEST")
    actor_org_id = profile["orgUnit"]["id"]
    if rtype in ("CATALOG", "AUDIT", "CUSTOMER", "PRODUCT") or (
        rtype != "DOCUMENT" and permission.endswith(":create")
    ):
        return {
            "allowed": True,
            "decisionCode": "ALLOW_ROLE_SCOPE",
            "actorOrgUnitId": actor_org_id,
            "policyEpoch": epoch,
        }

    allowed = False
    reason = "ERR_ORG_SCOPE_DENY"
    effective_ids = {actor_id}
    if obo_id and delegation_valid is True:
        effective_ids.add(obo_id)
    watchers = set(resource.get("watcherUserIds") or [])
    if resource.get("requesterUserId") in effective_ids:
        allowed, reason = True, "ALLOW_REQUESTER" if resource.get("requesterUserId") == actor_id else "ALLOW_DELEGATED_REQUESTER"
    elif resource.get("assigneeUserId") in effective_ids:
        allowed, reason = True, "ALLOW_ASSIGNEE" if resource.get("assigneeUserId") == actor_id else "ALLOW_DELEGATED_ASSIGNEE"
    elif resource.get("ownerQueueId") and resource["ownerQueueId"] in profile["allowedQueueIds"]:
        allowed, reason = True, "ALLOW_QUEUE_MEMBER"
    elif resource.get("ownerTeamId") and resource["ownerTeamId"] in profile["allowedTeamIds"]:
        allowed, reason = True, "ALLOW_TEAM_MEMBER"
    elif resource.get("ownerOrgId") and resource["ownerOrgId"] in profile["allowedOrgIds"]:
        allowed, reason = True, "ALLOW_ORG_SUBTREE"
    elif any(t in profile["allowedTeamIds"] for t in (resource.get("previousOwnerTeamIds") or [])):
        if permission.endswith(":read"):
            allowed, reason = True, "ALLOW_PRIOR_TEAM_HISTORY"
    elif effective_ids & watchers:
        allowed, reason = True, "ALLOW_WATCHER" if actor_id in watchers else "ALLOW_DELEGATED_WATCHER"

    masked: list[str] = []
    if allowed and "request:field:read_bank_details" not in perms:
        masked.append("agent_account_number")

    return _annotate_denial({
        "allowed": allowed,
        "decisionCode": reason,
        "maskedFields": masked,
        "actorOrgUnitId": actor_org_id,
        "effectiveActorId": actor_id,
        "onBehalfOfUserId": obo_id,
        "policyEpoch": epoch,
    })


async def run_authz_check(session: AsyncSession, body: AuthzCheckReq, ctx: AuthContext) -> dict[str, Any]:
    prof = await load_user_entitlements(session, body.actorUserId, ctx.tenant_id)
    if not prof:
        return {"allowed": False, "decisionCode": "ERR_INACTIVE_USER", "policyEpoch": 0}
    deleg_ok: bool | None = None
    if body.onBehalfOfUserId and body.onBehalfOfUserId != body.actorUserId:
        deleg_ok = await has_active_delegation(
            session,
            delegator_user_id=body.onBehalfOfUserId,
            delegate_user_id=body.actorUserId,
            permission=body.permission,
            tenant_id=ctx.tenant_id,
        )
    result = evaluate_check(
        prof, body.permission, body.resource, body.actorUserId, body.onBehalfOfUserId, delegation_valid=deleg_ok
    )
    if not result["allowed"]:
        env = build_cloudevent(
            source_service=SERVICE_NAME,
            event_type="entitlement.authz.denied.v1",
            subject=f"authz/{body.actorUserId}",
            actor_user_id=body.actorUserId,
            correlation_id=ctx.correlation_id,
            tenant_id=ctx.tenant_id,
            aggregate_version=prof["policyEpoch"],
            data={
                "actorUserId": body.actorUserId,
                "permission": body.permission,
                "resourceType": body.resource.get("type", "REQUEST"),
                "resourceId": body.resource.get("id"),
                "reasonCode": result["decisionCode"],
            },
        )
        await enqueue_outbox_event(
            session,
            aggregate_type="authz",
            aggregate_id=body.actorUserId,
            aggregate_version=prof["policyEpoch"],
            envelope=env,
        )
        await session.commit()
    return result


async def run_batch_check(
    session: AsyncSession, body: BatchCheckReq, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, Any]:
    results = []
    cache: dict[str, dict[str, Any] | None] = {}
    for chk in body.checks[:100]:
        if chk.actorUserId not in cache:
            cache[chk.actorUserId] = await load_user_entitlements(session, chk.actorUserId, tenant_id)
        prof = cache[chk.actorUserId]
        if not prof:
            results.append({"allowed": False, "decisionCode": "ERR_INACTIVE_USER", "policyEpoch": 0})
        else:
            deleg_ok: bool | None = None
            if chk.onBehalfOfUserId and chk.onBehalfOfUserId != chk.actorUserId:
                deleg_ok = await has_active_delegation(
                    session,
                    delegator_user_id=chk.onBehalfOfUserId,
                    delegate_user_id=chk.actorUserId,
                    permission=chk.permission,
                    tenant_id=tenant_id,
                )
            results.append(
                evaluate_check(
                    prof, chk.permission, chk.resource, chk.actorUserId, chk.onBehalfOfUserId, delegation_valid=deleg_ok
                )
            )
    return {"results": results}


async def compute_query_scope(
    session: AsyncSession, body: QueryScopeReq, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, Any]:
    prof = await load_user_entitlements(session, body.actorUserId, tenant_id)
    if not prof:
        raise ProblemError(403, "ERR_INACTIVE_USER", "User inactive or unknown")
    unrestricted = "audit:log:read" in prof["permissions"] and body.resourceType == "AUDIT"
    return {
        "unrestricted": unrestricted,
        "tenantId": tenant_id,
        "allowedOrgIds": prof["allowedOrgIds"],
        "allowedTeamIds": prof["allowedTeamIds"],
        "allowedQueueIds": prof["allowedQueueIds"],
        "clearedBarrierTags": prof["clearedBarrierTags"],
        "allowedSensitivityTiers": [t["code"] for t in SENSITIVITY_TIERS],
        "maskedFields": [] if "request:field:read_bank_details" in prof["permissions"] else ["agent_account_number"],
        "includeRequesterOwn": True,
        "includeWatcherOwn": True,
        "includePriorTeamHistoryDays": 30,
        "informationBarriersEnabled": ENABLE_BARRIERS,
        "policyEpoch": prof["policyEpoch"],
    }


async def check_target_queue_compatibility(
    session: AsyncSession, body: TargetQueueCompatReq, tenant_id: str = DEFAULT_TENANT_ID
) -> dict[str, Any]:
    qrow = (
        await session.execute(
            text(
                """
                SELECT id, code, team_id, org_unit_id, acceptance_mode, cleared_barrier_tags, max_sensitivity_tier, active
                FROM work_queues WHERE id = :qid AND tenant_id = CAST(:tid AS UUID)
                """
            ),
            {"qid": body.targetQueueId, "tid": tenant_id},
        )
    ).mappings().first()
    if not qrow or not qrow["active"]:
        return {"compatible": False, "reasonCode": "ERR_QUEUE_NOT_FOUND", "acceptanceMode": "DIRECT", "policyEpoch": 1}
    req_rank = SENSITIVITY_RANK.get(body.sensitivityTier)
    max_rank = SENSITIVITY_RANK.get(qrow["max_sensitivity_tier"])
    if req_rank is None or max_rank is None or req_rank > max_rank:
        return {
            "compatible": False,
            "reasonCode": "ERR_TARGET_QUEUE_SENSITIVITY_EXCEEDED",
            "acceptanceMode": qrow["acceptance_mode"],
            "policyEpoch": 1,
        }
    if ENABLE_BARRIERS:
        required = set(body.resourceBarrierTags or [])
        if required and not required.issubset(set(qrow["cleared_barrier_tags"] or [])):
            return {
                "compatible": False,
                "reasonCode": "ERR_TARGET_QUEUE_BARRIER_MISMATCH",
                "acceptanceMode": qrow["acceptance_mode"],
                "policyEpoch": 1,
            }
    return {
        "compatible": True,
        "reasonCode": None,
        "acceptanceMode": qrow["acceptance_mode"],
        "targetTeamId": str(qrow["team_id"]),
        "targetOrgId": str(qrow["org_unit_id"]),
        "targetQueueCode": qrow["code"],
        "policyEpoch": 1,
    }
