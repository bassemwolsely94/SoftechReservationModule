# Owner BI — Stage 3a (Plan engine) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owners can build a plan (budget, long-range plan or study) from the actuals up to a chosen
month, change its assumptions, run it, and read a monthly projected income statement, cash flow,
balance-sheet summary, bank ratios and break-even sales, on a new «الخطط» tab of `/bi`. An approved
plan never changes; a revision is a new version.

**Architecture:** Stage 3a extends `apps/bi`. Five new tables hold a plan and its inputs (`Plan`,
`PlanAssumption`, `PlanEvent`, `PlanOpening`, `PlanRun`). The calculation is split in two so it stays
testable and repeatable: `plan_inputs.build(plan)` reads the database once and returns one plain
dictionary (base 12 months per branch, opening balance sheet, resolved facilities, assumptions,
events) plus a list of problems; `plan_engine.run(inputs)` is a pure function with no database access
that turns that dictionary into the results. The inputs are hashed (SHA-256 of canonical JSON) and
stored with the results in `PlanRun`, so the same inputs always give the same stored outputs.

**Tech Stack:** Django 5.2 + DRF, PostgreSQL, React 18 + TanStack Query + Tailwind, existing
`core/permissions.matrix_permission`, `apps.bi.access.BiAccessPermission`, `apps.audit.models.AuditLog`,
S1 `grid.year_grid(view='official')`, S2 `debt.schedule`, `working_capital.year_rows`, `ratios`.

**Spec:** `docs/superpowers/specs/2026-11-29-business-intelligence-base-design.md` (§8 is Stage 3;
§6.2a sets the opening-balance lock; §11 leaves the ramp curve to the builder; §11a sets inflation as
a plan assumption).

**Stage 3 is split into three plans, each its own PR:**
- **S3a (this plan):** plans, assumptions, events, the engine, runs, the «الخطط» tab.
- **S3b (next plan, written after S3a is merged):** low / base / high, one-assumption sweeps ("what
  moves the result most"), the two-assumption grid, and "what breaks first" (cash below zero, or a
  covenant fails). It calls `plan_engine.run` with changed inputs, so the engine does not change.
- **S3c (after S3b):** budget vs actual per line and per branch, monthly and year to date, against the
  approved budget version; the CPI "real terms" toggle.

**Deferred on purpose (not in S3a):** the three items above; any export (the bank pack is S4); charts
(tables only in S3a); owner drawings or dividends (ruling P12); seeding doc-16 branch targets from a
budget.

## Global Constraints

- **SOFTECH:** nothing read, nothing written. S3a reads only PostgreSQL (the S1 and S2 tables).
- **Money:** `Decimal` throughout, 2 dp, `ROUND_HALF_UP`, no floats, no AI. Percentages are `Decimal`
  percent with 4 dp. Days are `Decimal` with 1 dp.
- **Deterministic:** `plan_engine.run` has no database access, no clock, no randomness. Same inputs →
  byte-identical results JSON. Every list in the inputs is sorted before hashing.
- **Missing, never estimated:** an input the engine needs and cannot get is a *problem*, never a
  guess. A problem of level `blocks_all` stops the run. A problem of level `blocks_balance` lets the
  income statement run but returns `cash_flow`, `balance` and `ratios` as `None` with the problem
  list (spec §6.2a: "a plain message saying what is missing").
- **No hidden plug:** the balance sheet must balance from its own lines every month. The engine
  checks assets − liabilities − equity for every projected month and raises `EngineError` if any
  month is off by more than 0.05; it never adjusts a line to make it balance.
- **Audit:** every write writes an `AuditLog` row (who / what / when / why / before-after). New
  actions: `bi_plan_changed`, `bi_plan_assumption_changed`, `bi_plan_event_changed`,
  `bi_plan_opening_changed`, `bi_plan_run`, `bi_plan_status_changed`. Every assumption and event has a
  `note` (the "why") that is required, not optional (spec §8: "each with a short why note").
- **Access:** the S1 two locks on every new endpoint:
  `[IsAuthenticated, matrix_permission('bi'), BiAccessPermission]`. Approving and locking a plan also
  need `access.can_manage_grants(profile)` (an owner with the admin role), checked in the view.
- **Company-level data:** no branch scoping; same reason comment as S1 (owner-level module, named
  grants, finance ruling R7). `branch` on an assumption or event is a dimension, not a scope.
- **Immutability:** assumptions, events, opening balances and the plan's basics can change only while
  `status == 'draft'`. Any write to a non-draft plan is refused with a 400 and Arabic text.
- **UI:** Arabic-first, RTL, calm; the plan opens in the page (list → plan), sections stacked, no
  modals. Help in Arabic and English for the new tab in `apps/help/content/bi.py` with its `updated`
  date bumped; `BiPage` already calls `useHelpTab(tab)`.
- **Endpoints:** every new list or report endpoint gets a row in `apps/tests/perf/budgets.py` and a
  budget test (query count flat as rows grow). New `/api/bi/` URLs will 403 for a grant-less
  accountant: add them to the existing BI block of
  `apps/tests/security/baselines/role_overblocks.txt` under its reason line.
- **Suppressions:** no new `# nosec` / `# noqa` without a written reason.
- **Where to work:** worktree `.claude/worktrees/bi-s3` (branch `claude/bi-s3`). Never switch
  branches in the root folder.
- **Local tests:** one run at a time:
  `PG_NAME=elrezeiky_bi_t3 ../../../venv/Scripts/python.exe manage.py test <modules> --noinput --keepdb`.
  Never `--parallel`, never the full suite, no test runs between 01:45 and 03:00 Cairo (the PC clock
  is Cairo time).
- **Audit migrations:** `apps/audit` migrations clash with other open PRs. Check `origin/main` before
  pushing and add a merge migration if needed (pattern: `0054_merge_bi_transfer_actions` / `0055`).

## Rulings in this plan (for the owner to check)

