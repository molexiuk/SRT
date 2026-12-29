"""Pre-seeded CIB/MO/BO developer personas."""

from __future__ import annotations

SEED_PERSONAS = [
    {
        "persona_id": "fo_rates_trader",
        "srt_user_id": "40000000-0000-4000-8000-000000000001",
        "subject": "sub_fo_rates_trader",
        "employee_id": "EMP-10001",
        "email": "alex.mercer@bank.example",
        "display_name": "Alex Mercer (FO Rates Trader)",
        "idp_groups": ["SRT_FRONT_OFFICE", "REGION_EMEA"],
        "description": "Submits SSI updates & settlement break requests; sees own requests (no internal ops notes).",
    },
    {
        "persona_id": "mo_trade_support",
        "srt_user_id": "40000000-0000-4000-8000-000000000002",
        "subject": "sub_mo_trade_support",
        "employee_id": "EMP-10002",
        "email": "priya.nair@bank.example",
        "display_name": "Priya Nair (MO Trade Support)",
        "idp_groups": ["SRT_MIDDLE_OFFICE", "REGION_EMEA"],
        "description": "Triages general queue, uploads docs on behalf of clients, creates one-time client links, reassigns work.",
    },
    {
        "persona_id": "bo_ssi_maker",
        "srt_user_id": "40000000-0000-4000-8000-000000000003",
        "subject": "sub_bo_ssi_maker",
        "employee_id": "EMP-10003",
        "email": "tom.hayes@bank.example",
        "display_name": "Tom Hayes (BO SSI Maker)",
        "idp_groups": ["SRT_BO_SSI", "REGION_EMEA"],
        "description": "Works SSI queue, verifies client docs (maker), issues one-time upload links. Cannot four-eyes approve own work.",
    },
    {
        "persona_id": "bo_ssi_checker",
        "srt_user_id": "40000000-0000-4000-8000-000000000004",
        "subject": "sub_bo_ssi_checker",
        "employee_id": "EMP-10004",
        "email": "elena.rostova@bank.example",
        "display_name": "Elena Rostova (BO SSI VP Checker)",
        "idp_groups": ["SRT_BO_SSI", "SRT_CHECKER", "REGION_EMEA"],
        "description": "Four-eyes SSI approver with unmasked bank account PII permission.",
    },
    {
        "persona_id": "bo_settlement_ops",
        "srt_user_id": "40000000-0000-4000-8000-000000000005",
        "subject": "sub_bo_settlement_ops",
        "employee_id": "EMP-10005",
        "email": "marcus.bell@bank.example",
        "display_name": "Marcus Bell (BO Settlement Fails)",
        "idp_groups": ["SRT_BO_SETTLEMENTS", "REGION_EMEA"],
        "description": "Resolves trade settlement fails and reassigns SSI root-cause items to BO SSI.",
    },
    {
        "persona_id": "bo_clearing_ops",
        "srt_user_id": "40000000-0000-4000-8000-000000000006",
        "subject": "sub_bo_clearing_ops",
        "employee_id": "EMP-10006",
        "email": "dana.kim@bank.example",
        "display_name": "Dana Kim (BO CCP Clearing AMER)",
        "idp_groups": ["SRT_BO_CLEARING", "REGION_AMER"],
        "description": "Handles US/LCH clearing breaks and allocation issues.",
    },
    {
        "persona_id": "ops_manager",
        "srt_user_id": "40000000-0000-4000-8000-000000000007",
        "subject": "sub_ops_manager",
        "employee_id": "EMP-10007",
        "email": "claire.dubois@bank.example",
        "display_name": "Claire Dubois (EMEA Ops Manager)",
        "idp_groups": ["SRT_OPS_MANAGER", "SRT_CHECKER", "REGION_EMEA"],
        "description": "Subtree visibility across EMEA MO/BO teams, cross-team reassignment & escalations.",
    },
    {
        "persona_id": "compliance_auditor",
        "srt_user_id": "40000000-0000-4000-8000-000000000008",
        "subject": "sub_compliance_auditor",
        "employee_id": "EMP-10008",
        "email": "david.chen@bank.example",
        "display_name": "David Chen (Compliance Auditor)",
        "idp_groups": ["SRT_COMPLIANCE", "SRT_AUDIT_READ"],
        "description": "Read-only surveillance access to immutable hash-chained audit trail.",
    },
]

PERSONAS_BY_ID = {p["persona_id"]: p for p in SEED_PERSONAS}
PERSONAS_BY_SUB = {p["subject"]: p for p in SEED_PERSONAS}
