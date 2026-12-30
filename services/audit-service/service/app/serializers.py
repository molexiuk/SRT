"""DTO serializers for audit-service."""

from __future__ import annotations

from typing import Any


def serialize_audit_event(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "tenantId": str(r["tenant_id"]),
        "partitionMonth": r["partition_month"],
        "sequenceNo": int(r["sequence_no"]),
        "eventId": str(r["event_id"]),
        "eventType": r["event_type"],
        "sourceService": r["source_service"],
        "actorUserId": str(r["actor_user_id"]),
        "onBehalfOfUserId": str(r["on_behalf_of_user_id"]) if r.get("on_behalf_of_user_id") else None,
        "resourceType": r["resource_type"],
        "resourceId": r["resource_id"],
        "outcome": r["outcome"],
        "sensitivityTier": r.get("sensitivity_tier") or "PUBLIC_INTERNAL",
        "barrierTags": list(r.get("barrier_tags") or []),
        "diffSummary": r["diff_summary"],
        "correlationId": str(r["correlation_id"]),
        "occurredAt": r["occurred_at"].isoformat(),
        "prevEntryHash": r["prev_entry_hash"],
        "entryHash": r["entry_hash"],
    }