- **P1 — What a plan starts from:** the 12 months ending at the base month, in the Official view.
  Per branch it is the stored monthly figures; the company-level row holds the rest, so the company
  total for each line equals the Official figure (system + that month's reconciliation slice). A
  base month whose year has no figures is a `blocks_all` problem. *Cost if wrong:* one function in
  `plan_inputs`.
- **P2 — Growth keeps the season:** a projected month = the same calendar month one year earlier ×
  (1 + growth for that year). The first plan year reads the base 12 months; later years read the
  plan's own earlier months. *Cost if wrong:* one function in the engine.
- **P3 — The most specific assumption wins:** branch + month, then branch + year, then company +
  month, then company + year, then the default. *Cost if wrong:* the resolve order.
- **P4 — Defaults when nothing is entered** (each listed in the results as "default used"):
  sales growth 0 %; gross margin = that branch's margin over the base 12 months; general and selling
  expenses grow by the year's inflation assumption (default 0 %); other revenue and interest income
  stay flat; capital gains are 0 (one-off by nature); tax 22.5 %; stock / receivable / supplier days =
  the base month's actual days from S2. If a days figure has no actual and no assumption, it is a
  `blocks_balance` problem. *Cost if wrong:* a table of defaults.
- **P5 — Three ways to plan a line** (general expenses, selling expenses, other revenue, interest
  income, capital gains): `growth` (% over the same month last year), `pct_sales` (% of that month's
  sales), `fixed_branch` (an amount per live branch per month, raised each January by inflation).
  *Cost if wrong:* a mode added or removed.
- **P6 — Depreciation is calculated, not assumed:** existing assets keep the base window's average
  monthly depreciation until the opening net fixed assets are used up, then stop. Each capex item and
  each new-branch set-up cost is depreciated straight-line over its life, starting the month after
  the spend. *Cost if wrong:* one function.
- **P7 — Financing cost is calculated from the facilities:** interest and fees of the active
  facilities in the S2 register (their schedule after the base month) plus each planned draw.
  A revolving line, overdraft, letter of credit or supplier credit keeps its balance at the base
  month for the whole plan and pays interest on it. The base window's actual financing cost is not
  grown. A floating facility with no reference rate is a `blocks_all` problem naming the facility.
  *Cost if wrong:* a "balance path" assumption for revolving lines.
- **P8 — A planned draw is a new facility:** each draw is one event with its own terms (kind, amount,
  rate, start month, tenor, grace, repayment pattern, upfront fee), scheduled by the same S2 code as
  a real facility. Several tranches = several draw events. This is what S2's ruling R1 deferred.
  *Cost if wrong:* none; the schedule code is shared.
- **P9 — A new branch:** opens in a chosen month, sells nothing before it, then ramps linearly to its
  stated mature monthly sales over `ramp_months` (default 12), stays at the mature level until it has
  a full year of history, then follows the growth assumption. It uses the company gross-margin
  assumption (or its own), a stated fixed monthly running cost (in general expenses, raised each
  January by inflation), and a set-up cost treated as capex. A closure zeroes that branch's sales and
  its own costs from the closing month. *Cost if wrong:* the ramp shape (owner-editable per branch).
- **P10 — Tax:** 22.5 % (or the assumption) of each month's profit before tax when it is positive,
  otherwise 0; counted as paid in the same month; no loss carry-forward. *Cost if wrong:* a tax
  timing rule.
- **P11 — Balance sheet lines:** inventory, receivables and payables come from their days (the S2
  rule: balance = days × flow of the last 3 months ÷ calendar days in those 3 months; cost of sales
  for stock and suppliers, sales for receivables). Net fixed assets = opening + capex − depreciation.
  Debt = opening debt + draws − repayments; the part due within 12 months plus all revolving balances
  is short-term. Debt in the opening balance sheet that the facility register does not explain stays
  flat and is shown as a note. Other current assets, other assets and other liabilities stay flat.
  Equity = opening + net profit. Cash is the result of the cash flow. *Cost if wrong:* line rules.
- **P12 — No owner drawings or dividends in S3a.** Equity only grows by profit, so projected cash is
  before any money the owners take out. **Question for the owner:** should a plan carry a monthly
  drawings assumption? *Cost if wrong:* cash overstated by the drawings; one assumption key later.
- **P13 — Opening balance sheet:** when the base month is December (or June) and that year's official
  statement (FY or H1) is entered and balanced, it is copied into the plan on creation and marked
  "official". Otherwise the accountant enters the lines on the plan. Until the plan's opening
  balances are all present and balance within 1.00, cash flow, balance sheet and ratios stay locked
  with the list of what is missing (spec §6.2a). *Cost if wrong:* none.
- **P14 — Status and versions:** draft → approved → locked. Approving needs a run whose inputs hash
  matches the plan's current inputs, and an owner (admin role with a BI grant). "Revise" on an
  approved plan makes a new draft copy with version + 1; when that copy is approved the older version
  becomes locked. A locked plan is read-only and cannot be revised. Only a draft can be deleted.
  *Cost if wrong:* the transition table.
- **P15 — Ratios in a plan:** the same formulas as S2 over the trailing 12 months, which for the first
  11 plan months reach back into the actuals. If an actual month's debt service is missing, that
  month's ratio is «—» (missing), as in S2. Covenant breaches are S3b. *Cost if wrong:* none.
- **P16 — Horizon:** 1 to 72 months after the base month. *Cost if wrong:* a constant.

## Review Focus

1. **A base window with a missing month** (a year not back-filled, or a month with no rows): the run
   must stop with a problem naming the months, never project from 11 months. Test in Task 3.
2. **An opening balance sheet that is incomplete or does not balance:** the income statement still
   runs; cash flow, balance sheet and ratios come back `None` with the missing lines listed. Test in
   Tasks 3 and 5.
3. **Zero or negative sales, margin or profit:** no division by zero anywhere: `pct_sales` on zero
   sales gives 0; break-even with gross margin ≤ 0 is `None`; tax on a loss is 0; a branch with zero
   base sales and no margin assumption uses the company margin. Tests in Tasks 4 and 5.
4. **Editing an approved or locked plan** through any endpoint (assumption, event, opening, basics):
   400, nothing changes, nothing audited as a change. Test in Tasks 1 and 6.
5. **Running the same plan twice** with nothing changed: the same inputs hash and the same results
   JSON, and the second run reuses the stored `PlanRun` row instead of adding one. Test in Task 6.

---

## File map

| File | Responsibility |
|---|---|
| `apps/bi/models.py` | + `Plan`, `PlanAssumption`, `PlanEvent`, `PlanOpening`, `PlanRun` |
| `apps/bi/plans.py` | plan lifecycle (create, edit basics, revise, approve, lock, delete) + audit; the draft-only guard |
| `apps/bi/plan_assumptions.py` | the assumption catalogue and defaults, `resolve`, set / delete assumptions, events and opening balances + audit |
| `apps/bi/plan_inputs.py` | `build(plan) -> (inputs, problems)`, `inputs_hash(inputs)` |
| `apps/bi/plan_engine.py` | `run(inputs) -> results` (pure): income statement, cash flow, balance sheet, ratios, break-even |
| `apps/bi/plan_runs.py` | `run_plan(plan, by)`: build → hash → reuse or run → store → audit |
| `apps/bi/views.py`, `serializers.py`, `urls.py` | the plan endpoints |
| `apps/audit/models.py` + migration | 6 new actions |
| `frontend/src/components/bi/PlansTab.jsx`, `PlanEditor.jsx`, `PlanResults.jsx` | the «الخطط» tab |
| `frontend/src/pages/BiPage.jsx`, `frontend/src/api/client.js` | tab entry, API calls |
| `apps/help/content/bi.py` | help for the tab (AR + EN) |
| `apps/tests/test_bi_plans.py`, `test_bi_plan_assumptions.py`, `test_bi_plan_inputs.py`, `test_bi_plan_engine.py`, `test_bi_plan_api.py`, `perf/test_budget_bi.py` | tests |

Line codes used below are the S1 catalogue: `net_sales`, `cost_of_sales`, `gross_profit` (total),
`other_revenue`, `interest_income`, `capital_gains`, `general_expenses`, `selling_expenses`,
`depreciation`, `operating_expenses`, `financing_expenses`, `unclassified`, `income_tax`, `net_profit`
(total); balance sheet: `cash`, `inventory`, `receivables`, `other_current_assets`, `fixed_assets_net`,
`other_assets`, `payables`, `short_term_debt`, `long_term_debt`, `other_liabilities`, `equity`.
Totals always come from `actuals.with_totals`.

---

### Task 1: Plan tables and the plan lifecycle

**Files:**
- Modify: `apps/bi/models.py`, `apps/audit/models.py`
- Create: `apps/bi/plans.py`, `apps/bi/migrations/0011_plans.py`, `apps/audit/migrations/0058_bi_s3_plan_actions.py`
- Test: `apps/tests/test_bi_plans.py`

**Interfaces:**
- Produces models (all with `entered_by` FK to `users.StaffProfile`, `SET_NULL`, and `updated_at`):
  - `Plan`: `name` (200), `kind` (`budget` | `long_range` | `study`), `base_year`, `base_month`
    (1–12), `horizon_months` (1–72), `status` (`draft` | `approved` | `locked`, default `draft`),
    `version` (default 1), `parent` (self FK, null, `PROTECT`), `note` (text, blank), `approved_by`,
    `approved_at`. Unique `(name, version)`.
  - `PlanAssumption`: `plan` (FK `CASCADE`), `key` (choices from `plan_assumptions.KEYS`, Task 2),
    `line` (char 40: a line code, `''` when the key takes none), `mode` (`''` | `growth` |
    `pct_sales` | `fixed_branch`), `year`, `month` (0 = the whole year, else 1–12), `branch` (FK
    `branches.Branch`, null, `PROTECT`), `value` (Decimal 18,4), `note` (255, required).
    Uniqueness is two partial constraints, the pattern `ActualMonth` already uses (the office
    PostgreSQL cannot be relied on for `nulls_distinct`): `(plan, key, line, year, month)` where
    `branch` is null, and `(plan, key, line, year, month, branch)` where it is not. The same
    conventions (`line` a code string or `''`, `month` 0 for the whole year, `branch` an id or
    `null`) hold in the API, in the `inputs` dictionary and in `resolve`.
  - `PlanEvent`: `plan`, `kind` (`branch_open` | `branch_close` | `capex` | `facility_draw`), `year`,
    `month`, `label` (200), `branch` (FK null; required for `branch_close`), `amount` (Decimal 18,2,
    ≥ 0; set-up cost / capex / principal; 0 allowed for `branch_close`), `life_months` (null),
    `mature_sales` (null), `ramp_months` (null), `monthly_cost` (null), `margin_pct` (null),
    `fac_kind` (blank; `Facility.KIND_CHOICES`), `rate_pct` (null), `tenor_months` (null),
    `grace_months` (default 0), `repayment` (blank; `Facility.REPAYMENT_CHOICES`), `upfront_fee`
    (default 0), `note` (255, required). `clean()` enforces the fields each kind needs:
    `branch_open` → `mature_sales`, `monthly_cost`; `capex` → `life_months ≥ 1`; `facility_draw` →
    `fac_kind`, `rate_pct`, `repayment`, and `tenor_months` when `fac_kind == 'term_loan'`.
  - `PlanOpening`: `plan`, `line` (FK `BiLine`, `kind='bs'`), `amount` (Decimal 18,2), `source`
    (`official` | `entered`). Unique `(plan, line)`.
  - `PlanRun`: `plan`, `inputs_hash` (64), `inputs` (JSON), `results` (JSON), `engine_version`
    (int), `ran_by`, `ran_at`. Unique `(plan, inputs_hash, engine_version)`.
- Produces in `plans.py`:
  - `class PlanError(official.FigureError)` — user-facing, Arabic text.
  - `require_draft(plan) -> None` — raises `PlanError('الخطة معتمدة أو مقفلة — أنشئ نسخة معدلة لتغييرها')`.
  - `create(data: dict, *, by) -> Plan` — fields `name, kind, base_year, base_month, horizon_months,
    note`; calls `plan_assumptions.seed_opening(plan, by=by)` (Task 2; until Task 2 lands, a stub that
    returns 0). `plan_assumptions` imports `plans`, so `plans` imports it inside the function.
  - `update(plan, data, *, by) -> Plan` — draft only.
  - `delete(plan, *, by) -> None` — draft only.
  - `revise(plan, *, by) -> Plan` — source must be `approved`; copies the plan with `version + 1`,
    `parent = plan`, `status = 'draft'`, and copies its assumptions, events and opening rows. Refused
    if a draft child of the same plan already exists.
  - `approve(plan, *, by, inputs_hash: str | None) -> Plan` — draft only; `by` must satisfy
    `access.can_manage_grants`; `inputs_hash` must be given and a `PlanRun` with it must exist
    (Task 6 passes the current hash); sets `approved_by/at`; in the same transaction sets the
    `parent` (if `approved`) to `locked`.
  - `lock(plan, *, by) -> Plan` — approved only; owner only.
  - Every function writes `AuditLog` (`bi_plan_changed` for create/update/delete/revise,
    `bi_plan_status_changed` for approve/lock) with before/after snapshots, inside
    `transaction.atomic()` with `select_for_update` on the plan row.

- [ ] **Step 1: Write the failing tests** in `test_bi_plans.py`:
  - `test_create_defaults`: `create({'name': 'موازنة 2027', 'kind': 'budget', 'base_year': 2026,
    'base_month': 12, 'horizon_months': 12}, by=owner)` → `status == 'draft'`, `version == 1`, one
    `bi_plan_changed` audit row.
  - `test_horizon_bounds`: 0 and 73 raise `PlanError`; 1 and 72 pass (ruling P16).
  - `test_update_refused_when_approved` and `test_delete_refused_when_approved` (Review Focus 4): the
    row is unchanged and no new audit row exists.
  - `test_approve_needs_owner`: an accountant with a grant → `PlanError`; an admin with a grant passes.
  - `test_approve_needs_matching_run`: no `PlanRun` with that hash → `PlanError`.
  - `test_revise_copies_children`: an approved plan with 2 assumptions, 1 event, 3 opening rows →
    the copy has the same counts, `version == 2`, `parent == plan`, `status == 'draft'`.
  - `test_revise_twice_refused`: a second revise while a draft child exists → `PlanError`.
  - `test_approving_revision_locks_parent`.
  - `test_event_clean_per_kind`: a `capex` event without `life_months` and a `facility_draw` term
    loan without `tenor_months` both fail `full_clean()`.
  - `test_assumption_unique_with_null_branch`: two rows with the same `(plan, key, line='', year,
    month=0, branch=None)` → `IntegrityError`; the same with one branch set on both → `IntegrityError`;
    one with a branch and one without → both saved.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plans --noinput --keepdb`. Expected: fails (no models).
- [ ] **Step 3: Implement** the models, both migrations (`makemigrations bi audit`, renamed as in
  Files) and `plans.py`. The six audit actions with Arabic labels: «ذكاء الأعمال — تعديل خطة»,
  «— تعديل افتراض خطة», «— تعديل حدث في خطة», «— تعديل رصيد افتتاحي لخطة», «— تشغيل خطة»,
  «— اعتماد أو قفل خطة».
- [ ] **Step 4: Run** the same command, then `makemigrations --check --dry-run`. Expected: OK, "No
  changes detected".
- [ ] **Step 5: Commit** `feat(bi-s3a): plan tables + lifecycle (draft → approved → locked, revisions)`.

### Task 2: The assumption catalogue, events and opening balances

**Files:**
- Create: `apps/bi/plan_assumptions.py`
- Modify: `apps/bi/plans.py` (replace the `seed_opening` stub call)
- Test: `apps/tests/test_bi_plan_assumptions.py`

**Interfaces:**
- Consumes: Task 1 models, `plans.require_draft`, `official.money`, `official.balance_status`,
  `OfficialFigure`.
- Produces:
  - `KEYS`: `sales_growth_pct`, `gross_margin_pct`, `line` (needs `line` + `mode`), `stock_days`,
    `receivable_days`, `supplier_days`, `tax_rate_pct`, `inflation_pct`.
  - `LINE_CODES = ('general_expenses', 'selling_expenses', 'other_revenue', 'interest_income',
    'capital_gains')` — the only lines a `line` assumption may name.
  - `BRANCH_KEYS = ('sales_growth_pct', 'gross_margin_pct', 'line')` — the only keys that accept a
    branch.
  - `DEFAULTS = {'sales_growth_pct': Decimal('0'), 'tax_rate_pct': Decimal('22.5'),
    'inflation_pct': Decimal('0')}` (the other defaults come from the base data, ruling P4).
  - `resolve(rows: list[dict], key, year, month, *, line='', branch=None) -> dict | None` — pure;
    `rows` are dicts `{key, line, mode, year, month, branch, value}`; returns the winning row by
    ruling P3, or `None`. Used by the engine, so it must not touch the database.
  - `set_assumption(plan, data, *, by) -> PlanAssumption` — upsert on the unique key; validates the
    key / line / mode / branch combinations above, `month` 0–12, `year` within the plan's
    months, `note` non-blank, percentages between −100 and 1000, days between 0 and 720.
  - `delete_assumption(row, *, by) -> None`.
  - `save_event(plan, data, *, by, pk=None) -> PlanEvent` (runs `full_clean()`; the event's month must
    be within the plan's months) and `delete_event(event, *, by) -> None`.
  - `seed_opening(plan, *, by) -> int` — ruling P13: when `base_month` is 12 (period `FY`) or 6
    (`H1`) and `official.balance_status(base_year, period)['balanced']`, copy that period's
    balance-sheet figures into `PlanOpening` with `source='official'`; returns the rows written.
  - `set_opening(plan, line_code, amount, *, by) -> PlanOpening` (source `entered`; a blank amount
    deletes the row) and `opening_status(plan) -> dict` with the same keys as
    `official.balance_status` (`balanced`, `assets`, `liabilities`, `equity`, `difference`,
    `missing`), tolerance 1.00.
  - All writes: `require_draft`, `transaction.atomic()`, audit with before/after
    (`bi_plan_assumption_changed`, `bi_plan_event_changed`, `bi_plan_opening_changed`).

- [ ] **Step 1: Write the failing tests:**
  - `test_resolve_order` (ruling P3): rows for company-year (month 0) 10, company-month(3) 12, branch-year (month 0) 15,
    branch-month(3) 20 → `resolve(..., year=2027, month=3, branch=7)` gives 20; month 4 branch 7
    gives 15; month 3 branch 8 gives 12; month 4 branch 8 gives 10; year 2028 gives `None`.
  - `test_resolve_line_mode`: a `line` row for `general_expenses` with mode `pct_sales` is returned
    with its mode; asking for `selling_expenses` gives `None`.
  - `test_set_assumption_validation`: a branch on `tax_rate_pct`, a `line` key without `mode`, a line
    outside `LINE_CODES`, a blank note, and a year outside the plan each raise `PlanError`.
  - `test_set_assumption_upserts_and_audits`: two saves on the same key → one row, two audit rows,
    the second with the old value in `before`.
  - `test_writes_refused_on_approved_plan` (Review Focus 4): assumption, event and opening.
  - `test_seed_opening_from_balanced_official_year`: FY 2026 entered and balanced, base 2026-12 →
    11 rows with `source='official'`; with base 2026-11 → 0 rows.
  - `test_seed_opening_skips_unbalanced_year`: 0 rows.
  - `test_opening_status_missing_and_difference`: 10 of 11 lines entered → `balanced False`,
    `missing == ['other_assets']`; all entered with assets 320,000 vs 319,000 → `difference 1000.00`.
  - `test_event_outside_plan_months_refused`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plan_assumptions --noinput --keepdb`. Expected: fails.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** it again plus `apps.tests.test_bi_plans`. Expected: OK.
- [ ] **Step 5: Commit** `feat(bi-s3a): plan assumptions, events and opening balances with audit`.

### Task 3: The inputs builder

**Files:**
- Create: `apps/bi/plan_inputs.py`
- Modify: `apps/bi/ratios.py` (extract one helper, behaviour unchanged)
- Test: `apps/tests/test_bi_plan_inputs.py`, `apps/tests/test_bi_ratios.py` (must still pass)

**Interfaces:**
- Consumes: Tasks 1–2, `grid.year_grid(view='official')`, `ActualMonth`, `debt.schedule`,
  `debt.rate_on`, `debt.in_force`, `Facility`, `FacilityMonth`, `working_capital.year_rows`.
- Produces in `ratios.py`: `monthly_service(months: list[tuple[int, int]]) -> dict[(y, m), dict]`
  with `{'interest', 'principal', 'drawn', 'limit'}` per month, using exactly the rule now inside
  `year_rows` (no facility in force = zero; an in-force facility without its row = `None`).
  `year_rows` calls it.
- Produces in `plan_inputs.py`:
  - `ENGINE_VERSION = 1`.
  - `plan_months(plan) -> list[tuple[int, int]]` — the `horizon_months` months after the base month.
  - `build(plan) -> tuple[dict, list[dict]]` — `(inputs, problems)`; each problem is
    `{'level': 'blocks_all' | 'blocks_balance' | 'info', 'code': str, 'text': Arabic str}`.
  - `inputs_hash(inputs) -> str` — SHA-256 hex of
    `json.dumps(inputs, sort_keys=True, separators=(',', ':'), ensure_ascii=False)`.
  - The `inputs` dictionary (all amounts as strings, e.g. `"100000.00"`; `null` for unknown):

    ```python
    {
      'engine': 1,
      'base': [2026, 12], 'months': [[2027, 1], ...],            # plan months
      'window': [[2026, 1], ..., [2026, 12]],                     # the 12 base months, oldest first
      'base_pl': {'company': {line: [12 strings]}, '7': {line: [12]}, ...},   # ruling P1; component IS lines only
      'assumptions': [{'key', 'line', 'mode', 'year', 'month', 'branch', 'value'}, ...],   # sorted
      'events': [{'kind', 'year', 'month', 'label', 'branch', 'amount', 'life_months', 'mature_sales',
                  'ramp_months', 'monthly_cost', 'margin_pct'}, ...],          # branch_open / branch_close / capex, sorted
      'facilities': [{'code', 'planned': bool, 'revolving': bool, 'opening': str,
                      'draws': [[y, m, amount]], 'rows': [[y, m, principal, interest, fees]]}, ...],
                     # rows cover the plan months AND the 12 months after the horizon (the engine uses
                     # the extra year only to split short-term from long-term debt)
      'opening': {bs_line: str} | None,                            # None unless complete and balanced
      'days': {'stock': str | None, 'receivable': str | None, 'supplier': str | None},   # base-month actual days
      'history': {'ebitda': [12], 'depreciation': [12], 'interest': [12], 'principal': [12]},   # nullable entries
      'register_debt': {'short': str, 'long': str},                # register balances at the base month (P11)
    }
    ```
  - **`base_pl`:** one query sums `ActualMonth` per `(branch, year, month, line)` over the window for
    branch rows; `company[line][i]` = the Official-view company figure for that month (the grid line
    value + that line's reconciliation value) − the sum of the branch rows. A window month whose grid
    value for `net_sales` is `None` → problem `blocks_all`, code `base_month_missing`, text naming
    the months.
  - **`facilities` (ruling P7 / P8):** for each `Facility` with `status == 'active'` in force at the
    base month: `rows` = its `debt.schedule` instalments dated after the base month end, up to 12
    months past the last plan month, bucketed by month (`fees` = `annual_fee_pct` × limit ÷ 1200 per month);
    `opening` = the schedule's opening balance of the first such instalment for a term loan, or the
    latest `FacilityMonth.drawn_balance` (else the limit) for the other kinds, which are
    `revolving: True` with interest = opening × rate ÷ 1200 every plan month. A `None` interest →
    `blocks_all` problem `facility_rate_missing` naming the code. A term loan whose latest actual
    drawn balance differs from the schedule balance by more than 1.00 → an `info` problem with both
    figures. Each `facility_draw` event becomes a facility with `planned: True`: build an unsaved
    `Facility(kind=fac_kind, principal=amount, limit=amount, rate_type='fixed', fixed_rate=rate_pct,
    start=date(year, month, 1), tenor_months, grace_months, repayment, payment_day=1)` and pass it to
    `debt.schedule`; `draws = [[year, month, amount]]`; the upfront fee goes into the draw month's
    `fees`.
  - **`opening`:** the plan's `PlanOpening` rows when `plan_assumptions.opening_status(plan)` is
    balanced; otherwise `None` plus a `blocks_balance` problem `opening_incomplete` listing the
    missing lines or the difference.
  - **`days`:** the base month's `stock_days`, `receivable_days`, `supplier_days` from
    `working_capital.year_rows(base_year)`. A `None` here is only a problem (`blocks_balance`, code
    `days_missing`) when no company-level assumption for that key covers the first plan year.
  - **`history`:** the 12 window months' EBITDA (net profit + financing + tax + depreciation from the
    official grids), depreciation, and `ratios.monthly_service` interest and principal.
  - **`register_debt`:** `short` = principal due in the 12 months after the base month across
    register term loans + every revolving opening; `long` = the rest of the term-loan openings.

- [ ] **Step 1: Write the failing tests** (fixtures: `ActualMonth` rows with source `'softech'` as in
  the S1/S2 tests; 2026 window; branch 7 with `net_sales` 100,000 and `cost_of_sales` 75,000 a month;
  company-level `depreciation` 1,000 a month):
  - `test_base_pl_per_branch_and_company`: `base_pl['7']['net_sales'] == ['100000.00'] * 12`;
    `base_pl['company']['depreciation'] == ['1000.00'] * 12`; `base_pl['company']['net_sales'] ==
    ['0.00'] * 12`.
  - `test_company_row_carries_the_reconciliation`: an official FY `net_sales` of 1,212,000 against the
    system 1,200,000 → `sum(base_pl['company']['net_sales']) == 12000.00` and the 12 company totals
    equal the Official grid.
  - `test_missing_base_month_blocks_all` (Review Focus 1): delete month 5's rows → a `blocks_all`
    problem whose text contains `2026-05`.
  - `test_existing_term_loan_rows`: a 1,200,000 term loan at 20 % fixed, 24 months, start 2026-01-01,
    payment day 5, base 2026-12 → first plan row `[2027, 1, '50000.00', '10833.33', '0.00']` and
    `opening == '650000.00'`.
  - `test_revolving_facility_holds_its_balance`: an overdraft, limit 2,000,000, rate 24 %, last
    drawn 1,500,000 → `revolving True`, every plan month's interest `'30000.00'`, principal `'0.00'`.
  - `test_floating_without_rate_blocks_all`.
  - `test_planned_draw_becomes_a_facility`: a `facility_draw` event 2027-01, 1,200,000, 20 %, term
    loan 24 months, equal principal → `planned True`, `draws == [[2027, 1, '1200000.00']]`, first row
    `[2027, 2, '50000.00', '20000.00', '0.00']`.
  - `test_opening_none_when_unbalanced` (Review Focus 2): `inputs['opening'] is None` and a
    `blocks_balance` problem `opening_incomplete`.
  - `test_days_from_s2_or_problem`.
  - `test_hash_is_stable_and_changes_with_inputs`: two `build` calls → the same hash; changing one
    assumption value → a different hash.
  - `test_query_count_flat_in_branches`: `build` with 2 branches and with 6 branches uses the same
    number of queries (`assertNumQueries` on the measured figure).
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plan_inputs apps.tests.test_bi_ratios --noinput --keepdb`.
  Expected: the new module fails; `test_bi_ratios` passes before and after the extraction.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command. Expected: OK.
- [ ] **Step 5: Commit** `feat(bi-s3a): plan inputs builder (base window, facilities, opening, hash)`.

### Task 4: The engine — income statement

**Files:**
- Create: `apps/bi/plan_engine.py`
- Test: `apps/tests/test_bi_plan_engine.py` (`SimpleTestCase`: the engine never touches the database)

**Interfaces:**
- Consumes: the `inputs` dictionary of Task 3, `plan_assumptions.resolve`, `plan_assumptions.DEFAULTS`,
  `actuals.with_totals`.
- Produces:
  - `class EngineError(Exception)`.
  - `run(inputs: dict) -> dict` — this task fills these keys (Task 5 adds the rest):

    ```python
    {
      'engine': 1, 'months': [[y, m], ...],
      'pl': {'total': {line: [N strings]},            # every IS line incl. gross_profit, operating_expenses, net_profit
             'company': {line: [N]}, 'branches': {'7': {line: [N]}, 'new:<event index>': {...}}},
      'years': {'2027': {line: str}},                 # calendar-year sums of pl.total (partial years included, flagged)
      'partial_years': ['2032'],
      'defaults_used': [{'key', 'line', 'text'}],     # ruling P4, sorted, no duplicates
      'notes': [str],
      'cash_flow': None, 'balance': None, 'ratios': None, 'break_even': None,   # Task 5
    }
    ```
  - Rules, in order, for each plan month `t` (calendar `y, m`), per unit `u` (a branch id,
    `'company'`, or a new branch):
    1. **Sales (P2, P9):** `sales[u][t] = prev × (1 + g/100)` where `prev` is the same unit's value
       12 months earlier (base window or an earlier plan month) and `g = resolve('sales_growth_pct',
       y, m, branch=u)`, falling back to the company row, then the default. A closed branch is 0
       from its closing month. A new branch: 0 before opening; month `k` of its life (1-based) =
       `mature_sales × min(k, ramp) / ramp` for its first 12 months; from month 13 the growth rule
       applies to its own value 12 months earlier.
    2. **Cost of sales (P4):** `sales × (1 − margin/100)`; `margin = resolve('gross_margin_pct')`,
       else the unit's own margin over the base window (sum of sales − sum of cost) ÷ sum of sales,
       else the company-wide base margin; a new branch uses its event `margin_pct`, else the
       resolved company margin.
    3. **Planned lines (P5)** for each code in `LINE_CODES`: `row = resolve('line', y, m, line=code,
       branch=u)`; `growth` → `prev × (1 + value/100)`; `pct_sales` → `sales[u][t] × value/100`;
       `fixed_branch` → for a branch unit, `value × inflation index`; for `'company'`, 0. With no row:
       the P4 default for that line. The inflation index is 1 in the first plan calendar year and is
       multiplied by `(1 + inflation_pct/100)` each later January.
    4. **New-branch running cost (P9):** `monthly_cost × inflation index` added to the new branch's
       `general_expenses` from its opening month.
    5. **Depreciation (P6), company level:** existing = the base window's average monthly
       depreciation, each month capped at what remains of the opening `fixed_assets_net` (when
       `inputs['opening']` is `None`, uncapped, with a note). Plus, for each `capex` and each
       `branch_open` with `amount > 0`: `amount ÷ life_months` (default life 60 for a branch set-up)
       from the month after the event for `life_months` months, the last month taking the rounding
       difference.
    6. **Financing (P7), company level:** the sum over `inputs['facilities']` of that month's
       `interest + fees` (plan months only; rows past the horizon are ignored here).
    7. **`operating_expenses` and `unclassified`:** carried at 0 (the S1 catalogue keeps
       `operating_expenses` as a real line that S1 does not fill from top-ups; the plan does not
       project it; a non-zero base total for either adds a note naming the amount left out).
    8. **Tax (P10), company level:** `rate × max(0, profit before tax)`, where profit before tax is
       the company-wide total of all the above.
    9. **Totals:** `with_totals` per unit and for `total`. Every amount is quantized to 0.01 when
       stored in the result; `prev` uses the stored (rounded) value so a re-run is identical.

- [ ] **Step 1: Write the failing tests** (a helper `base_inputs(**over)` builds the Task 3 dictionary
  by hand: base 2026-12, 12 plan months, branch `'7'` with sales 100,000, cost 75,000 and
  `general_expenses` 10,000 a month, company `depreciation` 1,000 a month, no facilities,
  `opening=None`):
  - `test_flat_with_defaults`: no assumptions → every month sales `100000.00`, cost `75000.00`,
    general `10000.00`, depreciation `1000.00`, tax `3150.00` (22.5 % of 14,000), net profit
    `10850.00`; `defaults_used` names `sales_growth_pct`, `gross_margin_pct`, `inflation_pct`,
    `tax_rate_pct`.
  - `test_growth_ten_percent`: `sales_growth_pct` 10 for 2027 → sales `110000.00`, cost `82500.00`,
    tax `3712.50`, net profit `12787.50`.
  - `test_growth_keeps_the_season` (P2): base window with January 200,000 and the rest 100,000,
    growth 10 % → January `220000.00`, February `110000.00`.
  - `test_second_year_compounds`: horizon 24, growth 10 % in 2027 and 20 % in 2028 → January 2028
    `132000.00`.
  - `test_month_override_beats_year` (P3): year 10 %, month 3 → 0 % gives March `100000.00`.
  - `test_margin_assumption`: `gross_margin_pct` 30 → cost `70000.00`.
  - `test_line_modes` (P5): `pct_sales` 12 on `general_expenses` → `12000.00`; `fixed_branch` 8,000 →
    `8000.00` in 2027 and, with inflation 10 % in 2028, `8800.00` in January 2028; `growth` 5 →
    `10500.00`.
  - `test_inflation_default_for_expenses` (P4): inflation 10 % in 2027, no line row → general
    `11000.00`; `other_revenue` unchanged.
  - `test_capital_gains_default_zero` (P4).
  - `test_new_branch_ramp` (P9): `branch_open` 2027-03, mature 60,000, ramp 3, margin 25, monthly
    cost 5,000, amount 120,000, life 60 → its sales March `20000.00`, April `40000.00`, May–December
    `60000.00`; its general expenses `5000.00` from March; depreciation rises by `2000.00` from
    April; nothing before March.
  - `test_branch_close_zeroes_its_lines`: `branch_close` of 7 in 2027-07 → sales, cost and general
    0 from July; company depreciation unchanged.
  - `test_capex_depreciation_and_last_month_rounding`: capex 100,000 in 2027-01, life 3 → February
    `33333.33`, March `33333.33`, April `33333.34`, May 0 (each on top of the existing 1,000).
  - `test_existing_depreciation_stops_at_net_fixed_assets` (P6): opening `fixed_assets_net` 2,500 →
    months `1000.00`, `1000.00`, `500.00`, then 0.
  - `test_financing_from_facility_rows` (P7): one facility with rows `[2027, 1, 50000, 10833.33, 0]`
    → `financing_expenses` January `10833.33`.
  - `test_loss_pays_no_tax` (P10, Review Focus 3): growth −50 % → tax `0.00`, net profit negative.
  - `test_zero_sales_branch_uses_company_margin` (Review Focus 3): a second branch with zero base
    sales and a `fixed_branch` line → no exception, cost 0.
  - `test_deterministic`: two `run` calls → `json.dumps(..., sort_keys=True)` identical.
  - `test_year_sums_and_partial_year`: horizon 18 → `years['2027']['net_sales'] == '1200000.00'` and
    `partial_years == ['2028']`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plan_engine --noinput --keepdb`. Expected: fails.
- [ ] **Step 3: Implement** `run` up to the income statement.
- [ ] **Step 4: Run** it again. Expected: OK.
- [ ] **Step 5: Commit** `feat(bi-s3a): plan engine — monthly income statement per branch`.

### Task 5: The engine — cash flow, balance sheet, ratios, break-even

**Files:**
- Modify: `apps/bi/plan_engine.py`
- Test: `apps/tests/test_bi_plan_engine.py`

**Interfaces:**
- Consumes: Task 4's results, `ratios._calc` / `ratios._div` / `ratios.Ratio` (import them; do not
  copy the formulas).
