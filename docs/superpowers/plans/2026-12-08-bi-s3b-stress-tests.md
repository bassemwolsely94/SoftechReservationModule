# Owner BI — Stage 3b (Owner decisions + stress tests) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put the owner's three Stage 3a decisions into the plan engine, then add the stress tests of spec §8: low / base / high, "what moves the result most", the two-assumption grid and "what breaks first".

**Architecture:** Stage 3b extends `apps/bi` and the «الخطط» tab. The engine moves to version 2: it gains owner drawings, base-year estimates for part-year branches, covenant checks, and an optional `shifts` block in its inputs. A stress test is the stored inputs of the run on screen, plus shifts, run through the same pure engine; nothing is stored and SOFTECH is not touched. One new table holds each plan's low and high shifts.

**Tech Stack:** Django 5.2 / DRF / PostgreSQL, React / Vite / TanStack Query / Tailwind (RTL). Money = `Decimal`, 2 dp, `ROUND_HALF_UP`.

**Spec:** `docs/superpowers/specs/2026-11-29-business-intelligence-base-design.md` (§8 "Stress tests"; §11a covenant defaults). Stage 3a plan: `docs/superpowers/plans/2026-12-07-bi-s3a-plan-engine.md` (rulings P1–P16 still hold unless changed below).

**Not in S3b:** budget vs actual and the CPI "real terms" toggle (S3c); any export (S4); a chart library (the frontend has none: S3b uses tables with CSS bars); storing stress results.

## Global Constraints

- **SOFTECH:** nothing read, nothing written.
- **Access:** every view uses `BI = [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]` (`apps/bi/plan_views.py`). Writing a plan's shifts needs a draft plan, like assumptions.
- **Company-level data:** the new model follows the other plan models (R7 / B-1; listed in the canary sweep the same way, with the same reason comment).
- **Engine purity:** `plan_engine.run(inputs)` and the new `plan_stress` functions touch no database, clock or randomness. Same inputs → same outputs.
- **`ENGINE_VERSION = 2`.** It is one constant in `plan_engine.py`; `plan_inputs` imports it. Stored runs of version 1 stay readable: every new input key is optional and absent on them.
- **An approved or locked plan never changes** (spec §8): it keeps the run it was approved with. Stress tests on it read that run's stored inputs.
- **Money:** `Decimal`, quantised to 0.01 with `ROUND_HALF_UP` when stored or returned; never `float`.
- **Text:** every message a user can see is Arabic; codes and keys are English.
- **Audit:** every write logs `AuditLog` with before/after through `official._staff_audit`.
- **Migrations:** `bi` continues from 0012; the audit choices migration is the next free number after the current leaf (0059 today). Run `git fetch` and re-check the audit leaf before pushing; renumber if `main` took the number.
- **Tests:** `PG_NAME=elrezeiky_bi_t3 ../../../venv/Scripts/python.exe manage.py test <modules> --noinput --keepdb`. One run at a time, never `--parallel`, no full suite, no tests 01:45–03:00. No test may drop a module from `sys.modules`.
- **Help:** `apps/help/content/bi.py`, Arabic + English, `plans` tab; bump its `updated` date.
- **UI:** no modal for a common action; inline rows and panels as in `PlanAssumptions.jsx`.

## Owner decisions carried in (2026-12-08)

- **D1 — Drawings:** a plan carries a monthly owner-drawings assumption, default 0. It lowers cash and equity and leaves profit alone.
- **D2 — New-branch ramp:** unchanged from Stage 3a.
- **D3 — Part-year branches:** a branch that opened inside the base 12 months is annualised from the months it traded and listed as an estimate; a branch that closed inside them stays at zero.

## Rulings in this plan (for the owner to check)

