export type DocTab = "documents" | "types" | "formats";
export const DOC_TABS: readonly DocTab[] = ["documents", "types", "formats"] as const;

export type FlashKind = "ok" | "err" | "warn";
export type FlashFn = (kind: FlashKind, message: string) => void;

export interface LookupOption {
  value: string;
  label: string;
}

export const DEFAULT_SENSITIVITY_TIERS: LookupOption[] = [
  { value: "PUBLIC_INTERNAL", label: "Public / Internal" },
  { value: "CONFIDENTIAL", label: "Confidential" },
  { value: "PII_SENSITIVE", label: "PII Sensitive" },
  { value: "RESTRICTED_MNPI", label: "Restricted MNPI" },
];

export interface FileFormatPolicy {
  mimeType: string;
  label: string;
  category: string;
  extensions: string[];
  validatorKind: string;
  maxSizeBytes: number;
  enabled: boolean;
  updatedAt?: string | null;
}

export interface VerificationCheckDef {
  checkKey: string;
  label: string;
}

export interface DocumentType {
  code: string;
  label: string;
  description: string;
  category: string;
  allowedMimeTypes: string[];
  maxSizeBytes: number;
  defaultRetentionDays: number;
  defaultSensitivityTier: string;
  verificationChecklist: VerificationCheckDef[];
  active: boolean;
  updatedAt?: string | null;
}

export interface DocumentRecord {
  id: string;
  requestId: string;
  taskId?: string | null;
  sourceChannel: string;
  documentType: string;
  fileName: string;
  contentType: string;
  sizeBytes: number;
  sha256Hex: string;
  versionNumber: number;
  supersedesDocumentId?: string | null;
  scanStatus: string;
  verificationStatus: string;
  verificationChecklist?: { checkKey: string; label?: string; passed: boolean; note?: string }[] | null;
  verifiedByUserId?: string | null;
  verifiedAt?: string | null;
  rejectionReason?: string | null;
  quarantineReason?: string | null;
  sensitivityTier: string;
  barrierTags: string[];
  legalHold: boolean;
  legalHoldReason?: string | null;
  legalHoldByUserId?: string | null;
  legalHoldAt?: string | null;
  retentionUntil?: string | null;
  uploadedByUserId?: string | null;
  deletedAt?: string | null;
  createdAt: string;
}

export interface UploadLinkRecord {
  linkId: string;
  requestNumberLabel: string;
  allowedDocumentTypes: string[];
  maxFiles: number;
  usedCount: number;
  recipientHint?: string | null;
  expiresAt: string;
  expired: boolean;
  revoked: boolean;
  consumed: boolean;
}