- Produces the remaining keys of `run(inputs)`:

  ```python
  'balance': {bs_line: [N strings]} | None,
  'cash_flow': {'net_profit', 'depreciation', 'change_inventory', 'change_receivables',
                'change_payables', 'capex', 'draws', 'repayments', 'net_cash_flow',
                'cash_open', 'cash_close': [N strings]} | None,
  'ratios': [N × {'ebitda_ttm', 'debt_service_ttm', 'interest_ttm', 'debt',
                  'dscr', 'interest_cover', 'debt_ebitda', 'current_ratio': {'value', 'reason'},
                  'stock_days', 'receivable_days', 'supplier_days', 'cash_cycle'}] | None,
  'break_even': {'2027': str | None},
  'locked': [problem codes that locked the three blocks] ,
  ```
  - **Locked (spec §6.2a):** when `inputs['opening']` is `None`, or a needed days figure is unknown
    (no assumption and `inputs['days'][k]` is `None`), `balance`, `cash_flow` and `ratios` are
    `None` and `locked` lists why. `break_even` and the income statement are always filled.
  - **Days → balances (P11):** for month `t`, window = `t` and the two months before it (plan months
    or base-window months); `inventory = stock_days × Σ cost_of_sales(window) ÷ calendar days in the
    window`; `receivables` the same with `net_sales` and `receivable_days`; `payables` with
    `cost_of_sales` and `supplier_days`. Days = `resolve(key, y, m)` (company level only), else
    `inputs['days']`.
  - **Debt (P11):** per facility, balance = opening + draws to date − principal to date (never below
    0; an instalment larger than the balance is cut to the balance). Rows dated after the last plan
    month are read only for the short-term split, never for the income statement or the cash flow. `short_term_debt` = principal
    due in the next 12 months across all facilities + revolving balances + `other_short`;
    `long_term_debt` = the rest + `other_long`, where `other_short = opening.short_term_debt −
    register_debt.short` and `other_long = opening.long_term_debt − register_debt.long` (held flat;
    a non-zero value adds a note with the amount; a negative value adds a note saying the register
    holds more debt than the opening balance sheet).
  - **Fixed assets:** `fixed_assets_net = previous + capex of the month − depreciation of the month`.
  - **Flat lines:** `other_current_assets`, `other_assets`, `other_liabilities`.
  - **Equity:** previous + the month's net profit (ruling P12).
  - **Cash flow (spec §8, indirect):** `net_cash_flow = net_profit + depreciation − Δinventory −
    Δreceivables + Δpayables − capex + draws − repayments`; `cash_close = cash_open + net_cash_flow`.
    `capex` includes new-branch set-up costs.
  - **Identity check:** for every month, `|assets − liabilities − equity| ≤ 0.05`, else
    `EngineError` naming the month and the difference. Work in unrounded `Decimal` internally and
    quantize only when writing the result, so rounding cannot break the identity.
  - **Ratios (P15):** EBITDA = net profit + financing + tax + depreciation. The trailing 12 months
    for plan month `t` = the last `12 − t` entries of `inputs['history']` (when `t < 12`) followed by
    the plan months. A `None` history entry inside the window → that ratio is `Ratio(None,
    'missing')`. `dscr = EBITDA_ttm ÷ (interest_ttm + principal_ttm)` and `interest_cover =
    (EBITDA_ttm − depreciation_ttm) ÷ interest_ttm`, both with `earnings_num=True`; `debt_ebitda =
    total register-and-planned debt at month end ÷ EBITDA_ttm`; `current_ratio = (cash + inventory +
    receivables + other_current_assets) ÷ (payables + short_term_debt + other_liabilities)`.
    A plan with no facility at all gives `missing` for DSCR, interest cover and debt / EBITDA, as S2
    does. The days and cash cycle echo the days used.
  - **Break-even:** per calendar year, `(general_expenses + selling_expenses + depreciation +
    financing_expenses) ÷ (gross_profit ÷ net_sales)`; `None` when sales or gross profit ≤ 0
    (Review Focus 3).

