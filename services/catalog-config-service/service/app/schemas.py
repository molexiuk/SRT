"""Pydantic request schemas for catalog-config-service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CreateRequestTypeReq(BaseModel):
    code: str = Field(..., min_length=3, max_length=64)
    title: str = Field(..., min_length=3, max_length=200)
    description: str = ""
    assetClass: str = Field(..., min_length=2, max_length=48)
    defaultSensitivityTier: str = "PUBLIC_INTERNAL"
    defaultBarrierTags: list[str] = Field(default_factory=list)
    defaultSlaLabel: str = "8 hrs (4 hrs Critical)"
    initialQueueId: str | None = None
    initialSlaPolicyId: str | None = None
    bootstrapStarter: bool = True


class UpdateRequestTypeReq(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = None
    assetClass: str | None = Field(default=None, min_length=2, max_length=48)
    defaultSensitivityTier: str | None = None
    defaultBarrierTags: list[str] | None = None
    defaultSlaLabel: str | None = None
    active: bool | None = None


class ActivateVersionReq(BaseModel):
    kind: str = Field(..., pattern="^(FORM|WORKFLOW)$")
    versionId: str


class FormSchemaDraftReq(BaseModel):
    requestTypeCode: str
    changeSummary: str | None = None
    schemaDocument: dict[str, Any] | None = None
    cloneFromVersionId: str | None = None


class FormSchemaUpdateReq(BaseModel):
    changeSummary: str | None = None
    schemaDocument: dict[str, Any]


class PublishVersionReq(BaseModel):
    activate: bool = True


class ValidateReq(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    mode: str = "SUBMIT"


class WorkflowDraftReq(BaseModel):
    requestTypeCode: str
    changeSummary: str | None = None
    templateDocument: dict[str, Any] | None = None
    cloneFromVersionId: str | None = None


class WorkflowUpdateReq(BaseModel):
    changeSummary: str | None = None
    templateDocument: dict[str, Any]


class RoutingRuleInput(BaseModel):
    id: str | None = None
    priorityOrder: int = Field(..., ge=1, le=9999)
    isCatchAll: bool = False
    conditionAst: dict[str, Any] = Field(default_factory=dict)
    targetQueueId: str
    acceptanceMode: str = "DIRECT"
    slaPolicyId: str
    explanation: str = Field(..., min_length=3, max_length=240)


class ReplaceRoutingRulesReq(BaseModel):
    requestTypeCode: str
    rules: list[RoutingRuleInput] = Field(..., min_length=1)


class SlaPolicyReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    businessCalendarCode: str = Field(..., min_length=2, max_length=32)
    priorityTargets: dict[str, dict[str, float]]


class RoutingEvalReq(BaseModel):
    requestTypeCode: str
    legalEntityId: str
    priority: str = "MEDIUM"
    promotedColumns: dict[str, Any] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)
    submittedAt: str | None = None


class CreateBusinessCalendarReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    timezone: str = Field(default="UTC", max_length=64)
    workDays: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 5])
    openHour: int = Field(default=8, ge=0, le=23)
    closeHour: int = Field(default=18, ge=1, le=24)


class UpdateBusinessCalendarReq(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    workDays: list[int] | None = None
    openHour: int | None = Field(default=None, ge=0, le=23)
    closeHour: int | None = Field(default=None, ge=1, le=24)
    active: bool | None = None


class CreateHolidayReq(BaseModel):
    holidayDate: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    label: str = Field(..., min_length=2, max_length=160)


class AddBusinessHoursReq(BaseModel):
    startAt: str | None = None
    hours: float = Field(..., gt=0, le=8760)