- **Q1 — Drawings shape:** assumption key `owner_drawings`, an amount in EGP per month, company level only, per year or per month (P3 order). No entry = 0 and is not listed as a default. Drawings are not debt service: DSCR and EBITDA do not change. *Cost if wrong:* one rule in the ratios.
- **Q2 — "Opened inside the base year":** the branch has zero sales in one or more months at the start of the window and sales in every month after. If it traded at least 3 months, each empty month is filled, for every income-statement line, with that branch's monthly average over the months it traded. The fill is only the "same month last year" basis of the projection: history, base totals and the ratios' look-back are not changed. Fewer than 3 traded months: no fill, the Stage 3a notice stays. *Cost if wrong:* the threshold or the averaging rule; season is not modelled for that branch's filled months.
- **Q3 — "Closed inside the base year":** the branch has sales early in the window and zero sales in every month from some month to the base month. All its lines are zero for the whole plan, with a note naming it. Today its earlier months repeat every plan year. *Cost if wrong:* one list in the inputs.
- **Q4 — A zero-sales month in the middle of the window** is neither: it gets its own notice (`branch_gap_month`) and is projected as it is.
- **Q5 — A shift, not a new assumption:** a stress test changes what the engine resolved, by a delta, whether the value came from an entry or a default. Shift keys and units: `sales_growth_pct`, `gross_margin_pct`, `inflation_pct` (percentage points); `stock_days`, `receivable_days`, `supplier_days` (days); `expenses_pct` (general and selling expenses × (1 + pct ÷ 100)); `rate_pct` (percentage points on every facility). A new branch's own margin and ramp are not shifted. *Cost if wrong:* a key added or removed.
- **Q6 — Rate shock is an approximation:** extra interest in a month = shift ÷ 100 ÷ 12 × the facility's balance at the start of that month. The repayment path does not change (an annuity is not recalculated). The results say so. *Cost if wrong:* interest slightly understated late in an annuity loan under a rate rise.
- **Q7 — Low and high:** each plan has two editable sets of shifts. Seeded on creation: low = growth −5, margin −1, inflation +5, expenses +5, receivable days +10, rate +2; high = growth +5, margin +1, rate −2; everything else 0. Editable while the plan is a draft; copied on «نسخة معدلة». *Cost if wrong:* a table of defaults.
- **Q8 — Sweep steps:** one key at a time, up and down by a fixed step: growth 5, margin 1, inflation 5, expenses 5, each days key 10, rate 2. Ranked by the larger absolute change in the chosen metric. *Cost if wrong:* the step table.
- **Q9 — Grid:** two different keys, each at −2, −1, 0, +1, +2 steps (25 runs). *Cost if wrong:* the grid size.
- **Q10 — Metrics:** `net_profit` (whole horizon), `closing_cash` (last month), `min_cash` (lowest month-end cash, with its month), `min_dscr` (lowest monthly DSCR that has a value, with its month). When cash flow is locked (opening balances missing) only `net_profit` is offered. *Cost if wrong:* a metric added.
- **Q11 — Covenants in a plan:** each facility in the inputs carries its three limits (S2 fields); a planned draw uses the §11a defaults 1.25 / 3.0 / 85 %. Each plan month lists its breaches. DSCR and debt/EBITDA are company figures checked against every facility's limit, as in S2. Utilisation = total facility balances ÷ total limits, checked against each facility's maximum; a planned term loan's limit is its amount. *Cost if wrong:* utilisation per facility instead of in total.
- **Q12 — "What breaks first":** the first plan month whose closing cash is below zero, and the first plan month with any covenant breach (naming facility, ratio, value and limit). Shown for base, low and high.
- **Q13 — Nothing stored:** stress results are calculated on request from the stored inputs of the run on screen (`plan_runs.shown`). A plan with no run shows "run the plan first". A run of engine 1 has no covenant limits in its inputs: its stress tests work, and the screen says covenants are not checked until the plan is run again. *Cost if wrong:* a cache table later.
- **Q14 — Stress endpoints are GET:** they change nothing.

## File Structure

- `apps/bi/models.py` — `PlanAssumption.KEY_CHOICES` + `owner_drawings`; new `PlanShift`.
- `apps/bi/migrations/0013_plan_drawings_shifts.py`; `apps/audit/migrations/00NN_bi_s3b_actions.py` (`bi_plan_shift_changed`).
- `apps/bi/plan_assumptions.py` — drawings validation.
- `apps/bi/plan_inputs.py` — `base_estimates`, `closed_branches`, facility `limit` + `covenants`.
- `apps/bi/plan_engine.py` — drawings, estimates, closed branches, shifts, rate shock, breaches. If it passes ~800 lines, move the debt and ratio groups to `apps/bi/plan_engine_debt.py` (imported by the engine, same purity rule).
- `apps/bi/plan_stress.py` — new, pure: shift validation, `apply`, metrics, scenarios, sweep, grid, breaks.
- `apps/bi/plan_shifts.py` — new: read / write / seed / copy a plan's low and high shifts, with audit.
- `apps/bi/plan_views.py`, `apps/bi/urls.py` — four endpoints.
- `frontend/src/components/bi/PlanStress.jsx` (scenarios + shift editor + breaks), `PlanSweep.jsx`, `PlanGrid.jsx`; `PlanEditor.jsx`, `PlanAssumptions.jsx`, `PlanTables.jsx`, `PlanResults.jsx`; `frontend/src/api/client.js`.
- Tests: `apps/tests/test_bi_plan_engine.py`, `test_bi_plan_inputs.py`, `test_bi_plan_assumptions.py`, `test_bi_plan_api.py`, new `test_bi_plan_stress.py`, `test_bi_plan_shifts.py`; `apps/tests/perf/budgets.py`; `apps/tests/security/baselines/role_overblocks.txt`.

