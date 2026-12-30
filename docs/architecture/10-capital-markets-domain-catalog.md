# 10 — CIB & Capital Markets Domain Catalog (Seed Scenarios)

This catalog documents concrete initial request types representing the breadth of **Corporate & Investment Banking** and **Capital Markets** middle/back office operations. All scenarios run on the **same generic metadata engine** — zero bespoke frontend pages or per-product database tables.

> **Phase 1 Seed Status:** `CM.SSI_UPDATE`, `CM.SETTLEMENT_FAIL`, and `CM.CLEARING_BREAK` are all seeded in `catalog-config-service` and verified live, integrated with `customer-service` (`account_code` / `account_lookup` / `autoFill`) and `product-service` lookups plus `rules-engine-service` AST evaluation.

---

## 1. Taxonomy Overview

| Asset Class / Domain | Request Type Code | Target Ops Teams | Typical Urgency / SLA | Barrier Default |
| --- | --- | --- | --- | --- |
| **Static Data & SSIs** | `CM.SSI_UPDATE` | SSI Static Data (Regional) | High (T-1 cutoff, 4–8 bus hrs) | `PUBLIC_INTERNAL` (bank acct PII masked) |
| **Trade Settlement** | `CM.SETTLEMENT_FAIL` | Trade Settlement Fails, Stock Loan, Client Service | Critical (T+1 US / T+2 EU, 2–4 bus hrs) | `PUBLIC_INTERNAL` |
| **Clearing & CCP** | `CM.CLEARING_BREAK` | CCP Clearing Ops, Trade Support, Prime Brokerage | Critical (Intraday cutoff, 1–3 bus hrs) | `PUBLIC_INTERNAL` |
| **Confirmations & Affirmation** | `CM.CONFIRM_MISMATCH` | Confirmations / Affirmation Team, FO Sales | High (Same day / T+1) | `PUBLIC_INTERNAL` |
| **Collateral & Margin** | `CM.COLLATERAL_DISPUTE` | Collateral Management, Valuations / Risk | High (Same-day margin call cutoff) | `CONFIDENTIAL` |
| **Corporate Actions** | `CM.CORP_ACTION_ELECTION` | Corporate Actions Ops, Custody | Critical (Hard market deadline) | `PUBLIC_INTERNAL` |
| **Client Lifecycle / KYC** | `CIB.KYC_DOC_REFRESH` | KYC Ops, Client Onboarding, Legal | Medium–High (5–15 bus days) | `CONFIDENTIAL` + `PII_SENSITIVE` |
| **Corporate Lending / Agency** | `CIB.LOAN_AMENDMENT` | Loan Ops, Syndicate Desk, Legal | High (2–5 bus days) | **`BARRIER:PRIVATE_SIDE_IB`** |

---

## 2. Deep-Dive Scenario 1: Settlement Standing Instructions Update (`CM.SSI_UPDATE`)

> Full JSON example: [ssi-update-form-v1.json](../../contracts/schemas/examples/ssi-update-form-v1.json)

- **Submitters:** Front Office Sales/Trading, Middle Office Client Service, Coverage Bankers.
- **Routing Rule:** `region + asset_class + currency` → e.g. `BO_SSI_EMEA_FI`, `BO_SSI_AMER_EQ`, `BO_SSI_FX_GLOBAL`.
- **Key Dynamic Fields:**
  - Request subtype (`NEW_SSI`, `AMEND_SSI`, `DEACTIVATE_SSI`, `ADD_CORRESPONDENT`)
  - Legal entity, counterparty (`entity_lookup`), effective date
  - Asset class (`FIXED_INCOME`, `EQUITIES`, `FX`, `OTC_DERIVATIVES`, `REPOS`), settlement currency, market/CSD (`DTCC`, `EUROCLEAR`, `CLEARSTREAM`, `CREST`, `FEDWIRE`, `JASDEC`)
  - Conditional fields: `depository_bic`, `agent_account_number` / `iban` (tagged `PII_SENSITIVE`), `pset_bic`, `dtc_participant_id` (shown only when `market == DTCC`), `further_credit_account` (conditional), repeatable grid of affected account codes
  - Reason / urgency (e.g., pending T+1 trade settlement flag + linked `trade_id`)
