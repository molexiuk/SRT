"""Pydantic request schemas for customer-service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExternalRefInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    masterSystem: str = Field(..., min_length=2, max_length=64)
    externalId: str = Field(..., min_length=1, max_length=160)
    syncStatus: str = Field(default="LINKED", pattern="^(LINKED|STALE|PENDING_SYNC|ERROR)$")
    masterDeepLink: str | None = Field(default=None, max_length=512)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CreateCustomerCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customerCode: str = Field(..., min_length=3, max_length=64)
    customerKind: str = Field(default="INSTITUTION", pattern="^(INSTITUTION|INDIVIDUAL)$")
    displayName: str = Field(..., min_length=2, max_length=240)
    shortName: str | None = Field(default=None, max_length=120)
    clientType: str = Field(default="ASSET_MANAGER", max_length=32)
    tier: str = Field(default="TIER_1", pattern="^(TIER_1|TIER_2|SOVEREIGN|INTERNAL|PRIVATE)$")
    lei: str | None = Field(default=None, max_length=20)
    kycStatus: str = Field(default="PENDING", pattern="^(APPROVED|REVIEW_DUE|PENDING|RESTRICTED)$")
    jurisdiction: str | None = Field(default=None, max_length=8)
    primaryLegalEntityId: str | None = None
    rmOwnerName: str | None = Field(default=None, max_length=160)
    primaryEmail: str | None = Field(default=None, max_length=255)
    parentCustomerId: str | None = None
    sensitivityTier: str = Field(
        default="PUBLIC_INTERNAL", pattern="^(PUBLIC_INTERNAL|CONFIDENTIAL|PII_SENSITIVE|RESTRICTED_MNPI)$"
    )
    externalRefs: list[ExternalRefInput] = Field(default_factory=list)


class PatchCustomerCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    displayName: str | None = Field(default=None, min_length=2, max_length=240)
    shortName: str | None = Field(default=None, max_length=120)
    tier: str | None = Field(default=None, pattern="^(TIER_1|TIER_2|SOVEREIGN|INTERNAL|PRIVATE)$")
    kycStatus: str | None = Field(default=None, pattern="^(APPROVED|REVIEW_DUE|PENDING|RESTRICTED)$")
    rmOwnerName: str | None = Field(default=None, max_length=160)
    primaryEmail: str | None = Field(default=None, max_length=255)
    active: bool | None = None


class CreateContactCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fullName: str = Field(..., min_length=2, max_length=160)
    email: str = Field(..., min_length=5, max_length=255)
    roleLabel: str = Field(..., min_length=2, max_length=64)
    authorizedSignatory: bool = False
    callbackVerified: bool = False


class CreateAccountCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accountCode: str = Field(..., min_length=3, max_length=64)
    customerId: str
    accountName: str = Field(..., min_length=2, max_length=200)
    accountType: str = Field(..., pattern="^(CUSTODY|CASH|SETTLEMENT|TRADING|CLEARING|MARGIN)$")
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    legalEntityId: str | None = None
    custodianBic: str | None = Field(default=None, max_length=16)
    maskedAccountNumber: str | None = Field(default=None, max_length=64)
    status: str = Field(default="ACTIVE", pattern="^(ACTIVE|FROZEN|PENDING_OPEN|CLOSED)$")
    sensitivityTier: str = Field(
        default="PUBLIC_INTERNAL", pattern="^(PUBLIC_INTERNAL|CONFIDENTIAL|PII_SENSITIVE|RESTRICTED_MNPI)$"
    )
    externalRefs: list[ExternalRefInput] = Field(default_factory=list)


class PatchAccountCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accountName: str | None = Field(default=None, min_length=2, max_length=200)
    custodianBic: str | None = Field(default=None, max_length=16)
    status: str | None = Field(default=None, pattern="^(ACTIVE|FROZEN|PENDING_OPEN|CLOSED)$")
    active: bool | None = None
