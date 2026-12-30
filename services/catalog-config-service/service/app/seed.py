"""Deterministic seed IDs, starter templates, workflow templates, and fallback lookups."""

from __future__ import annotations

VER_FORM_SSI = "60000000-0000-4000-8000-000000000001"
VER_FORM_FAIL = "60000000-0000-4000-8000-000000000002"
VER_FORM_CLEAR = "60000000-0000-4000-8000-000000000003"
VER_WF_SSI = "70000000-0000-4000-8000-000000000001"
VER_WF_FAIL = "70000000-0000-4000-8000-000000000002"
VER_WF_CLEAR = "70000000-0000-4000-8000-000000000003"

Q_SSI_EMEA = "30000000-0000-4000-8000-000000000001"
Q_SSI_AMER = "30000000-0000-4000-8000-000000000002"
Q_FAILS_EMEA = "30000000-0000-4000-8000-000000000003"
Q_FAILS_AMER = "30000000-0000-4000-8000-000000000004"
Q_CLEARING_AMER = "30000000-0000-4000-8000-000000000005"
Q_MO_TRIAGE = "30000000-0000-4000-8000-000000000006"

TEAM_BO_SSI = "20000000-0000-4000-8000-000000000003"
TEAM_BO_FAILS = "20000000-0000-4000-8000-000000000004"
TEAM_BO_CLEARING = "20000000-0000-4000-8000-000000000005"
TEAM_MO_TS = "20000000-0000-4000-8000-000000000002"

ORG_BO_SSI = "10000000-0000-4000-8000-000000000203"
ORG_BO_FAILS = "10000000-0000-4000-8000-000000000204"
ORG_BO_CLEARING = "10000000-0000-4000-8000-000000000205"
ORG_MO_TS = "10000000-0000-4000-8000-000000000202"

LE_UK = "10000000-0000-4000-8000-000000000101"
LE_US = "10000000-0000-4000-8000-000000000102"

SLA_SSI = "80000000-0000-4000-8000-000000000001"
SLA_FAIL = "80000000-0000-4000-8000-000000000002"