- **Required Documents (conditional):**
  - Always: `SSI_CONFIRMATION_LETTER` (on client letterhead or authenticated SWIFT/ALERT reference)
  - Conditional (bank acct changed / new beneficiary): `AUTHORIZED_SIGNATORY_EVIDENCE` + `CALLBACK_EVIDENCE`
- **Task DAG:**
  1. `T1: ACTION` — Duplicate & active-trade impact check (`BO_SSI_*`)
  2. `T2: CLIENT_DOC_COLLECTION` — Collect signed SSI letter (parallel with T3)
  3. `T3: ACTION` — Independent recorded callback to pre-registered contact (conditional: non-ALERT / new beneficiary)
  4. `T4: DOC_VERIFICATION` — Verify letterhead, mandate signature, BIC/IBAN check digit (`maker`)
  5. `T5: FOUR_EYES_APPROVAL` — Senior SSI checker approves (`checker ≠ T3, T4`)
  6. `T6: EXTERNAL_SYSTEM_UPDATE` — Update SSI Golden Source (ALERT / internal static DB) + capture ref ID
  7. `T7: RECONCILIATION` — Notify Settlements of pending trades affected & confirm live status
- **Common Misroute / Reassignment:** Submitted to Cash Equities SSI when actually an OTC Derivative cashflow SSI → reassigned with `MISROUTED_PRODUCT` to `BO_SSI_DERIVATIVES`.

---

## 3. Deep-Dive Scenario 2: Trade Settlement Fail / Break (`CM.SETTLEMENT_FAIL`)

> Full JSON example: [trade-settlement-break-v1.json](../../contracts/schemas/examples/trade-settlement-break-v1.json)

- **Submitters:** Trade Support, Settlements, FO Desk Assistants, Sales Coverage.
- **Routing Rule:** `settlement_venue + asset_class + fail_category` → `BO_SETTLEMENT_FAILS_EMEA`, `BO_SETTLEMENT_FAILS_AMER_T1`, `BO_STOCK_LOAN_DESK` (shortage).
- **Key Dynamic Fields:**
  - `trade_id` (promoted), `isin` / `cusip` (promoted), `counterparty_id` (promoted), `settlement_date` (promoted), `currency` + `notional_amount` (promoted)
  - Fail direction (`DELIVER_SIDE` vs `RECEIVE_SIDE`), fail reason code (`DK_UNKNOWN`, `SHORT_POSITION`, `SSI_MISMATCH`, `CASH_INSUFFICIENT`, `PRICE_DIFF`, `QUANTITY_DIFF`, `MISSING_ALLOCATION`, `CUTOFF_MISSED`)
  - Repo/buy-in penalty exposure (e.g., CSDR penalty flag for EU securities, T+1 penalty indicator), custodian/CSD ref, repeatable grid of partial settlement legs
- **Conditional Cross-Team Trigger:** If `fail_reason == SSI_MISMATCH`, specialist creates linked `CM.SSI_UPDATE` request (or reassigns root-cause task to `BO_SSI_*`). If `SHORT_POSITION`, spawns task to `BO_STOCK_LOAN_DESK`.
- **Task DAG:**
  1. `T1: ACTION` — Validate trade economics vs. TMS & CSD status (`DTCC`/`Euroclear`)
  2. `T2: ACTION` — Counterparty / custodian outreach (capture chaser ref & ETA)
  3. `T3: ACTION` (conditional: `SHORT_POSITION`) — Securities lending borrow request / partial delivery check
  4. `T4: DOC_VERIFICATION` (conditional: `PRICE_DIFF` / cancel-rebook) — Verify amended trade recap / FO email approval
  5. `T5: FOUR_EYES_APPROVAL` (conditional: cancel/rebook or CSDR buy-in > threshold) — Desk Lead / Ops VP sign-off
  6. `T6: RECONCILIATION` — Confirm matched/settled status in CSD + record settlement ref
