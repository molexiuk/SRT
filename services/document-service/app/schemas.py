"""Pydantic request schemas for document-service APIs."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from app.config import DEFAULT_RETENTION_DAYS, MAX_UPLOAD_BYTES


class CreateFileFormatReq(BaseModel):
    mimeType: str = Field(..., min_length=3, max_length=128)
    label: str = Field(..., min_length=1, max_length=32)
    category: str = "OFFICE"
    extensions: list[str] = Field(default_factory=list)
    validatorKind: str = "TEXT"
    maxSizeBytes: int = Field(default=MAX_UPLOAD_BYTES, ge=1024, le=MAX_UPLOAD_BYTES)
    enabled: bool = True


class UpdateFileFormatReq(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=32)
    category: str | None = None
    extensions: list[str] | None = None
    validatorKind: str | None = None
    maxSizeBytes: int | None = Field(default=None, ge=1024, le=MAX_UPLOAD_BYTES)
    enabled: bool | None = None


class CreateDocumentTypeReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    label: str = Field(..., min_length=2, max_length=160)
    description: str = ""
    category: str = "GENERAL"
    allowedMimeTypes: list[str] = Field(default_factory=list)
    maxSizeBytes: int = Field(default=MAX_UPLOAD_BYTES, ge=1024, le=MAX_UPLOAD_BYTES)
    defaultRetentionDays: int = Field(default=DEFAULT_RETENTION_DAYS, ge=1, le=36500)
    defaultSensitivityTier: str = "CONFIDENTIAL"
    verificationChecklist: list[dict[str, str]] = Field(default_factory=list)


class UpdateDocumentTypeReq(BaseModel):
    label: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = None
    category: str | None = None
    allowedMimeTypes: list[str] | None = None
    maxSizeBytes: int | None = Field(default=None, ge=1024, le=MAX_UPLOAD_BYTES)
    defaultRetentionDays: int | None = Field(default=None, ge=1, le=36500)
    defaultSensitivityTier: str | None = None
    verificationChecklist: list[dict[str, str]] | None = None
    active: bool | None = None


class UploadIntentReq(BaseModel):
    requestId: str
    taskId: str | None = None
    documentType: str
    fileName: str = Field(..., max_length=255)
    contentType: str = ""
    sizeBytes: int = Field(..., ge=1, le=MAX_UPLOAD_BYTES)
    sha256Hex: str = Field(..., pattern="^[a-f0-9]{64}$")
    supersedesDocumentId: str | None = None
    sensitivityTier: str | None = None
    barrierTags: list[str] = Field(default_factory=list)


class UpdateDocumentMetadataReq(BaseModel):
    sensitivityTier: str | None = None
    barrierTags: list[str] | None = None
    retentionUntil: date | None = None


class VerifyReq(BaseModel):
    decision: str = Field(..., pattern="^(VERIFIED|REJECTED)$")
    checklistResults: list[dict[str, Any]] = Field(default_factory=list)
    rejectionReason: str | None = None


class LegalHoldReq(BaseModel):
    legalHold: bool = True
    reason: str | None = Field(default=None, max_length=500)


class CreateUploadLinkReq(BaseModel):
    requestId: str
    requestNumberLabel: str = "SR"
    taskId: str | None = None
    allowedDocumentTypes: list[str] = Field(..., min_length=1)
    maxFiles: int = Field(default=1, ge=1, le=5)
    expiresInHours: int = Field(default=72, ge=1, le=168)
    recipientHint: str | None = None


class PublicUploadIntentReq(BaseModel):
    documentType: str
    fileName: str = Field(..., max_length=255)
    contentType: str = ""
    sizeBytes: int = Field(..., ge=1, le=MAX_UPLOAD_BYTES)
    sha256Hex: str = Field(..., pattern="^[a-f0-9]{64}$")


class PublicUploadCompleteReq(BaseModel):
    documentId: str
