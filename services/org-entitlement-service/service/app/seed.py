"""Canonical seed org hierarchy, teams, queues, users, roles, and assignments."""

from __future__ import annotations

ORG_GLOBAL = "10000000-0000-4000-8000-000000000001"
ORG_EMEA = "10000000-0000-4000-8000-000000000010"
ORG_AMER = "10000000-0000-4000-8000-000000000020"
LE_UK = "10000000-0000-4000-8000-000000000101"
LE_US = "10000000-0000-4000-8000-000000000102"
ORG_RATES_FO = "10000000-0000-4000-8000-000000000201"
ORG_MO_TS = "10000000-0000-4000-8000-000000000202"
ORG_BO_SSI = "10000000-0000-4000-8000-000000000203"
ORG_BO_FAILS = "10000000-0000-4000-8000-000000000204"
ORG_BO_CLEARING = "10000000-0000-4000-8000-000000000205"
ORG_COMPLIANCE = "10000000-0000-4000-8000-000000000206"

TEAM_RATES_FO = "20000000-0000-4000-8000-000000000001"
TEAM_MO_TS = "20000000-0000-4000-8000-000000000002"
TEAM_BO_SSI = "20000000-0000-4000-8000-000000000003"
TEAM_BO_FAILS = "20000000-0000-4000-8000-000000000004"
TEAM_BO_CLEARING = "20000000-0000-4000-8000-000000000005"
TEAM_COMPLIANCE = "20000000-0000-4000-8000-000000000006"

Q_SSI_EMEA = "30000000-0000-4000-8000-000000000001"
Q_SSI_AMER = "30000000-0000-4000-8000-000000000002"
Q_FAILS_EMEA = "30000000-0000-4000-8000-000000000003"
Q_FAILS_AMER = "30000000-0000-4000-8000-000000000004"
Q_CLEARING_AMER = "30000000-0000-4000-8000-000000000005"
Q_MO_TRIAGE = "30000000-0000-4000-8000-000000000006"

U_FO = "40000000-0000-4000-8000-000000000001"
U_MO = "40000000-0000-4000-8000-000000000002"
U_SSI_MAKER = "40000000-0000-4000-8000-000000000003"
U_SSI_CHECKER = "40000000-0000-4000-8000-000000000004"
U_FAILS = "40000000-0000-4000-8000-000000000005"
U_CLEARING = "40000000-0000-4000-8000-000000000006"
U_OPS_MGR = "40000000-0000-4000-8000-000000000007"
U_AUDIT = "40000000-0000-4000-8000-000000000008"

SEED_ORG_UNITS = [
    (ORG_GLOBAL, "GLOBAL", "Global Group", "GROUP", None, None, "GLOBAL"),
    (ORG_EMEA, "EMEA", "EMEA Region", "REGION", ORG_GLOBAL, None, "EMEA"),
    (ORG_AMER, "AMER", "AMER Region", "REGION", ORG_GLOBAL, None, "AMER"),
    (LE_UK, "LE_BANK_PLC_UK", "Bank PLC (UK)", "LEGAL_ENTITY", ORG_EMEA, LE_UK, "EMEA"),
    (LE_US, "LE_BANK_NA_US", "Bank NA Broker-Dealer (US)", "LEGAL_ENTITY", ORG_AMER, LE_US, "AMER"),
    (ORG_RATES_FO, "EMEA_RATES_DESK", "EMEA Rates Trading Desk", "DESK", LE_UK, LE_UK, "EMEA"),
    (ORG_MO_TS, "EMEA_MO_TS", "EMEA MO Trade Support", "DEPARTMENT", LE_UK, LE_UK, "EMEA"),
    (ORG_BO_SSI, "EMEA_BO_SSI", "BO SSI & Static Data", "TEAM", ORG_MO_TS, LE_UK, "EMEA"),
    (ORG_BO_FAILS, "EMEA_BO_SETT_FAILS", "BO Trade Settlement Fails", "TEAM", ORG_MO_TS, LE_UK, "EMEA"),
    (ORG_BO_CLEARING, "AMER_BO_CLEARING", "AMER BO CCP Clearing", "TEAM", LE_US, LE_US, "AMER"),
    (ORG_COMPLIANCE, "CORP_COMPLIANCE", "Global Compliance & Audit", "DEPARTMENT", ORG_GLOBAL, None, "GLOBAL"),
]

