"""Row-to-DTO serializers for document-service."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def serialize_file_format(r: Any) -> dict[str, Any]:
    return {
        "mimeType": r["mime_type"],
        "label": r["label"],
        "category": r["category"],
        "extensions": list(r["extensions"] or []),
        "validatorKind": r["validator_kind"],
        "maxSizeBytes": int(r["max_size_bytes"]),
        "enabled": bool(r["enabled"]),
        "updatedAt": r["updated_at"].isoformat() if r.get("updated_at") else None,
    }


def serialize_doc_type(r: Any) -> dict[str, Any]:
    return {
        "code": r["code"],
        "label": r["label"],
        "description": r["description"],
        "category": r["category"],
        "allowedMimeTypes": list(r["allowed_mime_types"] or []),
        "maxSizeBytes": int(r["max_size_bytes"]),
        "defaultRetentionDays": int(r["default_retention_days"]),
        "defaultSensitivityTier": r["default_sensitivity_tier"],
        "verificationChecklist": r["verification_checklist_json"] or [],
        "active": bool(r["active"]),
        "updatedAt": r["updated_at"].isoformat() if r.get("updated_at") else None,
    }


def serialize_doc(r: Any) -> dict[str, Any]:
    return {
        "id": str(r["id"]),
        "requestId": str(r["request_id"]),
        "taskId": str(r["task_id"]) if r["task_id"] else None,
        "sourceChannel": r["source_channel"],
        "documentType": r["document_type"],
        "fileName": r["file_name"],
        "contentType": r["content_type"],
        "sizeBytes": int(r["size_bytes"]),
        "sha256Hex": r["sha256_hex"],
        "versionNumber": int(r["version_number"]),
        "supersedesDocumentId": str(r["supersedes_document_id"]) if r.get("supersedes_document_id") else None,
        "scanStatus": r["scan_status"],
        "verificationStatus": r["verification_status"],
        "verificationChecklist": r["verification_checklist"],
        "verifiedByUserId": str(r["verified_by_user_id"]) if r["verified_by_user_id"] else None,
        "verifiedAt": r["verified_at"].isoformat() if r["verified_at"] else None,
        "rejectionReason": r["rejection_reason"],
        "quarantineReason": r.get("quarantine_reason"),
        "sensitivityTier": r.get("sensitivity_tier") or "PUBLIC_INTERNAL",
        "barrierTags": list(r.get("barrier_tags") or []),
        "legalHold": bool(r["legal_hold"]),
        "legalHoldReason": r.get("legal_hold_reason"),
        "legalHoldByUserId": str(r["legal_hold_by_user_id"]) if r.get("legal_hold_by_user_id") else None,
        "legalHoldAt": r["legal_hold_at"].isoformat() if r.get("legal_hold_at") else None,
        "retentionUntil": r["retention_until"].isoformat() if r.get("retention_until") else None,
        "uploadedByUserId": str(r["uploaded_by_user_id"]) if r["uploaded_by_user_id"] else None,
        "deletedAt": r["deleted_at"].isoformat() if r.get("deleted_at") else None,
        "createdAt": r["created_at"].isoformat(),
    }


def serialize_upload_link(r: Any) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    return {
        "linkId": str(r["id"]),
        "requestNumberLabel": r["request_number_label"],
        "allowedDocumentTypes": list(r["allowed_document_types"]),
        "maxFiles": int(r["max_files"]),
        "usedCount": int(r["used_count"]),
        "recipientHint": r["recipient_hint"],
        "expiresAt": r["expires_at"].isoformat(),
        "expired": r["expires_at"] <= now,
        "revoked": r["revoked_at"] is not None,
        "consumed": r["consumed_at"] is not None or int(r["used_count"]) >= int(r["max_files"]),
    }