## Review Focus

1. A stored engine-1 run (no `shifts`, no `covenants`, no `base_estimates`) is opened and stress-tested → no error; covenants reported as not checked. Test in Task 6.
2. A shift pushes a value out of range (margin above 100 %, days below 0, growth below −100 %) → the value is clamped (margin 0–100, days ≥ 0, growth ≥ −100) and the result carries a note; never a negative balance line from a negative days figure. Test in Task 4.
3. Drawings larger than cash → cash goes negative and "what breaks first" reports the month; the balance sheet still balances to the cent. Test in Task 1.
4. A branch that opened in the base month itself (1 traded month), and one with a zero month in the middle → no fill, the right notice each. Test in Task 2.
5. Grid or sweep asked with the same key twice, an unknown key or an unknown metric → 400 with an Arabic message, no engine run. Test in Task 7.

---

### Task 1: Owner drawings (engine 2)

**Files:**
- Modify: `apps/bi/models.py` (`KEY_CHOICES`: `('owner_drawings', 'مسحوبات الملاك (شهريًا)')`), `apps/bi/plan_assumptions.py`, `apps/bi/plan_engine.py`, `frontend/src/components/bi/PlanAssumptions.jsx`, `frontend/src/components/bi/PlanTables.jsx`
- Create: `apps/bi/migrations/0013_plan_drawings_shifts.py` (this task adds only the choices change; Task 5 adds `PlanShift` to the same file)
- Test: `apps/tests/test_bi_plan_engine.py`, `apps/tests/test_bi_plan_assumptions.py`

**Interfaces:**
- Produces: `ENGINE_VERSION = 2`; results `cash_flow['drawings']` (list of strings, positive amounts); `net_cash_flow` includes `− drawings`; `balance['equity'][t] = opening + Σ net profit − Σ drawings`.
- `plan_assumptions`: `owner_drawings` is company-only (a `branch` → `PlanError('المسحوبات على مستوى الشركة فقط')`), value ≥ 0, no `line`, no `mode`.

- [ ] **Step 1: Write the failing tests**
  - `test_drawings_lower_cash_and_equity_not_profit`: the flat fixture of `test_bi_plan_engine` (net profit 10,850 a month, balanced opening) plus a company row `owner_drawings` 2,000 for the plan year → every month `cash_flow['drawings'] == '2000.00'`, `net_profit` unchanged, month 1 `cash_close` is 2,000.00 lower than without the row, month 12 `equity` is 24,000.00 lower, and the run does not raise (identity holds).
  - `test_drawings_month_row_beats_year_row`: year row 2,000 and a row for month 3 of 5,000 → month 3 = 5,000.00, others 2,000.00.
  - `test_no_drawings_row_is_zero_and_not_a_default`: no row → all `'0.00'`, and no entry with key `owner_drawings` in `defaults_used`.
  - `test_drawings_above_cash_goes_negative_and_still_balances`: drawings 1,000,000 → `cash_close` month 1 below 0, no `EngineError`.
  - `test_drawings_leave_dscr_and_ebitda_alone`: `ebitda_ttm` and `dscr` are equal in every month with and without the row.
  - `test_engine_version_is_two`.
  - assumptions: `test_drawings_refuse_branch`, `test_drawings_refuse_negative`.
