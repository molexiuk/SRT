"""DTO serializers for workflow-task-service."""

from __future__ import annotations

from typing import Any


def serialize_task(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "taskNumber": r["task_number"],
        "workflowId": str(r["workflow_id"]),
        "requestId": str(r["request_id"]),
        "taskCode": r["task_code"],
        "title": r["title"],
        "taskType": r["task_type"],
        "status": r["status"],
        "ownerOrgId": str(r["owner_org_id"]),
        "ownerTeamId": str(r["owner_team_id"]),
        "ownerQueueId": str(r["owner_queue_id"]),
        "sensitivityTier": r.get("sensitivity_tier") or "PUBLIC_INTERNAL",
        "barrierTags": list(r.get("barrier_tags") or []),
        "assigneeUserId": str(r["assignee_user_id"]) if r["assignee_user_id"] else None,
        "completedByUserId": str(r["completed_by_user_id"]) if r["completed_by_user_id"] else None,
        "distinctFromTaskCodes": list(r["distinct_from_task_codes"] or []),
        "requiredDocumentTypes": list(r["required_document_types"] or []),
        "externalConfirmationRef": r["external_confirmation_ref"],
        "attemptNumber": r["attempt_number"],
        "dueAt": r["due_at"].isoformat() if r["due_at"] else None,
        "completedAt": r["completed_at"].isoformat() if r["completed_at"] else None,
        "rowVersion": r["row_version"],
    }
