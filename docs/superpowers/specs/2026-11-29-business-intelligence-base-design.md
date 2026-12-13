# Owner's Business Intelligence — the base (ذكاء الأعمال للملاك)

Date: 2026-11-29 · Status: S1 BUILT (2026-12-03) — Stage 1 Actuals; S2 BUILT (2026-12-06) — Debt & Cash; S3a BUILT (2026-12-07): plan engine + «الخطط» tab; S3b BUILT on branch `claude/bi-s3b` (2026-12-13), PR pending, not merged: owner drawings, part-year branches, covenant checks, low/high shifts and «اختبارات الضغط»; S3c budget-vs-actual to follow · Branch `claude/bi-base-design`

## 1. Why

The owners want one place of their own to:

1. **Test a move before committing**: a new branch, new staff, delivery/e-commerce platforms, the new
   system, a new product range, a push on a category or classification, medical or soft-skill training.
   For each: cost, return, payback, the effect on cash, and the effect by branch, salesperson, sales,
   efficiency, waste and cost.
2. **Prove it to outsiders**: a bank asked for **cash flow projections and a feasibility study** for a
   20M facility and declined because the existing credit-facility position had worsened. The module must
   produce numbers a bank trusts and show the credit position repairing.
3. **Compare plan to reality**: annual budgets and forecasts against what actually happened.
4. **Find improvement and opportunity areas** across the business.

Today this lives in one Excel sheet (`قوائم دخل الرزيقى من 2020 و حتى 2030.xlsx`, sheet «نبيل»): yearly
income statements for 2020–2023 and H1 2024, then a 2024–2030 plan "assuming a new 20M facility" whose
assumptions are hard-coded in formulas (sales +30 % / +25 % / +20 %, cost of sales 75 % flat, overheads
scaled by branch count × 1.15, financing cost typed by hand, tax 22.5 %). Nothing in it can be stress-tested
or tied back to the operational data.

**Owner decisions so far:** no fixed deadline; **start with the base**; **approach A** (§4).

## 2. What "the base" is, and the stages after it

The base is what every later study plugs into:

- **S1 Actuals.** One monthly series of the income statement per branch from 2020 to today, tied to the
  accountant's official yearly statements.
- **S2 Debt and cash.** A facility (debt) register, and a monthly cash and working-capital history.
- **S3 Plans.** A driver-based plan engine (budget, long-range plan) with budget vs actual and
  sensitivity/stress tests.
- **S4 Bank pack.** Projected P&L, cash flow, balance-sheet summary, bank ratios and an assumptions page,
  exported in a form a bank accepts.

**Later, each with its own design** (not in this document, listed so the base leaves room for them):
- *Studies library*: templates for each kind of move (new branch, new hire, platform, training, product
  range, category push), each one a set of changes to a plan's assumptions.
