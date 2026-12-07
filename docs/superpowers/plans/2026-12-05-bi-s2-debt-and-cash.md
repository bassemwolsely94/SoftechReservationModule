# Owner BI — Stage 2 (Debt and cash) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A register of every loan and credit facility with a schedule worked out from its terms, the
bank's monthly figures for each one, a monthly cash and working-capital history, and monthly bank
ratios with covenant checks, all on a new «الديون والنقدية» tab of `/bi`.

**Architecture:** Stage 2 extends `apps/bi` (built in S1). There are four new tables: `Facility`,
`FacilityRate`, `FacilityMonth` and `WorkingCapitalFigure`. There are three pure-calculation modules:
`debt.py` (schedule), `working_capital.py` (month-end figures by source + days) and `ratios.py`
(trailing-12-month ratios + covenants). Profit figures come from S1's `ActualMonth` through the
existing `grid.year_grid(view='official')`. Balance figures come from the official statements (S1), the
GL `financial_position` for closed 2026+ months, and the accountant's entries. A month-end job captures
the P-41 receivables and P-42 payables totals and the stock valuation, because those modules are only
right for "now". The P-40 13-week view gets one new line, `facility_instalments`, worked out from the
schedule.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, openpyxl, APScheduler (existing `apps/sync/tasks.py`),
React 18 + TanStack Query + Tailwind, existing `core/permissions.matrix_permission`,
`apps.bi.access.BiAccessPermission`, `apps.audit.models.AuditLog`.

**Spec:** `docs/superpowers/specs/2026-11-29-business-intelligence-base-design.md` (§7 is this stage;
§11a sets the covenant defaults and the manual or Excel facility history).

**Deferred to later stages (on purpose):**
- **Drawing a facility in several tranches:** S3, where facility draws are a plan assumption. S2 takes
  one draw at the start for a term loan.
- **A shared reference-rate table across banks:** each facility keeps its own rate rows.
- **A PDF bank-statement parser:** never, per spec §11a.
- **The CPI "real terms" toggle:** S3.

## Global Constraints

- **SOFTECH:** nothing new is read and nothing is written. S2 reads only PostgreSQL: the S1 tables, the
  finance GL, the P-41 and P-42 functions, and the stock valuation snapshots already stored by
  `apps/finance/gl/softech_stock.py`.
- **Money:** `Decimal` throughout, 2 dp, `ROUND_HALF_UP`, no floats. Rates are `Decimal` percent per
  year, 4 dp. No AI anywhere in this stage.
- **Audit:** every write writes an `AuditLog` row with who / what / when / why / before-after. That
  covers a facility, a rate row, a facility month, a working-capital entry, an upload, a FixedOutflow
  conversion and the month-end capture (system actor).
  New actions: `bi_facility_changed`, `bi_facility_rate_changed`, `bi_facility_month_changed`,
  `bi_facility_upload`, `bi_wc_changed`, `bi_wc_captured`, `bi_loan_outflow_converted`.
- **Access:** the S1 two locks on every new endpoint, exports and templates included:
  `[IsAuthenticated, matrix_permission('bi'), BiAccessPermission]`. The only exception is the P-40
  line, which keeps P-40's own permission (see ruling R5).
- **Company-level data:** no branch scoping. The reason comment says the same as S1: owner-level module,
  named grants, finance ruling R7.
- **Interest per month:** balance × annual rate ÷ 12 (30/360). The bank's own figures, entered in
  `FacilityMonth`, are what actuals and ratios use. The schedule is a projection only.
- **Covenant defaults (spec §11a):** DSCR ≥ 1.25, debt / EBITDA ≤ 3.00, utilisation ≤ 85.00 %. Each
  facility can override them.
- **Missing, never estimated:** a figure with no source is `None`, shown as «—» with the reason. A ratio
  with any missing input is `None`. A ratio whose denominator is ≤ 0 is `None` with reason `'n/m'`
  ("not meaningful").
- **UI:** Arabic-first, RTL, calm. The facility detail opens in a side panel, not a modal. Help in Arabic
  and English for the new tab in `apps/help/content/bi.py`, with its `updated` date bumped;
  `BiPage` already calls `useHelpTab(tab)`.
- **Endpoints:** every new list or report endpoint gets a row in `apps/tests/perf/budgets.py` and a
  budget test. The one new export is registered in `apps/tests/new_value_registry.py` and goes through
  `core/export_safety.py`.
- **Scheduler:** the new scheduler job gets a `SCHEDULER_JOB_GUARDS` entry in
  `apps/tests/test_scheduler_locks.py`.
- **Suppressions:** no new `# nosec` / `# noqa` without a written reason.
- **Where to work:** the worktree `.claude/worktrees/bi-s2` (branch `claude/bi-s2-plan`, renamed to
  `claude/bi-s2` when implementation starts); never switch branches in the root folder.
- **Local tests:** run one test run at a time with
  `PG_NAME=elrezeiky_bi_t2 ../../../venv/Scripts/python.exe manage.py test <modules> --noinput`.
  Never `--parallel` and never the full suite. No tests between 01:45 and 03:00 Cairo.
