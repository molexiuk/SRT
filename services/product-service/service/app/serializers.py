"""DTO serializers for product-service."""

from __future__ import annotations

from typing import Any


def serialize_asset_class(r: Any) -> dict[str, Any]:
    return {
        "code": r["code"],
        "name": r["name"],
        "division": r["division"],
        "description": r["description"],
        "active": bool(r["active"]),
    }


def serialize_product(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "productCode": r["product_code"],
        "name": r["name"],
        "assetClassCode": r["asset_class_code"],
        "settlementCycle": r["settlement_cycle"],
        "defaultSettlementVenue": r["default_settlement_venue"],
        "defaultCcpVenue": r["default_ccp_venue"],
        "defaultCalendarCode": r["default_calendar_code"],
        "supportedRequestTypes": list(r["supported_request_types"] or []),
        "defaultSensitivityTier": r["default_sensitivity_tier"],
        "defaultBarrierTags": list(r["default_barrier_tags"] or []),
        "active": bool(r["active"]),
        "rowVersion": int(r["row_version"]),
        "createdAt": r["created_at"].isoformat(),
        "updatedAt": r["updated_at"].isoformat(),
    }
