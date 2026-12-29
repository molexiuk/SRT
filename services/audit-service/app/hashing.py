"""SHA-256 hash-chain helpers shared between append and verify operations."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def build_canonical_entry(
    *,
    partition_month: str,
    sequence_no: int,
    event_id: str,
    event_type: str,
    source_service: str,
    actor_user_id: str,
    resource_type: str,
    resource_id: str | None,
    outcome: str,
    correlation_id: str,
    occurred_at: str,
) -> dict[str, Any]:
    return {
        "partitionMonth": partition_month,
        "sequenceNo": sequence_no,
        "eventId": event_id,
        "eventType": event_type,
        "sourceService": source_service,
        "actorUserId": actor_user_id,
        "resourceType": resource_type,
        "resourceId": resource_id,
        "outcome": outcome,
        "correlationId": correlation_id,
        "occurredAt": occurred_at,
    }


def compute_entry_hash(prev_hash: str, canonical_fields: dict[str, Any]) -> str:
    payload = prev_hash + "|" + json.dumps(canonical_fields, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
