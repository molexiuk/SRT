"""Pydantic request schemas for audit-service."""

from __future__ import annotations

from pydantic import BaseModel, Field


class VerifyChainReq(BaseModel):
    partitionMonth: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