SEED_TEAMS = [
    (TEAM_RATES_FO, "TEAM_RATES_FO", "EMEA Rates FO", ORG_RATES_FO, None),
    (TEAM_MO_TS, "TEAM_EMEA_MO_TS", "EMEA MO Trade Support", ORG_MO_TS, U_OPS_MGR),
    (TEAM_BO_SSI, "TEAM_EMEA_BO_SSI", "BO SSI & Static Data", ORG_BO_SSI, U_OPS_MGR),
    (TEAM_BO_FAILS, "TEAM_EMEA_BO_FAILS", "BO Trade Settlement Fails", ORG_BO_FAILS, U_OPS_MGR),
    (TEAM_BO_CLEARING, "TEAM_AMER_BO_CLEARING", "AMER BO CCP Clearing", ORG_BO_CLEARING, None),
    (TEAM_COMPLIANCE, "TEAM_COMPLIANCE", "Compliance & Audit", ORG_COMPLIANCE, None),
]

SEED_QUEUES = [
    (Q_SSI_EMEA, "BO_SSI_EMEA_FI", "BO SSI — EMEA Fixed Income", TEAM_BO_SSI, ORG_BO_SSI, "EMEA", LE_UK, "DIRECT", "TARGET2"),
    (Q_SSI_AMER, "BO_SSI_AMER_EQ", "BO SSI — AMER Equities", TEAM_BO_SSI, ORG_BO_SSI, "AMER", LE_US, "ACCEPT_REQUIRED", "US_SIFMA"),
    (Q_FAILS_EMEA, "BO_SETTLEMENT_FAILS_EMEA", "BO Settlement Fails — EMEA", TEAM_BO_FAILS, ORG_BO_FAILS, "EMEA", LE_UK, "DIRECT", "TARGET2"),
    (Q_FAILS_AMER, "BO_SETTLEMENT_FAILS_AMER", "BO Settlement Fails — AMER T+1", TEAM_BO_FAILS, ORG_BO_FAILS, "AMER", LE_US, "ACCEPT_REQUIRED", "US_SIFMA"),
    (Q_CLEARING_AMER, "BO_CLEARING_AMER_LCH", "BO CCP Clearing — AMER / LCH", TEAM_BO_CLEARING, ORG_BO_CLEARING, "AMER", LE_US, "DIRECT", "US_SIFMA"),
    (Q_MO_TRIAGE, "MO_GENERAL_TRIAGE_GLOBAL", "MO General Triage Queue", TEAM_MO_TS, ORG_MO_TS, "GLOBAL", LE_UK, "DIRECT", "GLOBAL"),
]

SEED_USERS = [
    (U_FO, "sub_fo_rates_trader", "EMP-10001", "alex.mercer@bank.example", "Alex Mercer", ORG_RATES_FO),
    (U_MO, "sub_mo_trade_support", "EMP-10002", "priya.nair@bank.example", "Priya Nair", ORG_MO_TS),
    (U_SSI_MAKER, "sub_bo_ssi_maker", "EMP-10003", "tom.hayes@bank.example", "Tom Hayes", ORG_BO_SSI),
    (U_SSI_CHECKER, "sub_bo_ssi_checker", "EMP-10004", "elena.rostova@bank.example", "Elena Rostova", ORG_BO_SSI),
    (U_FAILS, "sub_bo_settlement_ops", "EMP-10005", "marcus.bell@bank.example", "Marcus Bell", ORG_BO_FAILS),
    (U_CLEARING, "sub_bo_clearing_ops", "EMP-10006", "dana.kim@bank.example", "Dana Kim", ORG_BO_CLEARING),
    (U_OPS_MGR, "sub_ops_manager", "EMP-10007", "claire.dubois@bank.example", "Claire Dubois", ORG_MO_TS),
    (U_AUDIT, "sub_compliance_auditor", "EMP-10008", "david.chen@bank.example", "David Chen", ORG_COMPLIANCE),
]

SEED_MEMBERSHIPS = [
    (U_FO, TEAM_RATES_FO, True, "MEMBER"),
    (U_MO, TEAM_MO_TS, True, "MEMBER"),
    (U_SSI_MAKER, TEAM_BO_SSI, True, "MEMBER"),
    (U_SSI_CHECKER, TEAM_BO_SSI, True, "LEAD"),
    (U_FAILS, TEAM_BO_FAILS, True, "MEMBER"),
    (U_CLEARING, TEAM_BO_CLEARING, True, "MEMBER"),
    (U_OPS_MGR, TEAM_MO_TS, True, "MANAGER"),
    (U_OPS_MGR, TEAM_BO_SSI, False, "MANAGER"),
    (U_OPS_MGR, TEAM_BO_FAILS, False, "MANAGER"),
    (U_AUDIT, TEAM_COMPLIANCE, True, "MEMBER"),
]

