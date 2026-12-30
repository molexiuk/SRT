"""DTO serializers for notification-service."""

from __future__ import annotations

from typing import Any


def serialize_notification(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "eventType": r["event_type"],
        "severity": r["severity"],
        "title": r["title"],
        "body": r["body"],
        "resourceType": r["resource_type"],
        "resourceId": str(r["resource_id"]) if r["resource_id"] else None,
        "recipientUserId": str(r["recipient_user_id"]) if r.get("recipient_user_id") else None,
        "sensitivityTier": r.get("sensitivity_tier") or "PUBLIC_INTERNAL",
        "barrierTags": list(r.get("barrier_tags") or []),
        "read": bool(r["is_read"]),
        "createdAt": r["created_at"].isoformat(),
    }
