"""Seed data for asset classes and CIB/Capital Markets products."""

from __future__ import annotations

SEED_ASSET_CLASSES = [
    ("FIXED_INCOME", "Fixed Income & Rates", "MARKETS", "Government bonds, IG/HY credit, and rates cash securities."),
    ("EQUITIES", "Cash Equities", "MARKETS", "Global cash equity execution, allocations, and T+1/T+2 settlement."),
    ("FX", "Foreign Exchange", "MARKETS", "Spot, forwards, swaps, and CLS/nostro settlement flows."),
    ("OTC_DERIVATIVES", "OTC & Cleared Derivatives", "MARKETS", "IRS, CDS, and FX derivatives cleared at CCPs or bilateral."),
    ("REPOS", "Repos & Securities Financing", "MARKETS", "GC/special repos, triparty collateral, and securities lending."),
    ("SYNDICATED_LOANS", "Syndicated Loans & Agency", "INVESTMENT_BANKING", "Private-side lending facilities, amendments, and agent notices."),
]

SEED_PRODUCTS = [
    ("d1000000-0000-4000-8000-000000000001", "US_TREASURY", "US Treasury Notes & Bonds", "FIXED_INCOME", "T+1", "FEDWIRE", "FICC", "US_SIFMA", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000002", "EU_SOVEREIGN_BOND", "European Sovereign Bonds (EGB)", "FIXED_INCOME", "T+2", "EUROCLEAR", None, "TARGET2", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000003", "CORP_IG_BOND", "Investment Grade Corporate Bonds", "FIXED_INCOME", "T+2", "EUROCLEAR", None, "TARGET2", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000004", "US_CASH_EQUITY", "US Cash Equities", "EQUITIES", "T+1", "DTCC", "NSCC", "US_SIFMA", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL", "CM.CLEARING_BREAK"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000005", "EU_CASH_EQUITY", "EMEA Cash Equities", "EQUITIES", "T+2", "EUROCLEAR", "LCH_LTD", "TARGET2", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000006", "IRS_USD_SOFR", "USD SOFR Interest Rate Swap", "OTC_DERIVATIVES", "T+0", "DTCC", "LCH_SWAPCLEAR", "US_SIFMA", ["CM.SSI_UPDATE", "CM.CLEARING_BREAK"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000007", "IRS_EUR_EURIBOR", "EUR Euribor Interest Rate Swap", "OTC_DERIVATIVES", "T+0", "EUROCLEAR", "LCH_SWAPCLEAR", "TARGET2", ["CM.SSI_UPDATE", "CM.CLEARING_BREAK"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000008", "FX_SPOT", "G10 FX Spot", "FX", "T+2", "CLS", None, "GLOBAL", ["CM.SSI_UPDATE"], "PUBLIC_INTERNAL", []),
    ("d1000000-0000-4000-8000-000000000009", "GC_REPO", "General Collateral Repo", "REPOS", "T+0", "EUROCLEAR", "LCH_LTD", "TARGET2", ["CM.SSI_UPDATE", "CM.SETTLEMENT_FAIL"], "CONFIDENTIAL", []),
    ("d1000000-0000-4000-8000-000000000010", "TERM_LOAN_B", "Syndicated Term Loan B", "SYNDICATED_LOANS", "T+2", "LOANIQ", None, "GLOBAL", ["CIB.LOAN_AMENDMENT"], "RESTRICTED_MNPI", ["BARRIER:PRIVATE_SIDE_IB"]),
]