- [ ] **Step 2: Run** the two modules; expect the new tests to fail.
- [ ] **Step 3: Implement.** `_drawings(ctx) -> list[Decimal]` in the engine resolves `owner_drawings` per plan month (company, no default note); `_cash_flow` subtracts it and returns it; `_equity(opening, net_profit, drawings)`. Bump `ENGINE_VERSION`. Add the cash-flow row «مسحوبات الملاك (−)» to `CASH_FLOW_ROWS` and an «مسحوبات الملاك» group to the assumptions screen.
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_engine apps.tests.test_bi_plan_assumptions apps.tests.test_bi_plan_api apps.tests.test_bi_plans`; expect OK (fix any test that pinned engine version 1).
- [ ] **Step 5: Commit** `feat(bi-s3b): owner drawings assumption (engine 2)`.

### Task 2: Part-year branches

**Files:**
- Modify: `apps/bi/plan_inputs.py`, `apps/bi/plan_engine.py`
- Test: `apps/tests/test_bi_plan_inputs.py`, `apps/tests/test_bi_plan_engine.py`

**Interfaces:**
- Produces in `inputs`: `base_estimates: {'<branch id>': {line_code: [12 strings]}}` (only branches that were filled; `'0.00'` where nothing is filled) and `closed_branches: ['<branch id>', …]` (sorted). Both keys are always present (empty when none).
- Problems (level `info`): `branch_annualised` (replaces `branch_partial_year` for a filled branch; names the branch, the filled months and the number of traded months), `branch_closed_in_base`, `branch_gap_month`; `branch_partial_year` stays for an opened branch with fewer than 3 traded months.
- Engine: `ctx.base(unit, line)` = base + estimate; a unit in `closed_branches` has `close = 0`; results `notes` gain one line per annualised branch («… أرقام تقديرية») and per closed branch.

- [ ] **Step 1: Write the failing tests**
  - inputs `test_opened_branch_is_annualised`: a branch with net sales 0 for window months 1–8 and 100, 200, 300, 400 in months 9–12 → `base_estimates[bid]['net_sales']` is `'250.00'` in positions 0–7 and `'0.00'` in 8–11; cost of sales filled by its own average the same way; `base_pl` unchanged; one `branch_annualised` problem; no `branch_partial_year` for it.
  - inputs `test_opened_branch_with_two_months_is_not_filled`: sales only in months 11–12 → no `base_estimates` entry, one `branch_partial_year` problem.
  - inputs `test_branch_opened_in_the_base_month_is_not_filled` (1 traded month).
  - inputs `test_closed_branch_is_listed`: sales in months 1–5, zero in 6–12 → in `closed_branches`, one `branch_closed_in_base` problem, no estimate.
  - inputs `test_gap_month_gets_its_own_notice`: zero only in month 6 → neither list, one `branch_gap_month` problem.
  - inputs `test_full_year_branch_has_no_notice`.
  - engine `test_estimate_is_the_basis_of_the_first_plan_year`: base sales `[0]*8 + [100,200,300,400]`, estimate 250.00 in the first 8, growth 10 % → plan months 1–8 = 275.00, months 9–12 = 110.00, 220.00, 330.00, 440.00; a note names the unit.
  - engine `test_closed_branch_is_zero_for_the_whole_plan`: its sales and every own line are `'0.00'` in all plan months; the company total excludes it.
  - engine `test_inputs_without_the_new_keys_still_run` (an engine-1 shaped dict).
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement.** In `plan_inputs`: `_part_year(base_pl, window, problems) -> (base_estimates, closed_branches)` replaces `_partial_year` (constant `MIN_TRADED_MONTHS = 3`). In the engine: read both keys with `inputs.get`, add the estimate in `_Ctx.base`, set `close = 0` in `_units`.
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_inputs apps.tests.test_bi_plan_engine apps.tests.test_bi_plan_api`; expect OK.
- [ ] **Step 5: Commit** `feat(bi-s3b): part-year branches — annualise an opened branch, zero a closed one`.

### Task 3: Covenant limits and breaches in a plan

**Files:**
- Modify: `apps/bi/plan_inputs.py` (`_facilities`), `apps/bi/plan_engine.py` (`_debt`, `_ratios`), `frontend/src/components/bi/PlanTables.jsx` (`RatiosTable`: a breached cell is red with the S2 hover text; reuse `RatioCell`)
- Test: `apps/tests/test_bi_plan_inputs.py`, `apps/tests/test_bi_plan_engine.py`

**Interfaces:**
- Each `inputs['facilities'][i]` gains `limit` (string) and `covenants: {'dscr_min', 'debt_ebitda_max', 'utilisation_max_pct'}` (strings). A register facility uses its own fields; a planned draw uses `DEFAULT_COVENANTS = {'dscr_min': '1.25', 'debt_ebitda_max': '3.00', 'utilisation_max_pct': '85.00'}` and `limit` = its amount.
- Each `results['ratios'][t]` gains `utilisation_pct` (ratio JSON like the others) and `breaches: [{'facility', 'ratio', 'value', 'limit'}]` with `ratio` in `dscr | debt_ebitda | utilisation`; exact comparison as in `ratios.py` (S2). `results['covenants_checked']` is `True` when every facility carries `covenants`, else `False` and `breaches` is `[]`.

