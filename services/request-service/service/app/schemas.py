"""Pydantic request schemas for request-service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CreateRequestCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requestTypeCode: str
    formSchemaVersionId: str
    title: str = Field(..., min_length=3, max_length=240)
    priority: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    legalEntityId: str
    payload: dict[str, Any] = Field(default_factory=dict)
    submit: bool = True


class PatchRequestCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, max_length=240)
    priority: str | None = Field(default=None, pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    payload: dict[str, Any] | None = None


class ReassignCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targetQueueId: str
    targetAssigneeUserId: str | None = None
    reasonCode: str
    handoffNote: str = Field(..., min_length=15, max_length=2000)
    taskCascadePolicy: str = Field(
        default="REASSIGN_OPEN_TASKS", pattern="^(REASSIGN_REQUEST_ONLY|REASSIGN_OPEN_TASKS)$"
    )


class StatusCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    targetStatus: str
    reasonCode: str
    note: str | None = None


class CommentCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    visibility: str = Field(default="PUBLIC", pattern="^(PUBLIC|INTERNAL_OPS)$")


class LinkCmd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    linkType: str
    targetRequestId: str | None = None
    externalSystem: str | None = None
    externalRefId: str | None = None


class CreateReasonCodeReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(..., min_length=2, max_length=64)
    label: str = Field(..., min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    sortOrder: int = Field(default=100, ge=0, le=9999)


class UpdateReasonCodeReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = Field(default=None, max_length=500)
    sortOrder: int | None = Field(default=None, ge=0, le=9999)
    active: bool | None = None