- [ ] **Step 1: Write the failing tests** (extend `base_inputs` with `opening` = cash 50,000,
  inventory 150,000, receivables 20,000, fixed_assets_net 100,000, payables 120,000, equity 200,000,
  the other lines 0; `days` = stock 60, receivable 7, supplier 45; growth 10 % for 2027):
  - `test_locked_without_opening` (Review Focus 2): `opening=None` → `balance`, `cash_flow` and
    `ratios` are `None`, `locked == ['opening_incomplete']`, the income statement and `break_even`
    are filled.
  - `test_locked_without_days`: `days.stock = None` and no assumption → locked with `days_missing`;
    adding a `stock_days` assumption unlocks it.
  - `test_inventory_from_days` (P11): January 2027 window = Nov, Dec 2026, Jan 2027 = 92 days, cost
    75,000 + 75,000 + 82,500 = 232,500 → inventory `151630.43`; March 2027 window = 90 days, cost
    247,500 → `165000.00`.
  - `test_receivables_and_payables_from_days`: March 2027: sales 330,000 over 90 days × 7 →
    `25666.67`; payables 247,500 ÷ 90 × 45 → `123750.00`.
  - `test_cash_flow_identity_each_month`: for all 12 months `cash_close − cash_open ==
    net_cash_flow` and assets = liabilities + equity to the cent (sum the result lines).
  - `test_first_month_cash`: January 2027: net profit 12,787.50 + depreciation 1,000 − (151,630.43 −
    150,000) − (receivables January − 20,000) + (payables January − 120,000), with receivables
    January = 310,000 ÷ 92 × 7 = `23586.96` and payables January = 232,500 ÷ 92 × 45 = `113722.83` →
    `net_cash_flow == '2292.94'` and `cash_close == '52292.94'`.
  - `test_planned_draw_moves_cash_and_debt`: a planned facility drawing 1,200,000 in 2027-01 with
    24 monthly rows from 2027-02 (principal 50,000 each; the rows run past the 12-month horizon) →
    `draws` January `1200000.00`; `repayments` February `50000.00`; debt at the end of January
    1,200,000, of which `short_term_debt` 600,000 (the 12 instalments of February 2027 – January
    2028) and `long_term_debt` 600,000; at the end of December 2027 debt 650,000, short 600,000,
    long 50,000.
  - `test_unexplained_opening_debt_stays_flat`: opening `long_term_debt` 300,000, no register
    facility → 300,000 every month and a note.
  - `test_capex_reduces_cash_and_adds_fixed_assets`.
  - `test_ratios_reach_back_into_history` (P15): history EBITDA 14,000 a month, interest and
    principal 0 with a facility present → DSCR is `n/m` (denominator 0); with a `None` history
    interest → `missing` for the first 11 months and a value in month 12.
  - `test_no_facility_ratios_missing`.
  - `test_current_ratio`: March 2027 from the lines above.
  - `test_break_even`: 2027: fixed = 120,000 + 12,000 = 132,000; margin 25 % → `528000.00`.
  - `test_break_even_none_on_zero_margin` (Review Focus 3).
  - `test_identity_violation_raises`: monkeypatch one balance line → `EngineError`.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plan_engine --noinput --keepdb`. Expected: the new
  tests fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** it again. Expected: OK.
- [ ] **Step 5: Commit** `feat(bi-s3a): plan engine — cash flow, balance sheet, ratios, break-even`.

### Task 6: Runs and the API

**Files:**
- Create: `apps/bi/plan_runs.py`
- Modify: `apps/bi/views.py`, `apps/bi/serializers.py`, `apps/bi/urls.py`, `apps/tests/perf/budgets.py`
- Test: `apps/tests/test_bi_plan_api.py`, `apps/tests/perf/test_budget_bi.py`

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces `plan_runs.run_plan(plan, *, by) -> dict`:
  `{'run_id' | None, 'inputs_hash', 'reused': bool, 'problems': [...], 'results': dict | None}`.
  It calls `plan_inputs.build`; with a `blocks_all` problem it stores nothing and returns
  `results=None`; otherwise it reuses the `PlanRun` with the same `(plan, inputs_hash,
  engine_version)` or runs the engine and stores one (Review Focus 5), and writes one `bi_plan_run`
  audit row (with the hash and `reused`).
  `plan_runs.latest(plan) -> PlanRun | None` and
  `plan_runs.current_hash(plan) -> str` (build + hash, no run).
- Produces endpoints (all `BI`; bodies and errors follow the S2 pattern: body-shape problems → 400,
  `PlanError` / `ValidationError` → 400 `{"errors": [...]}`, amounts as strings):

  | Method + path | Does |
  |---|---|
  | `GET, POST /api/bi/plans/` | list (id, name, kind, base, horizon, status, version, parent, approved_by/at, last run time); create |
  | `GET, PATCH, DELETE /api/bi/plans/<id>/` | the plan with its `opening` rows, `opening_status`, `assumptions`, `events`, `is_current` (latest run hash == current hash) and `can_approve`; edit basics; delete a draft |
  | `PUT /api/bi/plans/<id>/assumptions/` | upsert one assumption (body = the row) |
  | `DELETE /api/bi/plans/<id>/assumptions/<aid>/` | delete one |
  | `POST /api/bi/plans/<id>/events/`, `PATCH, DELETE /api/bi/plans/<id>/events/<eid>/` | events |
  | `PUT /api/bi/plans/<id>/opening/<slug:line_code>/` | set or clear one opening balance |
  | `POST /api/bi/plans/<id>/run/` | `run_plan`; 200 with `problems` and `results` (results `null` when blocked) |
  | `GET /api/bi/plans/<id>/results/` | the latest stored run (404 when none) with `is_current` |
  | `POST /api/bi/plans/<id>/revise/`, `/approve/`, `/lock/` | lifecycle; approve passes `plan_runs.current_hash(plan)` |
  | `GET /api/bi/plan-meta/` | the assumption keys, line codes, modes, event kinds, defaults and the live branch list, with Arabic labels, so the screen holds no rule of its own |

- Perf budgets (measure, then set the ceiling 2–3 above, with the measurement in the comment, as S2
  did): `bi/plans` (list), `bi/plan-detail` (report), `bi/plan-results` (report). The results
  endpoint reads one stored row: its query count must not change with the horizon.

- [ ] **Step 1: Write the failing tests** in `test_bi_plan_api.py`:
  - `test_requires_both_locks`: no grant → 403 on every new URL (parametrised over the table).
  - `test_create_then_detail`: POST creates; GET returns `opening_status.balanced == False` and
    empty lists.
  - `test_assumption_upsert_and_delete`.
  - `test_event_crud_validates_per_kind`: a term-loan draw without tenor → 400 with `errors`.
  - `test_opening_put_and_clear`.
  - `test_run_returns_problems_when_blocked` (Review Focus 1): no actuals → 200, `results is None`,
    a `blocks_all` problem, no `PlanRun` row.
  - `test_run_stores_and_reuses` (Review Focus 5): two POSTs → one `PlanRun`, the second
    `reused True`, identical `results`; changing an assumption then running → a second row.
  - `test_results_is_current_flag`: after changing an assumption without running, GET results has
    `is_current False`.
  - `test_approve_needs_current_run_and_owner`: accountant → 403/400; owner with a stale run → 400;
    owner after a fresh run → 200 and `status == 'approved'`.
  - `test_writes_refused_after_approval` (Review Focus 4): assumption PUT, event POST, opening PUT,
    PATCH and DELETE each → 400; counts unchanged.
  - `test_revise_and_lock_flow`: revise → a draft v2; approving v2 locks v1.
  - `test_non_dict_bodies_are_400`.
  - `test_plan_meta_lists_keys_and_branches`.
  Budget tests in `perf/test_budget_bi.py` for the three budgets.
- [ ] **Step 2: Run** `... test apps.tests.test_bi_plan_api apps.tests.perf.test_budget_bi --noinput --keepdb`.
  Expected: fails.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command plus `apps.tests.test_bi_plans apps.tests.test_bi_plan_assumptions
  apps.tests.test_bi_plan_inputs apps.tests.test_bi_plan_engine`. Expected: OK.
- [ ] **Step 5: Commit** `feat(bi-s3a): plan runs (hash, reuse) + /api/bi/plans endpoints`.

### Task 7: The «الخطط» tab and help

**Files:**
- Create: `frontend/src/components/bi/PlansTab.jsx`, `PlanEditor.jsx`, `PlanResults.jsx`
- Modify: `frontend/src/pages/BiPage.jsx`, `frontend/src/api/client.js`, `apps/help/content/bi.py`
- Test: `apps/tests/test_help.py` (existing; must pass), `npx eslint src/components/bi`, `npm run build`

**Interfaces:**
- Consumes: the Task 6 endpoints. The screen does no arithmetic and holds no rule: labels, keys,
  modes and defaults come from `/api/bi/plan-meta/`; every figure is shown as the API sent it.
- Produces:
  - `BiPage` tab `{ key: 'plans', label: 'الخطط', Comp: PlansTab }` after `debt`.
  - `PlansTab`: the plan list (name, kind, base month, horizon, status badge, version) with «+ خطة
    جديدة» as an inline form row (name, kind, base month, horizon, note), and the selected plan
    shown below it in the page (`?tab=plans&plan=<id>` in the URL so a refresh keeps the place).
  - `PlanEditor` (the selected plan), sections stacked in this order:
    1. **Header:** name, status, version, and the buttons «تشغيل» (run), «اعتماد» (approve; only
       when `can_approve`), «نسخة معدلة» (revise; approved plans), «قفل» (lock). A non-draft plan
       shows every input read-only with one line saying why.
    2. **الرصيد الافتتاحي** (opening balance sheet): the 11 lines with `InlineInput`, each tagged
       رسمي / مدخل, and the balance line (assets, liabilities + equity, difference) in red until it
       balances.
    3. **الافتراضات** (assumptions): one table per key group (sales and margin; expense and income
       lines with their mode; days; tax and inflation), one column per plan year, a cell editor
       that asks for the value and the required «لماذا؟» note together, and a «+ تخصيص» row action
       to add a month or branch override. Cells with no assumption show the default in grey.
    4. **الأحداث** (events): a list with an inline add row per kind (فتح فرع / إغلاق فرع / إنفاق
       رأسمالي / سحب تسهيل), each showing only its kind's fields.
  - `PlanResults`: the problems list first (blocking ones in red, with the plain message); then
    year tabs, and for the chosen year four tables by month: قائمة الدخل (with a branch picker:
    الإجمالي / the company level / each branch), التدفق النقدي, الميزانية المختصرة, النسب البنكية;
    a «نقطة التعادل» line per year; the "defaults used" and notes lists. When the three balance
    blocks are locked, each shows one calm box with the reason instead of a table. A stale result
    (`is_current == false`) shows a single line «تغيّرت المدخلات — شغّل الخطة لتحديث النتائج».
  - Reuse `shared.jsx` (`InlineInput`, `money`, `ErrorLine`, `YearSelect`, `MONTHS_AR`) and the
    `RatioCell` from `DebtCashTab.jsx` (move it to `shared.jsx`).
  - Tour anchors (`data-tour`) on the run button, the opening table, the assumptions table and the
    results tabs.
  - Help in `apps/help/content/bi.py`: a `plans` tab entry in Arabic and English covering: what a
    plan starts from, the three statuses and revisions, the defaults, why the cash and balance
    blocks may be locked, what each event kind does, and that drawings are not modelled (P12);
    `updated` set to the day of the change.

- [ ] **Step 1: Add the API calls** to `client.js` (`biApi.plans`, `plan`, `createPlan`, `patchPlan`,
  `deletePlan`, `saveAssumption`, `deleteAssumption`, `saveEvent`, `deleteEvent`, `saveOpening`,
  `runPlan`, `planResults`, `revisePlan`, `approvePlan`, `lockPlan`, `planMeta`).
- [ ] **Step 2: Build the three components** and the tab entry. Month saves and cell saves are
  serialised (one in flight at a time, then refetch), as `FacilityPanel` does.
- [ ] **Step 3: Write the help** and run `... test apps.tests.test_help --noinput --keepdb`. Expected: OK.
- [ ] **Step 4: Run** `npx eslint src/components/bi src/pages/BiPage.jsx` (0 errors) and
  `npm run build`. Expected: both pass.
- [ ] **Step 5: Browser check on the e2e database** (the controller runs this; `config.settings_e2e`,
  never the office database): create a plan with base 2026-12 on seeded actuals; enter a balanced
  opening sheet; set growth 10 % with a note; add a capex event and a term-loan draw; run; see the
  four tables and the break-even line; change an assumption and see the stale line; run again;
  approve as the owner; confirm every input is read-only; revise and see version 2.
- [ ] **Step 6: Commit** `feat(bi-s3a): «الخطط» tab — plan editor, results, help`.

### Task 8: Docs and final checks

**Files:**
- Modify: the spec's status line (S3a BUILT), `docs/architecture/` docs 02, 11 and 12 (the rows S1
  and S2 extended), `apps/tests/security/baselines/role_overblocks.txt`
- Test: everything touched, plus the security modules S2 ran

- [ ] **Step 1: Update the docs.**
- [ ] **Step 2: Run** the BI tests (`apps/tests/test_bi*.py`), `test_cash_view`, `test_help`, the
  new-value registry test and `perf.test_budget_bi` together; then, one at a time,
  `apps.tests.security.test_role_sweep`, `test_branch_canary_sweep` and `test_role_literal_guard`.
  Expected: OK after the new accountant 403 lines are added to the existing BI block of
  `role_overblocks.txt`. Anything else that fails is reported, not baselined.
- [ ] **Step 3: Check migrations.** `makemigrations --check --dry-run` → "No changes detected". Then
  `git fetch origin && git merge origin/main`, resolve conflicts, and add an audit merge migration if
  `main` gained audit migrations after 0057.
- [ ] **Step 4: Commit** `docs(bi-s3a): status + architecture docs`. The push and the PR (whose body
  lists rulings P1–P16 and the owner question in P12) are the controller's, after the final review.