- **SLA:** Escalation at `75%` of market cutoff; critical auto-page to Desk COO for fails `> $25M` or approaching CSDR buy-in deadline.

---

## 4. Deep-Dive Scenario 3: Clearing / CCP Break & Allocation Issue (`CM.CLEARING_BREAK`)

> Full JSON example: [clearing-issue-v1.json](../../contracts/schemas/examples/clearing-issue-v1.json)

- **Submitters:** Front Office Execution Desk, MO Trade Support, Prime Brokerage Client Service.
- **Routing Rule:** `ccp_venue + asset_class + region` → `BO_CLEARING_LCH`, `BO_CLEARING_CME`, `BO_CLEARING_ICE`, `BO_CLEARING_DTCC`.
- **Key Dynamic Fields:**
  - `ccp_venue` (`LCH_SWAPCLEAR`, `LCH_LTD`, `CME`, `ICE_CLEAR`, `EUREX`, `OCC`, `NSCC`, `JSCC`), `clearing_member_account`, `trade_date`, `execution_venue` (`SEF`, `MTF`, `EXCHANGE`, `OTC`), `usi_uti` (Unique Transaction Identifier)
  - Break type (`UNALLOCATED_BLOCK`, `REJECTED_AT_CCP`, `LIMIT_BREACH`, `GIVE_UP_PENDING`, `NOVATION_ERROR`, `FEE_OR_COUPON_MISMATCH`, `CLEARING_BROKER_MISMATCH`)
  - Repeatable grid: `allocations[]` (fund/sub-account, qty, clearing broker BIC, give-up code, status)
- **Documents:** `CLEARING_ALLOCATION_ADVICE`, `GIVE_UP_AGREEMENT` (if new broker), `CCP_REJECTION_NOTICE`.
- **Task DAG:**
  1. `T1: ACTION` — Inspect CCP rejection code & credit/limit headroom
  2. `T2: CLIENT_DOC_COLLECTION` (conditional: `UNALLOCATED_BLOCK`) — Collect corrected allocation file / give-up confirmation
  3. `T3: DOC_VERIFICATION` (conditional) — Verify allocation quantities sum to block total
  4. `T4: EXTERNAL_SYSTEM_UPDATE` — Re-submit/novate/reroute trade in clearing middleware (e.g., MarkitWire / Traiana / ICE Link)
  5. `T5: RECONCILIATION` — Verify `CLEARED` status & matching UTI at CCP before market close

---

## 5. Additional Supported Request Types (Extensible via Config Only)

- **Confirmations & Affirmation (`CM.CONFIRM_MISMATCH`):** ISDA/long-form confirmation disputes, economic term mismatch (fixed rate, day count, notional), legal review handoff task.
- **Collateral & Margin Dispute (`CM.COLLATERAL_DISPUTE`):** VM/IM call mismatch, eligible collateral substitution, portfolio reconciliation diff grid, Risk/Valuations sign-off.
- **Corporate Actions (`CM.CORP_ACTION_ELECTION`):** Voluntary tender/rights/dividend elections, hard market cutoff countdown, client instruction doc + four-eyes verification before SWIFT MT565 submission.
- **KYC / Client Doc Refresh (`CIB.KYC_DOC_REFRESH`):** Periodic review, W-8BEN/W-9 tax certs, board resolutions, beneficial ownership UBO docs (`PII_SENSITIVE`), multi-step KYC + AML + Legal verification.
- **Loan / Facility Amendment (`CIB.LOAN_AMENDMENT`):** Private-side IB deal (`BARRIER:PRIVATE_SIDE_IB`), credit memo doc upload, syndicate agent task, legal counsel verification, LoanIQ system update.