- [ ] **Step 1: Write the failing tests**
  - inputs: a register facility with `dscr_min` 1.50 → its row carries `'1.50'` and its limit; a planned term-loan draw of 600,000 → defaults and `limit == '600000.00'`.
  - engine `test_dscr_breach_names_the_facility`: a fixture whose month-12 DSCR is below 1.50 and above 1.25, two facilities (limits 1.50 and 1.25) → month 12 has exactly one breach, for the 1.50 facility, `ratio == 'dscr'`.
  - engine `test_utilisation_uses_totals`: balances 90 + 70 on limits 100 + 100 → `utilisation_pct` 80.00; a facility with maximum 75 breaches, one with 85 does not.
  - engine `test_no_facility_no_breach_and_missing_ratio_no_breach` (a «—» DSCR never breaches).
  - engine `test_facilities_without_covenants_are_not_checked`: `covenants_checked` False, no breaches, no error.
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement.** `_debt` also returns each month's total balance and total limit of the facilities; `_ratios` builds `utilisation_pct` and `breaches`.
- [ ] **Step 4: Run** the two modules + `apps.tests.test_bi_plan_api`; expect OK.
- [ ] **Step 5: Commit** `feat(bi-s3b): covenant limits and breaches per plan month`.

### Task 4: Shifts in the engine

**Files:**
- Modify: `apps/bi/plan_engine.py`
- Test: `apps/tests/test_bi_plan_engine.py`

**Interfaces:**
- Consumes: optional `inputs['shifts']: {key: string}` with the Q5 keys. Absent or empty = no change at all: results equal those of the same inputs without the key.
- Produces: `SHIFT_KEYS = ('sales_growth_pct', 'gross_margin_pct', 'inflation_pct', 'expenses_pct', 'stock_days', 'receivable_days', 'supplier_days', 'rate_pct')`; `results['shift_notes']` (sorted list, empty without shifts).
- Clamps (each adds one note naming the key): margin 0–100; days ≥ 0; growth ≥ −100; a facility's shifted extra interest never makes a month's interest negative.