- **Audit migrations:** `apps/audit` migrations clash with other open PRs. Check `origin/main` before
  pushing, and add a merge migration if needed (same pattern as S1's 0054/0055).

## Rulings in this plan (for the owner to check)

- **R1 — One draw:** a term loan is drawn once, in full, on `start`. Tranches come in S3. *Cost if
  wrong:* a later `FacilityDraw` table; the schedule function gains a draws argument.
- **R2 — Grace:** grace months pay interest only. The repayment then runs over `tenor_months −
  grace_months` instalments. *Cost if wrong:* one branch in `schedule()`.
- **R3 — Revolving, overdraft, LC and supplier credit:** these have no principal schedule. The
  projection is interest on the latest actual drawn balance (or the limit when there is no actual yet,
  with a note), monthly to the end of tenor, or for 12 months when there's no tenor. *Cost if wrong:* a
  projection rule change.
- **R4 — Rate per facility:** a floating rate is the facility's own `FacilityRate` row in force that
  month plus its margin. An annuity is recalculated on the remaining balance from the first instalment
  after a rate change. *Cost if wrong:* a shared rate table and a data copy.
- **R5 — P-40 shows the instalments to P-40 viewers:** that is the lender, instalment number, date and
  amount, which is the same information the hand-typed "loans" rows already showed them. Terms, limits,
  covenants and ratios stay BI-only. *Cost if wrong:* the P-40 line shows a total with no drill-down rows.
- **R6 — Converting a FixedOutflow "loans" row:** the accountant clicks «تم التحويل إلى تسهيل» on the
  row and picks the facility. The row is set inactive (audited, reversible), never deleted. While a
  loans row and a facility are both active, P-40 notes the possible double count. *Cost if wrong:* none.
- **R7 — Source order for month-end balances:** accountant entry, then official statement (December for
  FY; June for H1), then GL (closed month only), then month-end capture. The source is shown on every
  figure. *Cost if wrong:* a reorder of one list.
- **R8 — Days use the trailing 3 months:** for example, stock days = month-end stock ÷ (cost of sales
  over the last 3 months ÷ calendar days in those 3 months). Receivable days use net sales; supplier
  days use cost of sales. *Cost if wrong:* a constant.
- **R9 — Ratios use the trailing 12 months of the Official view:**
  - EBITDA = net profit + financing expenses + income tax + depreciation.
  - Debt service = actual interest + actual principal paid, from `FacilityMonth`.
  - DSCR = EBITDA ÷ debt service.
  - Interest cover = (EBITDA − depreciation) ÷ interest.
  - Debt / EBITDA = total drawn at month end ÷ EBITDA.
  - Utilisation = total drawn ÷ total limit of active facilities.
  - Current ratio = (cash + inventory + receivables + other current assets) ÷ (payables + short-term
    debt + other liabilities), only in a month with a full balance sheet.
  
  Any of the 12 months missing makes the ratio `None`. *Cost if wrong:* formula edits in one module.
- **R10 — Covenants are checked per facility:** the company's ratio is compared with each active
  facility's thresholds, so the screen lists which facility a breach concerns. *Cost if wrong:* none.

## Review Focus

1. **A rate of 0 % on an annuity:** the annuity formula divides by zero. The schedule falls back to
   equal principal, with no exception. Test in Task 1.
2. **Rounding in a schedule:** the principal of all instalments adds up exactly to the drawn amount,
   with the last instalment taking the difference. No balance goes below zero. Test in Task 1.
3. **A month with no facility actuals, or with EBITDA ≤ 0:** DSCR, interest cover and debt / EBITDA are
   `None` with reason `missing` or `n/m`, never infinite and never negative. Test in Task 5.
4. **A loans FixedOutflow row and a facility both active:** P-40 still adds both, but shows the
   double-count note, and the Debt tab lists the row under "to convert". Test in Task 3.
5. **The capture job runs twice for the same month, or misses a month:** a rerun replaces the captured
   rows for that month (same count and sums). A missed month is captured by the next run, which takes
   the last 2 month-ends that have no capture. Test in Task 4.

---

## File map

| File | Responsibility |
|---|---|
| `apps/bi/models.py` | + `Facility`, `FacilityRate`, `FacilityMonth`, `WorkingCapitalFigure` |
| `apps/bi/debt.py` | rate in force, schedule, instalments due in a date range, facility CRUD + audit, Excel template/upload, FixedOutflow conversion |
| `apps/bi/working_capital.py` | month-end figures by source, entries, month-end capture, days and cash cycle |
| `apps/bi/ratios.py` | monthly trailing-12 ratios + covenant breaches |
| `apps/bi/views.py`, `serializers.py`, `urls.py` | the new `/api/bi/` endpoints |
| `apps/finance/cash_view.py` | + line `facility_instalments` |
| `apps/sync/tasks.py` | + job `bi_capture_month_end` |
| `apps/audit/models.py` + migration | the 7 new actions |
| `frontend/src/components/bi/DebtCashTab.jsx` (+ `FacilityPanel.jsx`) | the new tab |
| `frontend/src/pages/BiPage.jsx` | + tab entry |
| `apps/help/content/bi.py` | help AR + EN for the tab |
| `apps/tests/test_bi_debt.py`, `test_bi_working_capital.py`, `test_bi_ratios.py`, `test_bi_s2_api.py`, `test_cash_view.py` | tests |

---

### Task 1: Facility register and the schedule engine

**Files:**
- Modify: `apps/bi/models.py`; new migration `apps/bi/migrations/0007_facilities.py`
- Create: `apps/bi/debt.py` (schedule part only in this task)
- Modify: `apps/tests/security/canary.py` (planter builds the new models)
- Test: `apps/tests/test_bi_debt.py`

**Interfaces:**
- Produces `Facility`:
  - Identity and size: `code` (SlugField, unique, used by uploads); `lender` (Char 200); `kind` (choices
    `overdraft`, `revolving`, `term_loan`, `lc`, `supplier_credit`); `limit` (Decimal 18,2); `principal`
    (Decimal 18,2, null; the drawn amount for a term loan).
  - Rate: `rate_type` (`fixed` | `floating`); `fixed_rate` (Decimal 7,4, null); `margin` (Decimal 7,4,
    null).
  - Timing and repayment: `start` (Date); `tenor_months` (PositiveSmallInt, null); `grace_months`
    (PositiveSmallInt, default 0); `repayment` (`equal_principal`, `annuity`, `bullet`, `revolving`);
    `payment_day` (PositiveSmallInt 1–31, default 1).
  - Fees: `upfront_fee` (Decimal 18,2, default 0); `annual_fee_pct` (Decimal 7,4, default 0).
  - Other: `collateral_note` (Text, blank); `status` (`proposed`, `active`, `closed`, default `active`).
  - Covenants: `dscr_min` (Decimal 6,2, default 1.25); `debt_ebitda_max` (Decimal 6,2, default 3.00);
    `utilisation_max_pct` (Decimal 6,2, default 85.00).
  - Record keeping: `note`; `entered_by` (FK StaffProfile, SET_NULL); `updated_at`.
  - `clean()` rules: `fixed` needs `fixed_rate`; `floating` needs `margin`; `term_loan` needs
    `principal` and `tenor_months`; `grace_months < tenor_months`.
- Produces `FacilityRate(facility FK CASCADE, effective_from Date, reference_rate Decimal 7,4, note)`,
  unique on (facility, effective_from).
- Produces `FacilityMonth(facility FK PROTECT, year, month, drawn_balance, interest, principal_paid,
  fees` (all Decimal 18,2, default 0)`, source` (`manual` | `upload`)`, note, entered_by, updated_at)`,
  unique on (facility, year, month).
- Produces `debt.Instalment` (frozen dataclass): `n: int`, `date: date`, `phase: str` ('grace' |
  'repay' | 'interest'), `opening`, `principal`, `interest` (`Decimal | None`), `payment`
  (`Decimal | None`), `closing`, `rate_pct` (`Decimal | None`).
- Produces `debt.rate_on(facility, day) -> Decimal | None`. For fixed, this is `fixed_rate`. For
  floating, it is the latest `FacilityRate` with `effective_from ≤ day`, plus `margin`. With no rate row
  yet, it is `None`.
- Produces `debt.schedule(facility, *, until: date | None = None) -> list[Instalment]`. Instalment k
  falls on `payment_day` (clamped to month length) of the month k months after `start`.
  - **term_loan:**
    - The first `grace_months` instalments are phase `grace`, with principal 0.
    - Then come `tenor_months − grace_months` instalments of phase `repay`.
    - `equal_principal`: principal = principal ÷ n, rounded per instalment, with the last one taking the
      remainder.
    - `annuity`: payment = B·r ÷ (1 − (1+r)^−n) with r = rate ÷ 1200. It is recalculated on the
      remaining balance when `rate_on` changes. When r = 0 or the rate is None, it falls back to equal
      principal.
    - `bullet`: all principal is paid in the last instalment.
  - **Other kinds:** phase `interest` only (ruling R3), on the latest `FacilityMonth.drawn_balance`
    (else `limit`) for `tenor_months` months, or 12 when there's no tenor, starting the month after
    today or after `start`, whichever is later.
  - **Interest:** opening × rate_on(date) ÷ 1200, rounded to 0.01. It is `None` when the rate is None,
    and then the payment is the principal only.
  - **Fees:** `upfront_fee` and `annual_fee_pct` are recorded terms only. They are not in the schedule
    or in debt service; S3 uses them as cash-flow items. The fees the bank actually charged go in
    `FacilityMonth.fees`.
- Produces `debt.due_between(start: date, end: date) -> list[dict]`. It covers active facilities only,
  with one dict per instalment whose date is in [start, end]: `{facility_id, code, lender, n, date,
  amount, phase}`, where amount = payment, or interest when the payment is None.

- [ ] **Step 1: Write the failing tests.** Put these in `apps/tests/test_bi_debt.py`, as a `TestCase`
  that builds Facility rows directly:
  - `test_equal_principal_sums_exactly`: 1,000,000.00 over 7 instalments at 12 % fixed, grace 0. The
    principals sum to 1,000,000.00; each is 142,857.14 except the last, 142,857.16. Interest of
    instalment 1 = 10,000.00. The last closing = 0.00.
  - `test_grace_is_interest_only`: tenor 12, grace 3. Instalments 1–3 have phase 'grace', principal 0
    and interest = balance × 1 %. Then there are 9 repay instalments.
  - `test_annuity_constant_payment`: 120,000.00, 12 months, 12 %. Every payment is 10,661.85 except the
    last, which only adjusts for rounding (|Δ| ≤ 0.05). The last closing = 0.00.
  - `test_annuity_zero_rate_falls_back`: rate 0 → 12 payments of 10,000.00, no exception (Review Focus 1).
  - `test_floating_rate_change_recalculates`: floating margin 2, reference 18 effective on `start`,
    and 20 effective on instalment 7's date. Instalments 1–6 use 20 %, 7–12 use 22 %, and the payment
    changes from instalment 7.
  - `test_floating_without_rate_row`: interest None, payment = principal, no exception.
  - `test_bullet`: principal only in the last instalment.
  - `test_revolving_interest_on_latest_actual`: a FacilityMonth with drawn 500,000 and rate 24 %. Every
    projected instalment has interest 10,000.00 and principal 0. With no FacilityMonth, it uses `limit`.
  - `test_payment_day_clamped`: start 2026-01-31, payment_day 31 → the February instalment is on
    2026-02-28.
  - `test_due_between_skips_closed_and_proposed`.
  - `test_clean_rejects_bad_terms`: fixed without a rate; term loan without a tenor; grace ≥ tenor.
- [ ] **Step 2: Run them.** `PG_NAME=elrezeiky_bi_t2 ../../../venv/Scripts/python.exe manage.py test
  apps.tests.test_bi_debt --noinput`. Expected: fails with ImportError / no such model.
- [ ] **Step 3: Implement** the models, the migration (`makemigrations bi`), `rate_on`, `schedule`,
  `due_between` and the canary planter entries.
- [ ] **Step 4: Run** the same command. Expected: OK.
- [ ] **Step 5: Commit** with message `feat(bi-s2): facility register + deterministic schedule`.

### Task 2: Facility monthly actuals, the Excel template/upload, writes with audit

**Files:**
- Modify: `apps/bi/debt.py`; `apps/audit/models.py` (7 new actions) + generated migration
- Test: `apps/tests/test_bi_debt.py` (append)

**Interfaces:**
- Consumes: Task 1 models.
- Produces:
  - `debt.save_facility(data: dict, *, by, pk=None) -> Facility`. It runs `full_clean`, then writes one
    `bi_facility_changed` audit row with before/after field dicts (Decimals as strings).
  - `debt.save_rate(facility, effective_from, reference_rate, *, by, note='') -> FacilityRate`
    (`bi_facility_rate_changed`).
  - `debt.delete_rate(rate, *, by)` (same action, after = null).
  - `debt.save_month(facility, year, month, values: dict, *, by, source='manual') -> FacilityMonth`.
    It upserts and writes `bi_facility_month_changed` with before/after. Negative amounts raise
    `official.FigureError`.
  - `debt.template_xlsx(year: int) -> bytes`: one sheet with columns `code | year | month |
    drawn_balance | interest | principal_paid | fees | note`, prefilled with a row per active facility ×
    12 months of `year`.
  - `debt.load_xlsx(file, *, by) -> dict`. It checks the whole file first: unknown code, month not
    1–12, non-number, negative, or a duplicate (code, year, month) → `{ok: False, errors: [{row,
    message}]}` and nothing saved. Otherwise it saves everything in one transaction, with source
    `upload`, and writes one `bi_facility_upload` audit row (counts) plus no per-row audit rows. The
    result is `{ok: True, saved: n}`. Amounts are parsed with `official.money`.
  - `debt.drawn_at(year, month) -> Decimal | None`: the sum of `drawn_balance` over the facilities that
    are active that month and have a `FacilityMonth`. It is `None` when an active facility has no row
    that month.

- [ ] **Step 1: Write the failing tests** (append):
  - `test_save_facility_audits_before_after`: create, then edit the limit. There are 2 audit rows, and
    the second has before.limit and after.limit.
  - `test_save_month_upsert_and_audit`: saving twice gives 1 row and 2 audit rows.
  - `test_upload_all_or_nothing`: a file with one bad row (unknown code) → errors list with its row
    number, and 0 FacilityMonth rows.
  - `test_upload_saves_and_one_audit_row`: 3 good rows → saved = 3, and exactly 1 `bi_facility_upload`
    row.
  - `test_upload_rejects_duplicate_key`.
  - `test_drawn_at_missing_when_one_facility_has_no_row`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_debt --noinput`. Expected: the new tests fail.
- [ ] **Step 3: Implement** the code above. Add the 7 audit actions to `AuditLog` action choices and
  generate the migration. If `origin/main` has a newer audit migration by now, add a merge migration
  first.
- [ ] **Step 4: Run** the same command. Expected: OK. Also run `manage.py makemigrations --check
  --dry-run` and expect "No changes detected".
- [ ] **Step 5: Commit** with message `feat(bi-s2): facility actuals entry + Excel upload (all-or-nothing, audited)`.

### Task 3: The P-40 line and converting the hand-typed "loans" rows

**Files:**
- Modify: `apps/finance/cash_view.py`; `apps/bi/debt.py`
- Test: `apps/tests/test_cash_view.py` (append), `apps/tests/test_bi_debt.py` (append)

**Interfaces:**
- Consumes: `debt.due_between`.
- Produces:
  - **The P-40 line:** add `('facility_instalments', 'أقساط التسهيلات', 'out', 'finance_input', '')` to
    `cash_view.LINES` after `fixed_outflows`.
  - **Its step:** a new step `_facilities(g)` that calls `debt.due_between(g.as_of, g.end)`, moves a
    non-banking day to the next banking day (`cheques.engine.next_banking_day`, same as other lines),
    and adds each instalment to all three cases with row `{lender, code, n, phase, date, amount}`
    (ruling R5).
  - **Its note:** when an active `FixedOutflow(category='loans')` exists and any facility is active,
    append to `g.notes['facility_instalments']` the text
    `'قد يتكرر: يوجد بند قروض يدوي في المصروفات الثابتة — حوّله إلى تسهيل من شاشة ذكاء الأعمال'`.
  - **Wiring:** register the step in `_grid` (keys `('facility_instalments',)`). `CashViewPage.jsx`
    renders lines generically, so the frontend needs no change. Check the side-panel drill-down shows
    the rows.
  - **`debt.loan_outflows() -> list[dict]`:** the active `FixedOutflow` rows with category 'loans':
    `{id, label, amount, frequency, start, end}`.
  - **`debt.convert_loan_outflow(outflow_id, facility, *, by) -> None`:** sets `is_active=False`.
    It writes `bi_loan_outflow_converted` with before/after and the facility code. It also writes
    finance's own `cash_input_changed` audit row, the same as P-40's own edit does. It refuses a row
    that isn't category loans or is already inactive.

- [ ] **Step 1: Write the failing tests:**
  - In `test_cash_view.py`:
    - `test_facility_instalments_line_in_view`: an active term loan with an instalment in week 3 →
      the line `facility_instalments` base[2] = its payment, and it is included in `out_base`.
    - `test_facility_line_rows_drilldown`: `line_rows(..., 'facility_instalments', 2)` returns its
      row with the lender.
    - `test_double_count_note`: an active loans FixedOutflow plus an active facility → the note is
      present, and both lines are still counted (Review Focus 4).
  - In `test_bi_debt.py`:
    - `test_convert_loan_outflow_deactivates_and_audits`
    - `test_convert_refuses_non_loans`
- [ ] **Step 2: Run** `... test apps.tests.test_cash_view apps.tests.test_bi_debt --noinput`. Expected:
  the new tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command. Expected: OK, including every existing `test_cash_view` test.
- [ ] **Step 5: Commit** with message `feat(bi-s2): facility instalments line in the 13-week cash view + convert hand-typed loans`.

### Task 4: Monthly cash and working-capital history

**Files:**
- Modify: `apps/bi/models.py` + migration `0008_working_capital.py`
- Create: `apps/bi/working_capital.py`
- Modify: `apps/sync/tasks.py` (job), `apps/tests/test_scheduler_locks.py` (`SCHEDULER_JOB_GUARDS`)
- Test: `apps/tests/test_bi_working_capital.py`

**Interfaces:**
- Produces `WorkingCapitalFigure`:
  - Fields: `year`, `month`, `field` (`cash` | `inventory` | `receivables` | `payables`), `amount`
    (Decimal 18,2), `source` (`entered` | `captured`), `basis` (Char 40, for example `p41`, `p42`,
    `stock_valuation`, or blank for entered), `note`, `entered_by` (null for captured), `updated_at`.
  - Unique on (year, month, field, source).
- Produces `working_capital.FIELDS = ('cash', 'inventory', 'receivables', 'payables')`.
- Produces `working_capital.month_end(year, month) -> dict[field, {'amount': Decimal, 'source': str,
  'provisional': bool} | None]`. It takes the first source that has the field, in ruling R7's order:
  1. **Entered:** `WorkingCapitalFigure` with source 'entered'.
  2. **Official:** `OfficialFigure`, period 'FY' when month = 12 or 'H1' when month = 6, with the same
     line code (`cash`, `inventory`, `receivables`, `payables`).
  3. **GL:** `financial_position(month's last day)['bs']`, only when the month is closed (reuse
     `actuals._gl_closed`). Use keys `cash`, `inventory`, `receivables`, and `payables`, which is the
     sum of the GL lines S1 maps to `payables`; read the actual key names in
     `apps/finance/gl/statements.py` and map them in one dict with a comment.
  4. **Captured:** `WorkingCapitalFigure` with source 'captured'; `provisional=True`.

  Otherwise the field is `None`.
- Produces `working_capital.year_rows(year) -> dict`:
  `{'months': [12 × {'month', 'cash_open', 'cash', 'inventory', 'receivables', 'payables',
  'stock_days', 'receivable_days', 'supplier_days', 'cash_cycle'}]}`.
  - Each balance is the `month_end` dict or `None`.
  - `cash_open` is the previous month's `cash`; for January it is December of `year − 1`.
  - The days are worked out as in ruling R8 from `grid.year_grid(y, view='official')` lines
    `cost_of_sales` and `net_sales`, across the year boundary for Jan–Feb. Each is a `Decimal` with 1 dp
    or `None`.
  - `cash_cycle` = stock days + receivable days − supplier days, or `None` if any of them is `None`.
- Produces `working_capital.set_entered(year, month, field, amount, *, by, note='')` and
  `clear_entered(...)`, both audited `bi_wc_changed` with before/after.
- Produces `working_capital.capture(year, month) -> dict`. It upserts captured rows for one month-end:
  - **receivables:** `apps.finance.receivables.summary(last_day)['totals']['net_receivable']`.
  - **payables:** the sum of open real-supplier payables, meaning the P-42 slices' `open_amount`,
    excluding `supplier_terms.internal_codes()`. Put that in a small helper `supplier_terms.open_total()`
    so the definition lives in P-42.
  - **inventory:** `softech_stock.valuation(last_day).total`, only when `missing_stores` is empty.
    Otherwise inventory is skipped and the reason goes in the result.
  - **cash:** P-40's `opening_balance` with `as_of == next month's first day` if one was entered;
    otherwise cash is skipped.

  In one transaction it deletes that month's captured rows and bulk-creates the new ones. It writes one
  `bi_wc_captured` audit row (system actor) and returns `{saved: [...], skipped: {field: reason}}`.
- Produces `working_capital.capture_due(today) -> list[(y, m)]`: the last 2 completed months that
  have no captured row. The job captures each.
- Job: `_run_bi_capture_month_end` in `apps/sync/tasks.py`, cron `day='1,2', hour=6, minute=30`,
  id `bi_capture_month_end`. Day 2 is a retry; it is a no-op when already captured. Copy
  `_run_bi_rebuild_recent`'s try/except/logging shape.
- Guard entry:
  ```
  'bi_capture_month_end': ('idempotent_upsert', 'apps.bi.working_capital.capture',
      'WorkingCapitalFigure.objects.filter(year=year, month=month, source=\'captured\').delete()',
      'owner BI: per-month delete+bulk_create of captured month-end figures in one transaction; a racing 2nd run hits the unique key and rolls back; one AuditLog row per run; reads Postgres only, nothing to SOFTECH'),
  ```
  Copy the exact field shape of the existing `bi_rebuild_recent` entry.

- [ ] **Step 1: Write the failing tests** in `test_bi_working_capital.py`:
  - `test_source_order_entered_beats_official_beats_gl_beats_captured`: build all four for December
    2025 inventory. The result shows source 'entered'. Remove that and it shows official, then GL, then
    captured (with `provisional=True`).
  - `test_june_uses_h1_official`.
  - `test_missing_is_none`: no sources → `None` (never 0).
  - `test_days_trailing_three_months`: COGS of 300,000 / 300,000 / 300,000 over Oct–Dec (92 days) and
    stock of 900,000 → stock days 92.0. With net sales 400,000 × 3 and receivables 600,000 →
    receivable days 46.0. With payables 450,000 → supplier days 46.0. Cash cycle 92.0.
  - `test_days_none_when_cogs_missing_or_zero`.
  - `test_cash_open_is_previous_month_end`, including January from December of the year before.
  - `test_capture_idempotent`: two runs give the same count and sums (Review Focus 5).
  - `test_capture_skips_inventory_when_stores_missing`: mock `valuation` to return `missing_stores` →
    inventory is skipped and the reason is returned.
  - `test_capture_due_picks_up_missed_month`.
  - `test_set_entered_audited`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_working_capital --noinput`. Expected: fails.
- [ ] **Step 3: Implement** the model, migration, module, `supplier_terms.open_total`, the job and the
  guard entry.
- [ ] **Step 4: Run** `... test apps.tests.test_bi_working_capital apps.tests.test_scheduler_locks
  apps.tests.test_cash_view --noinput`. Expected: OK.
- [ ] **Step 5: Commit** with message `feat(bi-s2): monthly cash + working-capital history with sources, days, month-end capture`.

### Task 5: Bank ratios and covenant checks

**Files:**
- Create: `apps/bi/ratios.py`
- Test: `apps/tests/test_bi_ratios.py`

**Interfaces:**
- Consumes: `grid.year_grid(view='official')`, `debt.drawn_at`, `FacilityMonth`, `Facility`,
  `working_capital.month_end`, `OfficialFigure` (for the balance-sheet lines in the current ratio).
- Produces `ratios.Ratio` = `{'value': Decimal | None, 'reason': None | 'missing' | 'n/m'}`.
- Produces `ratios.year_rows(year) -> dict`:
  `{'months': [12 × {'month', 'ebitda_ttm', 'debt_service_ttm', 'interest_ttm', 'drawn', 'limit',
  'dscr', 'interest_cover', 'debt_ebitda', 'utilisation_pct', 'cash_cycle', 'current_ratio',
  'breaches': [...]}]}`.
  - The formulas are ruling R9, each value quantized to 0.01.
  - `cash_cycle` comes from `working_capital.year_rows`.
  - **Current ratio:** needs every line of the balance sheet for that month-end (official, or GL for a
    closed month); otherwise it is `Ratio(None, 'missing')`.
  - **Breaches:** for each facility active that month, a breach is
    `{'facility': code, 'ratio': 'dscr' | 'debt_ebitda' | 'utilisation', 'value', 'limit'}`, recorded
    when DSCR < `dscr_min`, debt / EBITDA > `debt_ebitda_max`, or utilisation > `utilisation_max_pct`.
    A ratio that is `None` is never a breach.
  - **Debt service and interest:** the trailing 12 months of `FacilityMonth` across all facilities
    active in each month. If a facility active in that month has no row → `None` ('missing').
  - **No facilities:** when there is no facility at all in the window, DSCR, interest cover and debt /
    EBITDA are `Ratio(None, 'missing')` and utilisation is `None`.

- [ ] **Step 1: Write the failing tests** in `test_bi_ratios.py` (build `ActualMonth` rows with source
  'softech' directly, as S1's tests do):
  - `test_dscr_ttm`: 12 months with net profit 100,000, financing 20,000, tax 0 and depreciation 10,000
    → EBITDA_TTM 1,560,000. With interest 20,000 and principal 50,000 monthly → debt service 840,000 →
    DSCR 1.86.
  - `test_interest_cover`: (1,560,000 − 120,000) ÷ 240,000 = 6.00.
  - `test_debt_ebitda_and_utilisation`: drawn 3,000,000 / limit 4,000,000 → 1.92 and 75.00.
  - `test_missing_month_makes_ratio_none` (Review Focus 3).
  - `test_negative_ebitda_is_nm` (Review Focus 3).
  - `test_breach_per_facility`: two facilities, one with `dscr_min` 2.00 → a breach is listed for that
    facility only.
  - `test_current_ratio_needs_full_balance_sheet`.
  - `test_no_facilities_all_missing`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_ratios --noinput`. Expected: fails.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command. Expected: OK.
- [ ] **Step 5: Commit** with message `feat(bi-s2): trailing-12 bank ratios + per-facility covenant checks`.

### Task 6: The API

**Files:**
- Modify: `apps/bi/views.py`, `serializers.py`, `urls.py`; `apps/tests/perf/budgets.py`;
  `apps/tests/perf/test_budget_bi.py`; `apps/tests/new_value_registry.py`
- Test: `apps/tests/test_bi_s2_api.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces these endpoints under `/api/bi/`. All use the S1 permission triple. Writes follow the S1
  pattern (`by` = request user's StaffProfile; validation errors → 400 with `{detail}` or
  `{errors}`). Use `core/errors.public_error` for anything else.
  - `GET, POST facilities/`: the list (with the latest month's `drawn_balance`) and create.
  - `GET, PATCH facilities/<id>/`: detail with `rates`, the last 24 `months` and `schedule` (from
    `debt.schedule`, at most 120 instalments).
  - `POST facilities/<id>/rates/`, `DELETE facilities/<id>/rates/<rate_id>/`.
  - `PUT facilities/<id>/months/<year>/<month>/`: upsert one month.
  - `GET facility-months/template/?year=`: xlsx. `POST facility-months/upload/`: multipart `file`.
  - `GET loan-outflows/`, `POST loan-outflows/<id>/convert/`: body `{facility_id}`.
  - `GET cash/?year=`: `working_capital.year_rows`.
  - `PUT cash/<year>/<month>/<field>/`: body `{amount, note}`. `DELETE` the same URL clears the entry.
  - `GET ratios/?year=`: `ratios.year_rows`.
  - `GET debt-cash/export/?year=`: xlsx with sheets «التسهيلات» (register + schedule), «النقدية ورأس
    المال العامل» and «النسب البنكية», through `core/export_safety.py` (audited like the S1 export).
- Perf budgets: rows for `facilities`, `cash`, `ratios`, `loan-outflows`, with `assert_budget` tests
  (query count flat as rows grow). Set the ceilings from a measured run with `PERF_BUDGET_REPORT=1`;
  don't guess them.
- Registry: add `debt-cash/export/` to `new_value_registry.py`.

- [ ] **Step 1: Write the failing tests** in `test_bi_s2_api.py`:
  - `test_every_s2_endpoint_needs_both_locks`: iterate over a list of (method, url). An admin without a
    grant gets 403, a granted pharmacist gets 403, and a granted admin gets 2xx.
  - `test_create_facility_and_detail_has_schedule`
  - `test_bad_terms_400`
  - `test_month_put_upserts`
  - `test_upload_errors_400_nothing_saved`
  - `test_convert_loan_outflow`
  - `test_cash_put_and_delete`
  - `test_ratios_shape`
  - `test_export_xlsx_has_three_sheets`
- [ ] **Step 2: Run** `... test apps.tests.test_bi_s2_api --noinput`. Expected: fails.
- [ ] **Step 3: Implement** the views, serializers, urls, budgets and registry entry.
- [ ] **Step 4: Run** `... test apps.tests.test_bi_s2_api apps.tests.perf.test_budget_bi
  apps.tests.test_new_value_registry --noinput`. Expected: OK.
- [ ] **Step 5: Commit** with message `feat(bi-s2): debt & cash API (two locks, budgets, export registered)`.

### Task 7: The «الديون والنقدية» tab and help

**Files:**
- Create: `frontend/src/components/bi/DebtCashTab.jsx`, `frontend/src/components/bi/FacilityPanel.jsx`
- Modify: `frontend/src/pages/BiPage.jsx` (insert `{ key: 'debt', label: 'الديون والنقدية', Comp:
  DebtCashTab }` after `actuals`); `apps/help/content/bi.py`
- Test: `apps/tests/test_help.py` (existing; it must still pass) + `npm run lint` + `npm run build`

**Interfaces:**
- Consumes: the Task 6 endpoints. It reuses `components/bi/shared.jsx` (money formatting, year picker,
  "—" for None with a tooltip giving the reason).
- **Layout:** one page with three stacked sections and a year picker at the top.
  1. **Facilities:** a table of lender, type, limit, drawn, rate, status. A click opens
     `FacilityPanel` as a side panel with three parts:
     - the terms form, with a save button;
     - the rate rows (add or delete);
     - a 12-month actuals grid, editable inline and saved per cell on blur, with the schedule below it.
     
     There's an "add facility" button, which opens the same panel empty. Template download and upload
     buttons go next to the table, and an upload error list shows under them, with no modal.
     A "to convert" strip lists `loan-outflows`, each with a facility select and «تم التحويل إلى
     تسهيل»; it is hidden when the list is empty.
  2. **Cash and working capital:** a 12-month grid with rows for opening cash, cash, inventory,
     receivables, payables, stock days, receivable days, supplier days and cash cycle. Each balance cell
     shows a small source tag (مدخل / رسمي / دفتر الأستاذ / لقطة شهرية). A captured figure is in
     italic «مبدئي». A balance cell can be edited inline as an "entered" figure, and clearing it
     removes the entry.
  3. **Bank ratios:** a 12-month grid with rows for DSCR, interest cover, debt / EBITDA, utilisation
     %, cash cycle and current ratio. A breach turns the cell red, with a tooltip listing the
     facilities and their limits. `n/m` shows as «غير ذي معنى».

  There's an export button for the year.
- **Help:** add a `debt` entry to `apps/help/content/bi.py`, in Arabic and English, covering what each
  section shows:
  - the source order and what «مبدئي» means;
  - the ratio formulas in plain words;
  - covenants and their defaults;
  - how to convert a hand-typed loans row.

  Bump `updated` and `change_note`. The P-40 help (`apps/help/content/` for the cash view) gets one
  sentence about the new line, with its own `updated` bump.

- [ ] **Step 1: Build the components and the tab entry.**
- [ ] **Step 2: Run** `npm run lint` (expect 0 errors) and `npm run build` (expect it to pass).
- [ ] **Step 3: Write the help content**, then run `... test apps.tests.test_help --noinput`. Expected:
  OK.
- [ ] **Step 4: Browser check** on the throwaway e2e database (`config.settings_e2e`, the same method as
  S1, never the office DB):
  - create a term loan;
  - see its schedule;
  - enter two months of actuals;
  - upload a template with one bad row and see the error list;
  - enter a December cash figure;
  - see the ratios fill in and a breach turn red;
  - convert a seeded loans FixedOutflow;
  - see the new line and its note in `/finance` P-40.
- [ ] **Step 5: Commit** with message `feat(bi-s2): Debt & cash tab + help`.

### Task 8: Docs and final checks

**Files:**
- Modify: the spec's status line (S2 BUILT), `docs/architecture/` docs 02, 11 and 12 (the same docs S1
  updated: the module list, the data flow and the endpoint list)
- Test: everything touched, plus the security modules S1 used

- [ ] **Step 1: Update the docs.**
- [ ] **Step 2: Run** the BI, cash-view, scheduler, help, registry and perf tests together, then the
  three security modules S1 ran. Run them serially. Expected: OK. A grant-less accountant getting 403 on
  the new `/api/bi/` URLs is expected, so extend the S1 block in `baselines/role_overblocks.txt` under
  its existing reason line.
- [ ] **Step 3: Check migrations.** `makemigrations --check --dry-run` → "No changes detected". Then
  `git fetch origin && git merge origin/main`, resolve conflicts, and add an audit merge migration if
  needed.
- [ ] **Step 4: Commit** with message `docs(bi-s2): status + architecture docs`. Then push and open the PR,
  whose body lists rulings R1–R10 for the owner.
