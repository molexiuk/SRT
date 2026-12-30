export type OrgTab =
  | "hierarchy"
  | "teams"
  | "queues"
  | "users"
  | "roles"
  | "barriers"
  | "delegations"
  | "access";

export const ORG_TABS: OrgTab[] = [
  "hierarchy",
  "teams",
  "queues",
  "users",
  "roles",
  "barriers",
  "delegations",
  "access",
];

export const NODE_TYPES = [
  "GROUP",
  "REGION",
  "LEGAL_ENTITY",
  "DIVISION",
  "DEPARTMENT",
  "DESK",
  "TEAM",
];

export type FlashKind = "ok" | "err" | "warn";
export type FlashFn = (kind: FlashKind, msg: string) => void;

export interface LookupOption {
  value: string;
  label: string;
}

export interface OrgUnit {
  id: string;
  code: string;
  name: string;
  nodeType: string;
  parentId?: string | null;
  legalEntityId?: string | null;
  legalEntityCode?: string | null;
  regionCode?: string | null;
  timezone: string;
  defaultBarrierTags?: string[];
  active: boolean;
}

export interface TeamMember {
  userId: string;
  displayName: string;
  email: string;
  memberRole: string;
  isPrimary?: boolean;
}

export interface Team {
  id: string;
  code: string;
  name: string;
  orgUnitId: string;
  orgUnitCode?: string;
  managerUserId?: string | null;
  managerName?: string | null;
  active: boolean;
  members: TeamMember[];
}

export interface WorkQueue {
  id: string;
  code: string;
  name: string;
  teamId: string;
  teamName?: string;
  orgUnitId: string;
  legalEntityId?: string | null;
  legalEntityCode?: string | null;
  regionCode?: string | null;
  acceptanceMode: string;
  assignmentMode: string;
  businessCalendarCode: string;
  maxSensitivityTier?: string;
  clearedBarrierTags?: string[];
  active: boolean;
}

export interface QueueGrant {
  id: string;
  queueId: string;
  queueCode: string;
  principalType: string;
  principalId: string;
  principalName: string;
  queueRole: string;
}

export interface OrgUser {
  id: string;
  displayName: string;
  email: string;
  employeeId?: string | null;
  orgUnitId: string;
  orgUnitCode?: string;
  roleCodes?: string[];
  policyEpoch: number;
  active: boolean;
}

export interface Role {
  id: string;
  code: string;
  name: string;
  permissions: string[];
}

export interface RoleAssignment {
  id: string;
  userId: string;
  displayName: string;
  email: string;
  roleId: string;
  roleCode: string;
  scopeOrgUnitId?: string | null;
  scopeOrgCode?: string | null;
  scopeLevel: string;
  allowedLegalEntityCodes?: string[];
}

export interface BarrierClearance {
  id: string;
  userId: string;
  displayName: string;
  email: string;
  barrierCode: string;
  justification: string;
  validUntil?: string | null;
  status: string;
}

export interface Delegation {
  id: string;
  delegatorUserId: string;
  delegatorName: string;
  delegateUserId: string;
  delegateName: string;
  scopeType: string;
  reason?: string | null;
  validFrom: string;
  validUntil: string;
  status: string;
}

export interface EffectiveProfile {
  userId: string;
  tenantId?: string;
  displayName?: string;
  email?: string;
  policyEpoch: number;
  orgUnit?: { code: string; name: string };
  roleCodes?: string[];
  teams?: { code: string; role: string }[];
  queues?: { id?: string; code: string; name?: string; role: string }[];
  allowedOrgIds?: string[];
  clearedBarrierTags?: string[];
  restrictedPermissionLegalEntities?: Record<string, string[]>;
  permissions?: string[];
  informationBarriersEnabled?: boolean;
}

export interface AuthzDecision {
  allowed: boolean;
  decisionCode: string;
  policyEpoch: number;
  maskedFields?: string[];
}