SEED_QUEUE_GRANTS = [
    (Q_MO_TRIAGE, "TEAM", TEAM_MO_TS, "WORKER"),
    (Q_SSI_EMEA, "TEAM", TEAM_BO_SSI, "WORKER"),
    (Q_SSI_AMER, "TEAM", TEAM_BO_SSI, "WORKER"),
    (Q_SSI_EMEA, "USER", U_SSI_CHECKER, "CHECKER"),
    (Q_SSI_AMER, "USER", U_SSI_CHECKER, "CHECKER"),
    (Q_FAILS_EMEA, "TEAM", TEAM_BO_FAILS, "WORKER"),
    (Q_FAILS_AMER, "TEAM", TEAM_BO_FAILS, "WORKER"),
    (Q_CLEARING_AMER, "TEAM", TEAM_BO_CLEARING, "WORKER"),
]

_FO_PERMS = [
    "request:case:create", "request:case:read", "request:case:update",
    "request:case:submit", "request:case:comment_public",
    "document:file:upload", "document:file:download", "catalog:config:read",
    "customer:record:read", "product:record:read",
]
_OPS_PERMS = _FO_PERMS + [
    "request:case:read_internal", "request:case:comment_internal",
    "request:case:reassign_internal", "request:case:reassign_cross_team",
    "workflow:task:read", "workflow:task:claim", "workflow:task:complete",
    "workflow:task:reassign", "document:file:verify", "document:file:reject",
    "document:upload_link:create", "document:upload_link:revoke",
]
_CHECKER_PERMS = _OPS_PERMS + [
    "workflow:task:approve", "workflow:task:reject",
    "request:field:read_bank_details", "request:field:write_bank_details",
]
_MGR_PERMS = _CHECKER_PERMS + [
    "request:case:override_sla", "workflow:task:add_adhoc",
    "document:file:place_hold", "document:file:release_hold", "document:type:manage", "audit:log:read",
    "customer:record:write", "product:record:write",
    "catalog:config:author", "catalog:routing:manage",
    "entitlement:org:manage",
]

ALL_PERMISSIONS = sorted(set(_MGR_PERMS + ["audit:log:export"]))
_AUDIT_PERMS = ["audit:log:read", "audit:log:export", "catalog:config:read", "customer:record:read", "product:record:read"]

SEED_ROLES = [
    ("50000000-0000-4000-8000-000000000001", "FRONT_OFFICE_SUBMITTER", "Front Office Submitter", _FO_PERMS),
    ("50000000-0000-4000-8000-000000000002", "OPS_SPECIALIST", "Middle/Back Office Specialist", _OPS_PERMS),
    ("50000000-0000-4000-8000-000000000003", "OPS_CHECKER", "Four-Eyes VP Checker", _CHECKER_PERMS),
    ("50000000-0000-4000-8000-000000000004", "OPS_MANAGER", "Operations Manager (Subtree)", _MGR_PERMS),
    ("50000000-0000-4000-8000-000000000005", "COMPLIANCE_AUDITOR", "Compliance Auditor (Read-Only)", _AUDIT_PERMS),
]

SEED_ROLE_ASSIGNMENTS = [
    (U_FO, "50000000-0000-4000-8000-000000000001", ORG_RATES_FO, "EXACT"),
    (U_MO, "50000000-0000-4000-8000-000000000002", ORG_MO_TS, "SUBTREE"),
    (U_SSI_MAKER, "50000000-0000-4000-8000-000000000002", ORG_BO_SSI, "EXACT"),
    (U_SSI_CHECKER, "50000000-0000-4000-8000-000000000003", ORG_BO_SSI, "EXACT"),
    (U_FAILS, "50000000-0000-4000-8000-000000000002", ORG_BO_FAILS, "EXACT"),
    (U_CLEARING, "50000000-0000-4000-8000-000000000002", ORG_BO_CLEARING, "EXACT"),
    (U_OPS_MGR, "50000000-0000-4000-8000-000000000004", ORG_MO_TS, "SUBTREE"),
    (U_AUDIT, "50000000-0000-4000-8000-000000000005", ORG_GLOBAL, "SUBTREE"),
]
