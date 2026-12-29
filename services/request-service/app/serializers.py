"""Serializers and PDP resource descriptor helpers for request-service."""

from __future__ import annotations

from typing import Any


def serialize_request(row: Any, masked_fields: list[str] | None = None) -> dict[str, Any]:
    payload = dict(row["payload_jsonb"] or {})
    for mf in masked_fields or []:
        if mf in payload and isinstance(payload[mf], str) and len(payload[mf]) > 4:
            payload[mf] = f"**** **** **** {payload[mf][-4:]}"
    return {
        "id": str(row["id"]),
        "requestNumber": row["request_number"],
        "requestTypeCode": row["request_type_code"],
        "assetClassCode": row["asset_class_code"],
        "formSchemaVersionId": str(row["form_schema_version_id"]),
        "workflowTemplateVersionId": str(row["workflow_template_ver_id"]) if row["workflow_template_ver_id"] else None,
        "title": row["title"],
        "status": row["status"],
        "acceptanceStatus": row["acceptance_status"],
        "priority": row["priority"],
        "requesterUserId": str(row["requester_user_id"]),
        "ownerOrgId": str(row["owner_org_id"]),
        "ownerTeamId": str(row["owner_team_id"]),
        "ownerQueueId": str(row["owner_queue_id"]),
        "assigneeUserId": str(row["assignee_user_id"]) if row["assignee_user_id"] else None,
        "previousOwnerTeamIds": [str(x) for x in (row["previous_owner_team_ids"] or [])],
        "visitedQueueIds": [str(x) for x in (row["visited_queue_ids"] or [])],
        "matchedRoutingRuleId": str(row["matched_routing_rule_id"]) if row["matched_routing_rule_id"] else None,
        "matchedRuleExplanation": row["matched_rule_explanation"],
        "legalEntityId": str(row["legal_entity_id"]),
        "counterpartyId": row["counterparty_id"],
        "accountCode": row["account_code"],
        "tradeId": row["trade_id"],
        "isin": row["isin"],
        "settlementDate": row["settlement_date"].isoformat() if row["settlement_date"] else None,
        "currency": row["currency"].strip() if row["currency"] else None,
        "notionalAmount": str(row["notional_amount"]) if row["notional_amount"] is not None else None,
        "settlementVenue": row["settlement_venue"],
        "ccpVenue": row["ccp_venue"],
        "sensitivityTier": row["sensitivity_tier"],
        "barrierTags": list(row["barrier_tags"] or []),
        "reassignmentCount": row["reassignment_count"],
        "pingPongAlert": row["ping_pong_alert"],
        "escalated": row["escalated"],
        "slaDueAt": row["sla_due_at"].isoformat() if row["sla_due_at"] else None,
        "olaDueAt": row["ola_due_at"].isoformat() if row["ola_due_at"] else None,
        "slaWarningPct": int(row["sla_warning_pct"] or 0),
        "slaBreachedAt": row["sla_breached_at"].isoformat() if row["sla_breached_at"] else None,
        "payload": payload,
        "maskedFields": masked_fields or [],
        "rowVersion": row["row_version"],
        "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
        "updatedAt": row["updated_at"].isoformat() if row["updated_at"] else None,
    }


def resource_descriptor(row: Any) -> dict[str, Any]:
    return {
        "type": "REQUEST",
        "id": str(row["id"]),
        "ownerOrgId": str(row["owner_org_id"]),
        "ownerTeamId": str(row["owner_team_id"]),
        "ownerQueueId": str(row["owner_queue_id"]),
        "requesterUserId": str(row["requester_user_id"]),
        "assigneeUserId": str(row["assignee_user_id"]) if row["assignee_user_id"] else None,
        "legalEntityId": str(row["legal_entity_id"]),
        "sensitivityTier": row["sensitivity_tier"],
        "barrierTags": list(row["barrier_tags"] or []),
        "previousOwnerTeamIds": [str(x) for x in (row["previous_owner_team_ids"] or [])],
    }
