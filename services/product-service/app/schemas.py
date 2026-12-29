"""Pydantic request schemas for product-service."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CreateProductCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    productCode: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    assetClassCode: str
    settlementCycle: str = Field(default="T+2", pattern="^(T\\+0|T\\+1|T\\+2|T\\+3|SPOT)$")
    defaultSettlementVenue: str | None = Field(default=None, max_length=32)
    defaultCcpVenue: str | None = Field(default=None, max_length=32)
    defaultCalendarCode: str = Field(default="GLOBAL", max_length=32)
    supportedRequestTypes: list[str] = Field(default_factory=list)
    defaultSensitivityTier: str = Field(
        default="PUBLIC_INTERNAL", pattern="^(PUBLIC_INTERNAL|CONFIDENTIAL|RESTRICTED_MNPI|PII_SENSITIVE)$"
    )
    defaultBarrierTags: list[str] = Field(default_factory=list)


class PatchProductCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=2, max_length=200)
    settlementCycle: str | None = Field(default=None, pattern="^(T\\+0|T\\+1|T\\+2|T\\+3|SPOT)$")
    defaultSettlementVenue: str | None = Field(default=None, max_length=32)
    defaultCcpVenue: str | None = Field(default=None, max_length=32)
    defaultCalendarCode: str | None = Field(default=None, max_length=32)
    supportedRequestTypes: list[str] | None = None
    active: bool | None = None
