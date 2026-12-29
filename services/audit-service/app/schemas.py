"""Pydantic request schemas for audit-service."""

from __future__ import annotations

from pydantic import BaseModel


class VerifyChainReq(BaseModel):
    partitionMonth: str