WF_SSI_TEMPLATE = {
    "templateFormatVersion": "1.0",
    "requestTypeCode": "CM.SSI_UPDATE",
    "name": "SSI Update Verification & Four-Eyes Workflow",
    "tasks": [
        {"taskCode": "T1_TRIAGE", "title": "Duplicate & Active Trade Impact Check", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 1},
        {"taskCode": "T2_CLIENT_DOC", "title": "Collect Signed Client SSI Confirmation Letter", "taskType": "CLIENT_DOC_COLLECTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "requiredDocumentTypes": ["SSI_CONFIRMATION_LETTER"], "slaHours": 24},
        {"taskCode": "T3_CALLBACK", "title": "Independent Recorded Client Callback", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "activationCondition": {"field": "beneficiary_changed", "op": "eq", "value": True}, "slaHours": 4},
        {"taskCode": "T4_DOC_VERIFY", "title": "Verify Client Letter & Mandate Signatures (Maker)", "taskType": "DOC_VERIFICATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "requiredDocumentTypes": ["SSI_CONFIRMATION_LETTER"], "onRejectReopenTaskCode": "T2_CLIENT_DOC", "slaHours": 2},
        {"taskCode": "T5_FOUR_EYES", "title": "Four-Eyes Final SSI Approval (Checker)", "taskType": "FOUR_EYES_APPROVAL", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "distinctFromTaskCodes": ["T3_CALLBACK", "T4_DOC_VERIFY"], "minApproverRole": "OPS_CHECKER", "onRejectReopenTaskCode": "T2_CLIENT_DOC", "slaHours": 2},
        {"taskCode": "T6_UPDATE_SSI", "title": "Update SSI Golden Source (ALERT / Static DB)", "taskType": "EXTERNAL_SYSTEM_UPDATE", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "captureExternalRef": True, "slaHours": 2},
        {"taskCode": "T7_RECONCILE", "title": "Confirm Live Status & Notify Settlements", "taskType": "RECONCILIATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 1},
    ],
    "edges": [
        {"from": "T1_TRIAGE", "to": "T2_CLIENT_DOC"},
        {"from": "T1_TRIAGE", "to": "T3_CALLBACK"},
        {"from": "T2_CLIENT_DOC", "to": "T4_DOC_VERIFY"},
        {"from": "T3_CALLBACK", "to": "T5_FOUR_EYES"},
        {"from": "T4_DOC_VERIFY", "to": "T5_FOUR_EYES"},
        {"from": "T5_FOUR_EYES", "to": "T6_UPDATE_SSI"},
        {"from": "T6_UPDATE_SSI", "to": "T7_RECONCILE"},
    ],
}

WF_FAIL_TEMPLATE = {
    "templateFormatVersion": "1.0",
    "requestTypeCode": "CM.SETTLEMENT_FAIL",
    "name": "Trade Settlement Fail Investigation Workflow",
    "tasks": [
        {"taskCode": "T1_VALIDATE_TMS", "title": "Validate Trade Economics vs. TMS & CSD", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 1},
        {"taskCode": "T2_CPTY_CHASE", "title": "Counterparty / Custodian Outreach", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 2},
        {"taskCode": "T3_RECAP_VERIFY", "title": "Verify Trade Recap / FO Approval", "taskType": "DOC_VERIFICATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "requiredDocumentTypes": ["TRADE_RECAP"], "activationCondition": {"field": "fail_reason", "op": "in", "value": ["PRICE_DIFF", "QUANTITY_DIFF", "DK_UNKNOWN"]}, "slaHours": 2},
        {"taskCode": "T4_SETTLE_CONFIRM", "title": "Confirm Matched / Settled at CSD", "taskType": "RECONCILIATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "captureExternalRef": True, "slaHours": 2},
    ],
    "edges": [
        {"from": "T1_VALIDATE_TMS", "to": "T2_CPTY_CHASE"},
        {"from": "T2_CPTY_CHASE", "to": "T3_RECAP_VERIFY"},
        {"from": "T3_RECAP_VERIFY", "to": "T4_SETTLE_CONFIRM"},
    ],
}

WF_CLEAR_TEMPLATE = {
    "templateFormatVersion": "1.0",
    "requestTypeCode": "CM.CLEARING_BREAK",
    "name": "CCP Clearing Break Remediation Workflow",
    "tasks": [
        {"taskCode": "T1_INSPECT_CCP", "title": "Inspect CCP Rejection Code & Credit Headroom", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 1},
        {"taskCode": "T2_ALLOC_DOC", "title": "Collect Client Allocation Advice", "taskType": "CLIENT_DOC_COLLECTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "activationCondition": {"field": "break_type", "op": "eq", "value": "UNALLOCATED_BLOCK"}, "requiredDocumentTypes": ["CLEARING_ALLOCATION_ADVICE"], "slaHours": 3},
        {"taskCode": "T3_RESUBMIT", "title": "Resubmit / Novate in Clearing Middleware", "taskType": "EXTERNAL_SYSTEM_UPDATE", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "captureExternalRef": True, "slaHours": 1},
        {"taskCode": "T4_CONFIRM_CLEARED", "title": "Verify CLEARED Status & Matching UTI at CCP", "taskType": "RECONCILIATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 1},
    ],
    "edges": [
        {"from": "T1_INSPECT_CCP", "to": "T2_ALLOC_DOC"},
        {"from": "T2_ALLOC_DOC", "to": "T3_RESUBMIT"},
        {"from": "T3_RESUBMIT", "to": "T4_CONFIRM_CLEARED"},
    ],
}

FALLBACK_LOOKUPS = {
    "legal_entities": [
        {"value": LE_UK, "label": "Bank PLC (UK) — LE_BANK_PLC_UK", "meta": {"region": "EMEA"}},
        {"value": LE_US, "label": "Bank NA Broker-Dealer (US) — LE_BANK_NA_US", "meta": {"region": "AMER"}},
    ],
    "counterparties": [
        {"value": "CPTY-BLACKROCK-EU", "label": "BlackRock Fixed Income Europe Ltd (LEI: 549300BLKR0001)", "meta": {"tier": "TIER_1"}},
        {"value": "CPTY-PIMCO-US", "label": "PIMCO Global Bond Fund (LEI: 549300PIMC0002)", "meta": {"tier": "TIER_1"}},
        {"value": "CPTY-CITADEL-EQ", "label": "Citadel Securities LLC (LEI: 549300CITD0003)", "meta": {"tier": "TIER_1"}},
        {"value": "CPTY-NORGES-BK", "label": "Norges Bank Investment Management (LEI: 549300NBIM0004)", "meta": {"tier": "SOVEREIGN"}},
        {"value": "CPTY-BRIDGEWATER", "label": "Bridgewater Pure Alpha Fund (LEI: 549300BRDG0005)", "meta": {"tier": "TIER_1"}},
        {"value": "CPTY-VANGUARD-UK", "label": "Vanguard Asset Management UK (LEI: 549300VANG0006)", "meta": {"tier": "TIER_1"}},
    ],
}


def build_starter_form(code: str, title: str, description: str, asset_class: str) -> dict:
    return {
        "schemaFormatVersion": "1.0",
        "requestTypeCode": code,
        "title": title,
        "description": description,
        "assetClassCode": asset_class,
        "sections": [{"id": "sec_overview", "title": "Request Overview", "columns": 2, "fieldKeys": ["account_code", "summary_notes"]}],
        "fields": [
            {
                "key": "counterparty_id",
                "label": "Client / Counterparty (derived from Account)",
                "dataType": "entity_lookup",
                "componentType": "entity_lookup",
                "required": False,
                "promotedColumn": "counterparty_id",
                "lookupSource": {"sourceKey": "counterparties", "searchable": True},
            },
            {
                "key": "account_code",
                "label": "Counterparty / Account",
                "helpText": "Search by counterparty name, code, LEI, MDM ID, account code, or ALERT ID.",
                "dataType": "entity_lookup",
                "componentType": "account_lookup",
                "required": True,
                "promotedColumn": "account_code",
                "lookupSource": {"sourceKey": "accounts", "searchable": True, "autoFill": {"counterparty_id": "customerCode"}},
            },
            {
                "key": "summary_notes",
                "label": "Request Details",
                "dataType": "string",
                "componentType": "textarea",
                "required": True,
                "colSpan": 2,
                "validation": {"minLength": 5, "maxLength": 2000},
            },
        ],
        "rules": [],
        "documentRequirements": [],
    }


def build_starter_workflow(code: str, title: str) -> dict:
    return {
        "templateFormatVersion": "1.0",
        "requestTypeCode": code,
        "name": f"{title} Standard Workflow",
        "tasks": [
            {"taskCode": "T1_TRIAGE", "title": "Initial Intake Triage", "taskType": "ACTION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 2},
            {"taskCode": "T2_RESOLVE", "title": "Execute & Confirm Resolution", "taskType": "RECONCILIATION", "queueBinding": {"mode": "INHERIT_REQUEST_QUEUE"}, "slaHours": 4},
        ],
        "edges": [{"from": "T1_TRIAGE", "to": "T2_RESOLVE"}],
    }
