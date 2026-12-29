"""DTO serializers for customer-service."""

from __future__ import annotations

from typing import Any


def serialize_ext_ref(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "entityKind": r["entity_kind"],
        "entityId": str(r["entity_id"]),
        "masterSystem": r["master_system"],
        "externalId": r["external_id"],
        "syncStatus": r["sync_status"],
        "masterDeepLink": r["master_deep_link"],
        "lastSyncedAt": r["last_synced_at"].isoformat() if r["last_synced_at"] else None,
        "metadata": dict(r["metadata_json"] or {}),
    }


def serialize_contact(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "customerId": str(r["customer_id"]),
        "fullName": r["full_name"],
        "email": r["email"],
        "roleLabel": r["role_label"],
        "authorizedSignatory": r["authorized_signatory"],
        "callbackVerified": r["callback_verified"],
        "active": r["active"],
        "createdAt": r["created_at"].isoformat(),
    }


def serialize_account(r: Any, external_refs: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(r["id"]),
        "accountCode": r["account_code"],
        "customerId": str(r["customer_id"]),
        "accountName": r["account_name"],
        "accountType": r["account_type"],
        "currency": r["currency"].strip() if r["currency"] else None,
        "legalEntityId": str(r["legal_entity_id"]) if r["legal_entity_id"] else None,
        "custodianBic": r["custodian_bic"],
        "maskedAccountNumber": r["masked_account_number"],
        "status": r["status"],
        "sensitivityTier": r["sensitivity_tier"],
        "active": r["active"],
        "rowVersion": int(r["row_version"]),
        "createdAt": r["created_at"].isoformat(),
        "updatedAt": r["updated_at"].isoformat(),
    }
    if external_refs is not None:
        out["externalRefs"] = external_refs
    return out


def serialize_customer(
    r: Any,
    *,
    contacts: list[dict[str, Any]] | None = None,
    accounts: list[dict[str, Any]] | None = None,
    external_refs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(r["id"]),
        "customerCode": r["customer_code"],
        "customerKind": r["customer_kind"],
        "displayName": r["display_name"],
        "legalName": r["display_name"],
        "shortName": r["short_name"],
        "clientType": r["client_type"],
        "tier": r["tier"],
        "lei": r["lei"],
        "kycStatus": r["kyc_status"],
        "jurisdiction": r["jurisdiction"],
        "primaryLegalEntityId": str(r["primary_legal_entity_id"]) if r["primary_legal_entity_id"] else None,
        "rmOwnerName": r["rm_owner_name"],
        "primaryEmail": r["primary_email"],
        "parentCustomerId": str(r["parent_customer_id"]) if r["parent_customer_id"] else None,
        "sensitivityTier": r["sensitivity_tier"],
        "barrierTags": list(r["barrier_tags"] or []),
        "active": r["active"],
        "rowVersion": int(r["row_version"]),
        "createdAt": r["created_at"].isoformat(),
        "updatedAt": r["updated_at"].isoformat(),
    }
    if contacts is not None:
        out["contacts"] = contacts
    if accounts is not None:
        out["accounts"] = accounts
    if external_refs is not None:
        out["externalRefs"] = external_refs
    return out
