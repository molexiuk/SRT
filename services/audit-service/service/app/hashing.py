"""Canonical SHA-256 hash-chain helpers shared between append and verify operations."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any


def normalize_utc_iso(val: str | datetime) -> str:
    """Normalize ISO-8601 string or datetime into canonical UTC RFC3339 format."""
    if isinstance(val, datetime):
        dt = val
    else:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def build_canonical_entry(
    *,
    tenant_id: str,
    partition_month: str,
    sequence_no: int,
    event_id: str,
    event_type: str,
    source_service: str,
    actor_user_id: str,
    on_behalf_of_user_id: str | None,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    sensitivity_tier: str,
    barrier_tags: list[str],
    diff_summary: dict[str, Any] | None,
    correlation_id: str,
    occurred_at: str | datetime,
) -> dict[str, Any]:
    return {
        "tenantId": str(tenant_id),
        "partitionMonth": partition_month,
        "sequenceNo": int(sequence_no),
        "eventId": str(event_id),
        "eventType": event_type,
        "sourceService": source_service,
        "actorUserId": str(actor_user_id),
        "onBehalfOfUserId": str(on_behalf_of_user_id) if on_behalf_of_user_id else None,
        "resourceType": resource_type,
        "resourceId": resource_id,
        "outcome": outcome,
        "sensitivityTier": sensitivity_tier or "PUBLIC_INTERNAL",
        "barrierTags": sorted(str(b) for b in (barrier_tags or [])),
        "diffSummary": diff_summary if diff_summary is not None else {},
        "correlationId": str(correlation_id),
        "occurredAt": normalize_utc_iso(occurred_at),
    }


def compute_entry_hash(prev_hash: str, canonical_fields: dict[str, Any]) -> str:
    payload = prev_hash + "|" + json.dumps(canonical_fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