- [ ] **Step 1: Write the failing tests** (flat fixture: sales 100,000, cost 75,000, general 10,000, selling 1,000 a month)
  - `test_growth_shift_adds_points`: entered growth 10, shift +5 → month 1 sales 115,000.00; no growth row, shift −5 → 95,000.00.
  - `test_margin_shift_on_the_default_margin`: base margin 25 %, shift −1 → cost 76,000.00.
  - `test_margin_shift_leaves_a_new_branch_own_margin`.
  - `test_expenses_shift_scales_both_expense_lines`: +5 → general 10,500.00, selling 1,050.00, other revenue unchanged.
  - `test_days_shift`: receivable days 30 entered, shift +10 → the receivables balance equals the run with 40 entered.
  - `test_rate_shift_adds_interest_on_the_opening_balance`: one revolving facility, balance 1,200,000, shift +2 → financing expenses 2,000.00 higher every month; repayments unchanged; `shift_notes` carries the approximation line.
  - `test_inflation_shift_moves_default_expenses_from_the_second_year`.
  - `test_clamps`: margin shift +90 on 25 % → margin 100 %, cost 0.00, one note; days shift −100 → days 0, balance 0.00, one note; growth shift −500 → sales 0.00, one note.
  - `test_empty_shifts_change_nothing`: `run(inputs) == run({**inputs, 'shifts': {}})`.
  - `test_unknown_shift_key_raises_engine_error`.
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement.** `_Ctx.shift(key) -> Decimal`; apply after the value is resolved in `_grown`, `_cost`, `_inflation`, `_lines` (expense lines only), `_days_series`, and in `_debt` for `rate_pct` (extra = shift ÷ 100 ÷ 12 × the balance before that month's movement, quantised). Days assumptions that are missing stay missing (a shift never unlocks a locked balance sheet).
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_engine`; expect OK. Check the file length; split out `plan_engine_debt.py` if past ~800 lines (no behaviour change, tests unchanged).
- [ ] **Step 5: Commit** `feat(bi-s3b): engine shifts for stress tests`.

### Task 5: A plan's low and high shifts

**Files:**
- Modify: `apps/bi/models.py`, `apps/bi/migrations/0013_plan_drawings_shifts.py`, `apps/bi/plans.py` (`create` seeds, `revise` copies), `apps/audit/models.py` + its migration (`bi_plan_shift_changed`)
- Create: `apps/bi/plan_shifts.py`
- Test: `apps/tests/test_bi_plan_shifts.py`, `apps/tests/test_bi_plans.py`

**Interfaces:**
- `PlanShift(plan FK CASCADE related_name='shifts', scenario CharField choices low|high, key CharField choices SHIFT_KEYS with Arabic labels, value Decimal(9,4), entered_by, updated_at)`, unique `(plan, scenario, key)`.
- `plan_shifts.SEED = {'low': {...}, 'high': {...}}` (Q7 values as `Decimal`).
- `plan_shifts.get(plan) -> {'low': {key: str}, 'high': {key: str}}` — every key present, `'0'` when no row.
- `plan_shifts.set(plan, scenario, values: dict, *, by) -> dict` — draft only (`require_draft`), whole scenario replaced in one transaction, zero values stored as no row, one audit row with before/after. Limits: percentage keys −100..100, days −365..365; anything else → `PlanError` in Arabic.
- `plan_shifts.seed(plan, by)` (called by `plans.create`), `plan_shifts.copy(src, dst)` (called by `plans.revise`).

- [ ] **Step 1: Write the failing tests:** `test_new_plan_is_seeded` (low growth `'-5.0000'` … as `get` returns, exact Q7 values); `test_set_replaces_the_scenario_and_audits`; `test_zero_removes_the_row`; `test_set_refused_on_an_approved_plan`; `test_unknown_key_or_scenario_refused`; `test_out_of_range_refused`; `test_revise_copies_shifts`; `test_shifts_do_not_change_the_inputs_hash` (hash before and after `set` are equal).
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement** as in Interfaces. `SHIFT_KEYS` is imported from `plan_engine` for validation; the model keeps its own choices list (models cannot import the engine's module chain) and a test asserts the two are equal.
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_shifts apps.tests.test_bi_plans`; `makemigrations --check --dry-run` clean.
- [ ] **Step 5: Commit** `feat(bi-s3b): per-plan low and high shifts`.

### Task 6: The stress module

**Files:**
- Create: `apps/bi/plan_stress.py`
- Test: `apps/tests/test_bi_plan_stress.py` (pure: `SimpleTestCase`, dict fixtures, no database)

**Interfaces:**
- `STEPS = {'sales_growth_pct': 5, 'gross_margin_pct': 1, 'inflation_pct': 5, 'expenses_pct': 5, 'stock_days': 10, 'receivable_days': 10, 'supplier_days': 10, 'rate_pct': 2}` (Decimals); `METRICS = ('net_profit', 'closing_cash', 'min_cash', 'min_dscr')`; `GRID_STEPS = (-2, -1, 0, 1, 2)`.
- `class StressError(Exception)` (Arabic message).
- `apply(inputs: dict, shifts: dict) -> dict` — a copy with `shifts` set (zero values dropped; unknown key → `StressError`). Never mutates its argument.
- `metrics(results: dict) -> {'net_profit': str, 'closing_cash': str|None, 'min_cash': {'value': str, 'month': [y, m]}|None, 'min_dscr': {'value': str, 'month': [y, m]}|None}`.
- `breaks(results: dict) -> {'cash': [y, m]|None, 'covenant': {'month': [y, m], 'facility', 'ratio', 'value', 'limit'}|None, 'covenants_checked': bool}` (the first breach of the first breaching month, ordered by facility code then ratio).
- `scenarios(inputs: dict, shifts: dict) -> [{'scenario': 'low'|'base'|'high', 'shifts': {...}, 'metrics': {...}, 'breaks': {...}, 'years': {...}, 'notes': [...]}]` in the order low, base, high; `shifts` is `plan_shifts.get` shaped.
- `sweep(inputs: dict, metric: str) -> {'metric', 'base': str|None, 'rows': [{'key', 'step': str, 'down': str|None, 'up': str|None, 'swing': str}]}` sorted by `swing` descending then key; `swing` = max(|down − base|, |up − base|), 0.00 when a value is missing.
- `grid(inputs: dict, x: str, y: str, metric: str) -> {'metric', 'x': {'key', 'values': [5 str]}, 'y': {...}, 'cells': [[5 str|None] × 5]}` — `cells[i][j]` is y value i, x value j; shift = step × multiplier.
- `available_metrics(results) -> list` (only `net_profit` when `results['locked']`).
- An `EngineError` inside any run is re-raised as `StressError`.

- [ ] **Step 1: Write the failing tests**
  - `test_apply_does_not_mutate_and_drops_zeros`.
  - `test_metrics_on_a_known_run`: the flat fixture → `net_profit` = 12 × 10,850.00 = `'130200.00'`; `min_cash` month is the first month when cash only grows.
  - `test_breaks_first_negative_cash_month`: drawings sized so cash turns negative in month 4 → `cash == [year, 4]`.
  - `test_breaks_first_covenant`: the Task 3 breach fixture → the 1.50 facility, `dscr`.
  - `test_breaks_on_engine_one_results`: results without `breaches` / `covenants_checked` → `covenant None`, `covenants_checked False`.
  - `test_scenarios_order_and_base_equals_plain_run`: base metrics equal `metrics(plan_engine.run(inputs))`; low net profit < base < high with the Q7 seed.
  - `test_sweep_ranks_by_swing`: on the flat fixture margin (±1 pt = ±12,000 before tax) ranks above stock days for `net_profit`; every row has `down`, `up`, `swing`.
  - `test_grid_centre_is_base_and_corners_are_ordered`: `cells[2][2]` equals the base metric; for growth × margin and `net_profit`, `cells[0][0] < cells[4][4]`.
  - `test_grid_same_key_twice_refused`, `test_unknown_key_or_metric_refused`.
  - `test_locked_results_offer_only_net_profit`; asking `min_cash` on locked inputs → `StressError`.
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement** as in Interfaces. `min_dscr` reads `ratios[t]['dscr']['value']`, skipping months with no value.
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_stress`; expect OK. Time one `grid` call on a 72-month, 30-branch fixture inside the test with `time.perf_counter` and print it in the report (no assertion); if it is above 5 s, say so in the report as a concern.
- [ ] **Step 5: Commit** `feat(bi-s3b): pure stress module (scenarios, sweep, grid, what breaks first)`.

### Task 7: Endpoints

**Files:**
- Modify: `apps/bi/plan_views.py`, `apps/bi/urls.py`, `frontend/src/api/client.js`, `apps/tests/perf/budgets.py`, `apps/tests/security/baselines/role_overblocks.txt`
- Test: `apps/tests/test_bi_plan_api.py`, the BI perf-budget test module

**Interfaces:**
- `GET  /api/bi/plans/<pk>/shifts/` → `{'low': {...}, 'high': {...}, 'keys': [{'key', 'label', 'unit': 'points'|'pct'|'days', 'step'}], 'editable': bool}`.
- `PUT  /api/bi/plans/<pk>/shifts/` body `{'scenario': 'low'|'high', 'values': {key: number}}` → the GET shape. 400 with `{'detail': <Arabic>}` on `PlanError`.
- `GET  /api/bi/plans/<pk>/stress/scenarios/` → `{'run_id', 'is_current', 'metrics_available': [...], 'rows': plan_stress.scenarios(...)}`.
- `GET  /api/bi/plans/<pk>/stress/sweep/?metric=` → `plan_stress.sweep(...)` + `run_id`, `is_current`.
- `GET  /api/bi/plans/<pk>/stress/grid/?x=&y=&metric=` → `plan_stress.grid(...)` + `run_id`, `is_current`.
- All three stress views take the inputs from `plan_runs.shown(plan)` (loading `inputs` for that one run); no run → 409 `{'detail': 'شغّل الخطة أولًا'}`; `StressError` → 400. `metric` defaults to `net_profit`.
- `biApi.planShifts(id)`, `biApi.savePlanShifts(id, body)`, `biApi.planStressScenarios(id)`, `biApi.planStressSweep(id, metric)`, `biApi.planStressGrid(id, x, y, metric)`.
- Perf budgets: `bi/plan-shifts`, `bi/plan-stress-scenarios`, `bi/plan-stress-sweep`, `bi/plan-stress-grid` — query count flat as assumptions, events and horizon grow; ceiling = measured + 2 or 3, with the measured number in the reason text.

- [ ] **Step 1: Write the failing tests:** a user without a BI grant gets 403 on all five calls; shifts GET / PUT round trip and PUT refused (400) on an approved plan; scenarios on a run plan returns three rows in order; scenarios with no run → 409; sweep with an unknown metric → 400; grid with `x == y` → 400; grid centre equals the scenarios base metric; an approved plan answers from its pinned run after the register changes (add a facility after approval → same numbers); a stored engine-1 run (create a `PlanRun` row with `engine_version=1` and inputs without the new keys, pinned by approval) → 200 and `covenants_checked` False; budget tests for the four budgets.
- [ ] **Step 2: Run**; expect failures.
- [ ] **Step 3: Implement.** Add the new URLs' accountant-403 lines to the BI block of `role_overblocks.txt` (same reason as the S3a lines).
- [ ] **Step 4: Run** `apps.tests.test_bi_plan_api`, the BI perf module, then `apps.tests.security.test_role_sweep` alone (it takes about 30 minutes; run it in the background and keep its `Ran … OK` line).
- [ ] **Step 5: Commit** `feat(bi-s3b): shifts and stress endpoints`.

### Task 8: Screen and help

**Files:**
- Create: `frontend/src/components/bi/PlanStress.jsx`, `PlanSweep.jsx`, `PlanGrid.jsx`
- Modify: `frontend/src/components/bi/PlanEditor.jsx`, `PlanResults.jsx`, `PlansTab.jsx` (only if needed), `apps/help/content/bi.py`
- Test: `apps/tests/test_help.py` (existing guard); `npx eslint`, `npm run build`

**Interfaces:**
- Consumes the Task 7 `biApi` calls.
- `PlanEditor` shows a section «اختبارات الضغط» under the results, only when the plan has a run:
  1. **«منخفض / أساسي / مرتفع»** (`PlanStress`): one table, a column per scenario; rows = net profit per year, closing cash, lowest cash and its month, lowest DSCR and its month, «أول شهر نقدية سالبة», «أول إخلال بتعهد» (facility, ratio, value, limit; «—» when none; «التعهدات غير مفحوصة — شغّل الخطة من جديد» when not checked). Under it, the low and high shifts as two inline rows of number inputs with a «حفظ» per row, read-only when the plan is not a draft.
  2. **«ما الذي يحرّك النتيجة أكثر»** (`PlanSweep`): a metric select, then a ranked table: assumption, step, value when lowered, value when raised, and a horizontal CSS bar scaled to the largest swing.
  3. **«شبكة افتراضين»** (`PlanGrid`): two key selects and a metric select; a 5 × 5 table with the base cell outlined, cells tinted by value (red below zero for cash metrics), numbers through `money()`.
- A stale run (inputs changed since) shows the existing "out of date" line above the section; the numbers are of the run on screen.
- Help `plans` tab, Arabic + English: what each of the three views answers, that low and high are your own shifts, that the rate shock is approximate, that drawings exist as an assumption, and the part-year branch rule; bump `updated` to the build date.

- [ ] **Step 1:** Build the three components and wire the section.
- [ ] **Step 2:** `npx eslint src/components/bi --max-warnings 0` and `npm run build`; expect 0 errors.
- [ ] **Step 3:** Update the help; run `apps.tests.test_help`; expect OK.
- [ ] **Step 4: Commit** `feat(bi-s3b): «اختبارات الضغط» — scenarios, sweep, grid; help`.
- [ ] **Step 5 (controller):** browser check on the throwaway e2e database: set low / high shifts, read the three tables, change the grid keys, approve the plan and confirm the shifts turn read-only and the numbers stay.

### Task 9: Stage 3a leftovers, docs and status

**Files:**
- Modify: `apps/bi/plan_assumptions.py` (`save_event`: a non-numeric field → Arabic `PlanError`, not a 500), `apps/bi/plan_engine.py` (ramp default row keyed by unit, label printed once; a note when `fixed_branch` zeroes a month in which the unit has a base amount of its own), `apps/bi/plan_views.py` (`plan_approve` computes the hash after taking the plan row lock; the list's last-run time is the pinned run's for a non-draft plan), `frontend/src/components/bi/PlanResults.jsx` (`numberingSystem: 'latn'`), the spec's status line, `docs/architecture/` 02, 11 and 12 rows for BI
- Test: `apps/tests/test_bi_plan_api.py`, `apps/tests/test_bi_plan_engine.py`

- [ ] **Step 1: Write the failing tests:** `test_event_with_a_text_amount_is_a_400`; `test_ramp_default_row_has_one_label_per_branch` (two new branches with the same label → two rows); `test_fixed_branch_zero_month_with_own_base_amount_is_noted`; `test_list_last_run_is_the_pinned_run_for_an_approved_plan`.
- [ ] **Step 2: Run**; expect failures. **Step 3: Implement.**
- [ ] **Step 4: Run** all `apps.tests.test_bi_plan*` modules, `apps.tests.test_help`, the BI perf module, the branch canary sweep and the role-literal guard; `makemigrations --check --dry-run`; eslint; build.
- [ ] **Step 5: Commit** `fix(bi-s3b): Stage 3a leftovers; docs and status`. The push and the PR (body: owner decisions D1–D3, rulings Q1–Q14, every ruling made during execution, tests, rollout: migrate `bi` 0013 + the audit migration, no scheduler change) are the controller's. No merge without the owner's say.
