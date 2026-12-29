"""Pydantic request schemas for workflow-task-service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CompleteTaskBody(BaseModel):
    outputPayload: dict[str, Any] = Field(default_factory=dict)
    externalConfirmationRef: str | None = None
    note: str | None = None


class DecisionBody(BaseModel):
    reasonCode: str | None = None
    note: str = ""
    reopenTaskCode: str | None = None


class ReassignTaskBody(BaseModel):
    targetQueueId: str
    targetUserId: str | None = None
    reasonCode: str
    note: str = Field(..., min_length=10)


class AdhocTaskBody(BaseModel):
    title: str = Field(..., min_length=3, max_length=240)
    taskType: str = Field(
        default="ACTION",
        pattern="^(ACTION|DOC_VERIFICATION|FOUR_EYES_APPROVAL|EXTERNAL_SYSTEM_UPDATE|RECONCILIATION)$",
    )
    slaHours: int = Field(default=4, ge=1, le=168)
    targetQueueId: str | None = None