- *Promise tracking*: every approved study states what it should change (for example "+8 % sales per
  salesperson at branches X, Y, Z within 6 months"); the module later measures it against comparable
  branches that did not get the change.
- *Opportunity register*: one ranked list fed by the engines that already find money (insights rules,
  HQ exception digest C32, purchase margin leaks, cash optimisation C25, near-expiry C04, phantom sales,
  discount report C07, supplier early-pay P-42).

## 3. What already exists (reuse, don't rebuild)

| Need | Already in the system | Use in this module |
|---|---|---|
| Monthly trading figures per branch from SOFTECH | `apps/finance` `FinanceSyncEngine` → `FinancialSnapshot` (period × branch: revenue, returns, COGS, gross profit, purchases, expenses …) from `stktrans` + `dailyexpenses` (SELECT-only). Local DB currently holds 2025–2026 only. | S1 back-fills it to 2020-01 and reads it as the source for 2020–2025. |
| Accounting from 2026 | Finance GL (doc 35): own 4-digit chart, opening 1-1-2026, `gl/statements.py` `trading_and_pl`, `branch_pl`, `financial_position`, `comparison(years)` | S1 reads it as the source from 2026-01. |
| Costs SOFTECH does not hold | `FixedOutflow` (P-40: salaries, rent, utilities, taxes, loans, other) — weekly/monthly/one-off | S1 top-ups for history are separate (yearly/monthly amounts by period); forward-looking fixed costs keep using `FixedOutflow`. |
| Short-term cash | P-40 «النقدية ١٣ أسبوع» `cash_view.py` (weekly, low/base/high, `CashViewSnapshot` for forecast vs actual); P-41 contract receivables; P-42 supplier terms; `apps/cheques` cheque plans + instalments | S2/S3 read stock, supplier and receivable days from these; the facility register (S2) becomes a new P-40 line instead of hand-typed `FixedOutflow` "loans". |
| Operating targets | `apps/forecasting` doc 16 (monthly branch KPI targets, `ForecastScenario`) | Not duplicated. The BI plan works at P&L/cash level; a later stage can seed branch targets from an approved budget. |
| Findings | `apps/insights` (rules, findings, C32 digest), other engines above | Opportunity register (later). |

## 4. Approaches (owner picked A)

- **A. Driver model in the system, fed by SOFTECH, topped up by the accountant (picked).** Monthly per-branch
  actuals from SOFTECH (2020–2025) and the GL (2026+); costs SOFTECH lacks entered and allocated; the
  accountant's yearly statements loaded as the official totals with a visible reconciliation; plans as
  assumption sets calculated by the backend; stress tests per assumption. Most work up front; every later
  study is just a change to assumptions.
- **B. System produces actuals, planning stays in Excel.** Cheap; no stress tests, no promise tracking, bank
  pack stays manual. Rejected: it doesn't produce what the bank asked for.
- **C. Accountant's yearly figures only.** Matches the bank's view but yearly, no branch detail. Rejected:
  can't answer per-branch or per-salesperson questions.

## 5. Goals, non-goals, anti-goals

**Goals:** deterministic, auditable monthly figures 2020→today; plans and stress tests the owners can run
themselves; a bank pack that ties to official statements; room for studies/promise tracking/opportunities.

**Non-goals:** not an accounting system (the GL stays the books); no SOFTECH writes of any kind; no loan
applications or lender integrations; not replacing doc 16 targets or the 13-week cash view.

**Anti-goals (failure even if it "works"):** figures that don't tie to the official statements without a
visible reason; hidden plugs or silent scaling; an AI deciding any number (rule 10); a model only its builder
understands; numbers leaking outside the owners.

## 6. S1 — Actuals

### 6.1 Income-statement lines
The workbook's lines are the standard: sales (المبيعات), cost of sales, gross profit, other income
(الإيرادات), interest income, capital gains/losses, general & administrative expenses, selling &
distribution, depreciation, operating expenses, financing costs, income tax, net profit. Plus drivers:
branch count (live branches per month from `Branch.kind`), sales per branch per month, invoices, average
basket. The line list is data (a table), so the accountant can add a line without code.

### 6.2 Sources per period, in order of authority
1. **Official yearly statements** (accountant): entered or imported per year; the bank-facing truth.
2. **GL** (2026-01 onward): all lines, per branch where the GL has a branch.
3. **SOFTECH** (2020-01 → 2025-12): sales, returns, COGS, purchases, branch expenses per branch per month
   (back-filled `FinancialSnapshot`; the back-fill is a one-off management command, month by month,
   resumable, idempotent — same engine, no new SOFTECH queries).
4. **Top-ups**: lines SOFTECH lacks (salaries, rent, depreciation, financing, HQ costs, tax), entered by the
   accountant per year (or per month where known) and spread to branches and months by a stated rule
   (default: the branch's share of sales that month; per line, the rule can be "HQ only", "equal per live
   branch" or "fixed amounts per branch").

### 6.2a Official statements and opening balances (owner 2026-11-29)
The accountant holds official full-year income statements **and balance sheets** (cash, stock,
receivables, payables, debts, equity) for 2020–2025. S1 includes a data-entry step (form + Excel template
upload) for both, per year, with a written source note per year. **Opening balances** for a plan's base
month come from the latest official balance sheet, or are entered by the accountant when the base month is
not a year end. **The bank pack (S4) and the plan's balance sheet and cash outputs stay locked** until the
opening balance sheet for the base month exists and balances (assets = liabilities + equity), with a plain
message saying what is missing.

### 6.3 Reconciliation
Per year × line: system total (SOFTECH/GL + top-ups) vs official total, difference and a written
explanation. Two views, always labelled: **System** (monthly, per branch, as derived) and **Official**
(system figures with the year's difference spread to months by sales share and shown as its own
"reconciliation" row, never merged into other lines). Plans and the bank pack use Official.

### 6.4 The workbook
One-off import of sheet «نبيل»: 2020–2023 as official years; H1 2024 as an official half-year; the
2024*–2030 columns as a reference plan "خطة تسهيل 20 مليون (2024)" with its assumptions recorded as written
(growth rates, 75 % COGS, ×1.15 overheads per branch, the typed financing costs, 22.5 % tax, branch counts
6→12). Kept read-only for comparison.

## 7. S2 — Debt register and monthly cash history

**Facility register:** lender, type (overdraft / revolving / term loan / LC / supplier credit), limit,
rate (fixed or margin over a reference rate with the rate entered per period), start, tenor, grace,
repayment pattern (equal principal / annuity / bullet / revolving), fees, collateral notes, status. Monthly
actual drawn balance and interest entered (or imported from bank statements as a file the accountant
uploads; no bank connection). Instalment schedule generated deterministically from the terms; shown as a new
line in the P-40 13-week view (replacing hand-typed `FixedOutflow` "loans" rows — existing rows flagged for
the accountant to convert, never deleted automatically).

**Monthly cash and working capital (history):** opening cash per month (GL from 2026; entered before);
stock value at month end; receivables (P-41) and supplier payables (P-42) at month end; derived stock days,
receivable days, supplier days and the cash cycle. Where a figure cannot be derived for an old month it is
shown as missing, never estimated silently.

**Bank ratios per month:** debt-service coverage, interest cover, debt / EBITDA, facility utilisation, cash
cycle, current ratio (when balance-sheet figures exist).

## 8. S3 — Plans, budget vs actual, stress tests

**Plan:** name, kind (budget / long-range / study), base = actuals up to a chosen month, horizon up to 72
months, status draft → approved → locked (versioned; an approved budget never changes, a revision is a new
version). Audited (who/what/when/why/before-after).

**Assumptions** (per year, optionally per month and per branch; each with a short "why" note):
sales growth, gross margin %, other income, each expense line as growth % / % of sales / fixed per branch,
branch openings and closures (a new branch uses a ramp-up curve and set-up cost; closures drop the branch's
sales and costs), stock / receivable / supplier days, capex and depreciation life, facility draws and terms,
tax rate (default 22.5 %), inflation.

**Engine:** backend, Decimal, deterministic; outputs monthly P&L, cash flow (indirect method: profit +
depreciation − Δstock − Δreceivables + Δpayables − capex + draws − repayments), balance-sheet summary, bank
ratios, break-even sales. Same inputs → same outputs; results stored with an inputs hash.

**Stress tests:** low / base / high for any plan; one-assumption sweeps shown as a ranked "what moves the
result most" chart; two-assumption grid (for example growth × margin → minimum cash or DSCR); a "what breaks
first" readout (the month cash goes negative or a covenant ratio fails).

**Budget vs actual:** monthly and year-to-date per line and per branch, variance in EGP and %, against the
approved budget version; actual = Official view.

## 9. S4 — Bank pack
Export (Excel + PDF, Arabic, optional English) of one approved plan: history 3–5 years, projection, cash
flow, balance-sheet summary, ratios, facility schedule, assumptions page with every "why" note, and the
reconciliation to official statements. Through `core/export_safety.py`; every export audited.

## 10. Constraints (project rules that shape this)
- SOFTECH: read only through `config/sybase.py`, reusing the finance sync queries; nothing written.
- Money is Decimal and deterministic (rules 2, 10); no AI decides numbers. AI may later draft narrative text
  only, labelled as a draft.
- Access (owner 2026-11-29): the owners **Bassem, Admin, Dr Fady, Magy** and **the accountant**, all of
  them seeing everything (actuals, plans, studies, bank pack). Builder's call: two locks, both required:
  a new RBAC module `bi` granted to the `admin` and `accountant` roles, **and** a named-user allow list
  (like `PicAnalyticsAccess` in doc 33) seeded with the four owners. The accountant's account is added by
  an owner from the screen. So other admins or accountants don't get in by role alone. Company-level data
  (reason recorded in `core/branch_scope` terms, like finance ruling R7); 2FA required; prefix in
  `MODULE_BY_PREFIX`; `PERMISSION_MATRIX.md` regenerated; every grant change audited.
- Audit on every assumption, top-up, official figure, facility change, approval and export.
- In-app help (AR + EN) for every screen/tab; perf budget rows for every list/report endpoint; exports
  registered in `new_value_registry.py`.
- Calm UI: one screen `/bi` with tabs, no popups for common actions.

## 11a. Calls made after the builder review (owner to check)
- **Back-fill run:** at night only, one month per run, skipping the journal and inventory steps (history
  needs the P&L snapshot and expenses only). A month SOFTECH returns nothing for is marked "no system
  source": that year's figures come from the official statements alone, and per-branch views show it as
  missing.
- **Branch history:** each branch's open and close months come from its first and last sales month in
  SOFTECH (editable by the accountant). A branch found in history but missing locally is created as
  `closed`, never folded into the consolidated row. HQ stores, the call center and marketplace channels
  roll into their owning branch per the existing `Branch.kind` rules.
- **SOFTECH → GL handover in 2026:** a month uses the GL once that month is closed in the GL
  (`gl/close.py`). Until then the month shows SOFTECH figures labelled «مبدئي» (provisional).
- **Covenants:** thresholds are entered per facility (or per bank). Defaults until a bank gives its own:
  DSCR ≥ 1.25, debt/EBITDA ≤ 3.0, utilisation ≤ 85 %. A bank's own template, when one arrives, becomes an
  extra S4 export layout; the plan engine doesn't change.
- **Facility history:** entered manually per month, or uploaded from an Excel template. No PDF bank-statement
  parser.
- **Inflation:** figures are nominal by default. An optional "real terms" toggle uses a CPI index table
  the accountant fills in. Going forward, inflation is a plan assumption.
- **2FA:** reuse the existing role/2FA enforcement (`mfa_required`). Nothing new to build.

## 11. Builder's calls (left open on purpose)
App name and layout (proposal: new `apps/bi`, screen `/bi`, tabs Actuals / Debt & cash / Plans / Bank
pack); table design; chart library (reuse what the frontend already uses); exact ratio formulas within
standard definitions; the ramp-up curve shape for new branches (a sensible default the owner can edit).
