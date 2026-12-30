"""Fail-closed Policy Enforcement Point (PEP) client to org-entitlement-service."""

from __future__ import annotations

import os
from typing import Any

import httpx

from .auth import AuthContext
from .errors import ProblemError
from .telemetry import get_current_traceparent, new_child_traceparent


class EntitlementClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("PDP_URL", "http://org-entitlement-service:8102")).rstrip("/")

    def _headers(self, ctx: AuthContext) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {ctx.raw_token}",
            "X-Correlation-Id": ctx.correlation_id,
            "X-Tenant-Id": ctx.tenant_id,
            "traceparent": new_child_traceparent(ctx.traceparent or get_current_traceparent()),
        }
        return h

    async def check(
        self,
        ctx: AuthContext,
        permission: str,
        resource: dict[str, Any],
        *,
        anti_enumeration_404: bool = False,
    ) -> dict[str, Any]:
        payload = {
            "actorUserId": ctx.user_id,
            "onBehalfOfUserId": ctx.on_behalf_of_user_id,
            "permission": permission,
            "resource": resource,
        }
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.post(
                    f"{self.base_url}/v1/authz/check",
                    json=payload,
                    headers=self._headers(ctx),
                )
        except httpx.HTTPError as exc:
            # Fail-closed on PDP outage
            raise ProblemError(503, "ERR_PDP_UNAVAILABLE", "Entitlement service unavailable") from exc

        if resp.status_code != 200:
            raise ProblemError(503, "ERR_PDP_ERROR", f"PDP returned HTTP {resp.status_code}")

        decision = resp.json()
        if not decision.get("allowed", False):
            code = decision.get("decisionCode", "ERR_DEFAULT_DENY")
            if anti_enumeration_404 and decision.get("maskAsNotFound"):
                raise ProblemError(404, "ERR_RESOURCE_NOT_FOUND", "Resource not found")
            raise ProblemError(403, code, "Access denied", f"Missing permission or scope for {permission}")
        return decision

    async def query_scope(
        self, ctx: AuthContext, permission: str, resource_type: str = "REQUEST"
    ) -> dict[str, Any]:
        payload = {
            "actorUserId": ctx.user_id,
            "onBehalfOfUserId": ctx.on_behalf_of_user_id,
            "permission": permission,
            "resourceType": resource_type,
        }
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.post(
                    f"{self.base_url}/v1/authz/query-scope",
                    json=payload,
                    headers=self._headers(ctx),
                )
        except httpx.HTTPError as exc:
            raise ProblemError(503, "ERR_PDP_UNAVAILABLE", "Entitlement service unavailable") from exc
        if resp.status_code != 200:
            raise ProblemError(503, "ERR_PDP_ERROR", f"PDP query-scope returned HTTP {resp.status_code}")
        return resp.json()

    async def check_target_queue(
        self,
        ctx: AuthContext,
        target_queue_id: str,
        barrier_tags: list[str],
        sensitivity_tier: str,
    ) -> dict[str, Any]:
        payload = {
            "actorUserId": ctx.user_id,
            "targetQueueId": target_queue_id,
            "resourceBarrierTags": barrier_tags,
            "sensitivityTier": sensitivity_tier,
        }
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                resp = await client.post(
                    f"{self.base_url}/v1/authz/target-queue-compatibility",
                    json=payload,
                    headers=self._headers(ctx),
                )
        except httpx.HTTPError as exc:
            raise ProblemError(503, "ERR_PDP_UNAVAILABLE", "Entitlement service unavailable") from exc
        if resp.status_code != 200:
            raise ProblemError(503, "ERR_PDP_ERROR", f"Target queue validation failed ({resp.status_code})")
        return resp.json()
