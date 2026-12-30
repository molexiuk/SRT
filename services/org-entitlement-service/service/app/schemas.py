"""Pydantic request schemas for org-entitlement-service."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AuthzCheckReq(BaseModel):
    actorUserId: str
    onBehalfOfUserId: str | None = None
    permission: str
    resource: dict[str, Any] = Field(default_factory=dict)


class BatchCheckReq(BaseModel):
    checks: list[AuthzCheckReq]


class QueryScopeReq(BaseModel):
    actorUserId: str
    onBehalfOfUserId: str | None = None
    permission: str
    resourceType: str = "REQUEST"


class TargetQueueCompatReq(BaseModel):
    actorUserId: str
    targetQueueId: str
    resourceBarrierTags: list[str] = Field(default_factory=list)
    sensitivityTier: str = "PUBLIC_INTERNAL"


class CreateOrgUnitReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    nodeType: str = Field(..., pattern="^(GROUP|REGION|LEGAL_ENTITY|DIVISION|DEPARTMENT|DESK|TEAM)$")
    parentId: str | None = None
    legalEntityId: str | None = None
    regionCode: str | None = Field(default=None, max_length=16)
    timezone: str = Field(default="UTC", max_length=64)
    defaultBarrierTags: list[str] = Field(default_factory=list)


class UpdateOrgUnitReq(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    parentId: str | None = None
    legalEntityId: str | None = None
    regionCode: str | None = Field(default=None, max_length=16)
    timezone: str | None = Field(default=None, max_length=64)
    defaultBarrierTags: list[str] | None = None
    active: bool | None = None


class CreateTeamReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    orgUnitId: str
    managerUserId: str | None = None


class UpdateTeamReq(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    orgUnitId: str | None = None
    managerUserId: str | None = None
    active: bool | None = None


class TeamMemberReq(BaseModel):
    userId: str
    memberRole: str = Field(default="MEMBER", pattern="^(MEMBER|LEAD|MANAGER)$")
    isPrimary: bool = False


class CreateQueueReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=200)
    teamId: str
    orgUnitId: str
    regionCode: str | None = Field(default=None, max_length=16)
    legalEntityId: str | None = None
    acceptanceMode: str = Field(default="DIRECT", pattern="^(DIRECT|ACCEPT_REQUIRED)$")
    assignmentMode: str = Field(default="PULL", pattern="^(PULL|PUSH|ROUND_ROBIN)$")
    businessCalendarCode: str = Field(default="GLOBAL", max_length=32)
    clearedBarrierTags: list[str] = Field(default_factory=list)
    maxSensitivityTier: str = Field(
        default="CONFIDENTIAL",
        pattern="^(PUBLIC_INTERNAL|CONFIDENTIAL|PII_SENSITIVE|RESTRICTED_MNPI)$",
    )


class UpdateQueueReq(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    teamId: str | None = None
    orgUnitId: str | None = None
    regionCode: str | None = Field(default=None, max_length=16)
    legalEntityId: str | None = None
    acceptanceMode: str | None = Field(default=None, pattern="^(DIRECT|ACCEPT_REQUIRED)$")
    assignmentMode: str | None = Field(default=None, pattern="^(PULL|PUSH|ROUND_ROBIN)$")
    businessCalendarCode: str | None = Field(default=None, max_length=32)
    clearedBarrierTags: list[str] | None = None
    maxSensitivityTier: str | None = Field(
        default=None,
        pattern="^(PUBLIC_INTERNAL|CONFIDENTIAL|PII_SENSITIVE|RESTRICTED_MNPI)$",
    )
    active: bool | None = None


class QueueGrantReq(BaseModel):
    queueId: str
    principalType: str = Field(..., pattern="^(TEAM|USER)$")
    principalId: str
    queueRole: str = Field(default="WORKER", pattern="^(WORKER|CHECKER|SUPERVISOR|OBSERVER)$")


class CreateRoleReq(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=160)
    permissions: list[str] = Field(default_factory=list)


class UpdateRoleReq(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    permissions: list[str] | None = None


class RoleAssignmentReq(BaseModel):
    userId: str
    roleId: str
    scopeOrgUnitId: str | None = None
    scopeLevel: str = Field(default="EXACT", pattern="^(SELF|EXACT|SUBTREE)$")
    allowedLegalEntities: list[str] = Field(default_factory=list)


class CreateBarrierClearanceReq(BaseModel):
    userId: str
    barrierCode: str = Field(..., min_length=2, max_length=64)
    justification: str = Field(..., min_length=5, max_length=1000)
    validUntil: datetime | None = None


class CreateDelegationReq(BaseModel):
    delegatorUserId: str
    delegateUserId: str
    scopeType: str = Field(default="ALL", pattern="^(ALL|QUEUE|APPROVALS)$")
    reason: str = Field(default="", max_length=500)
    validFrom: datetime | None = None
    validUntil: datetime


class CreateUserReq(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    displayName: str = Field(..., min_length=2, max_length=200)
    primaryOrgUnitId: str
    employeeId: str | None = Field(default=None, max_length=64)
    externalSubject: str | None = Field(default=None, max_length=200)


class UpdateUserReq(BaseModel):
    displayName: str | None = Field(default=None, min_length=2, max_length=200)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    employeeId: str | None = Field(default=None, max_length=64)
    primaryOrgUnitId: str | None = None
    active: bool | None = None
