"""DTO serializers for catalog-config-service."""

from __future__ import annotations

from typing import Any


def serialize_request_type(r: Any) -> dict[str, Any]:
    return {
        "code": r["code"],
        "title": r["title"],
        "description": r["description"],
        "assetClass": r["asset_class_code"],
        "defaultSensitivityTier": r["default_sensitivity_tier"],
        "defaultBarrierTags": list(r["default_barrier_tags"] or []),
        "activeFormVersionId": str(r["active_form_schema_version_id"]) if r["active_form_schema_version_id"] else None,
        "activeWorkflowVersionId": str(r["active_workflow_template_ver_id"]) if r["active_workflow_template_ver_id"] else None,
        "activeFormVersionNumber": r["active_form_version_number"],
        "activeWorkflowVersionNumber": r["active_workflow_version_number"],
        "defaultSlaLabel": r["default_sla_label"],
        "active": bool(r["active"]),
    }


def serialize_form_version(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "requestTypeCode": r["request_type_code"],
        "versionNumber": r["version_number"],
        "status": r["status"],
        "changeSummary": r.get("change_summary"),
        "checksumSha256": r["checksum_sha256"],
        "schemaDocument": r["schema_document"],
        "publishedAt": r["published_at"].isoformat() if r["published_at"] else None,
        "createdByUserId": str(r["created_by_user_id"]) if r.get("created_by_user_id") else None,
        "publishedByUserId": str(r["published_by_user_id"]) if r.get("published_by_user_id") else None,
    }


def serialize_workflow_version(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "requestTypeCode": r["request_type_code"],
        "versionNumber": r["version_number"],
        "status": r["status"],
        "changeSummary": r.get("change_summary"),
        "checksumSha256": r["checksum_sha256"],
        "templateDocument": r["template_document"],
        "publishedAt": r["published_at"].isoformat() if r["published_at"] else None,
        "createdByUserId": str(r["created_by_user_id"]) if r.get("created_by_user_id") else None,
        "publishedByUserId": str(r["published_by_user_id"]) if r.get("published_by_user_id") else None,
    }


def serialize_routing_rule(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "requestTypeCode": r["request_type_code"],
        "priorityOrder": int(r["priority_order"]),
        "isCatchAll": bool(r["is_catch_all"]),
        "conditionAst": r["condition_ast"] or {},
        "targetQueueId": str(r["target_queue_id"]),
        "targetTeamId": str(r["target_team_id"]),
        "targetOrgId": str(r["target_org_id"]),
        "acceptanceMode": r["acceptance_mode"],
        "slaPolicyId": str(r["sla_policy_id"]),
        "slaPolicyCode": r["sla_policy_code"],
        "businessCalendarCode": r["business_calendar_code"],
        "explanation": r["explanation"],
    }


def serialize_sla_policy(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "code": r["code"],
        "businessCalendarCode": r["business_calendar_code"],
        "priorityTargets": r["priority_targets_json"] or {},
    }
