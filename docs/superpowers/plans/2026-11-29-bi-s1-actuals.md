# Owner BI — Stage 1 (Actuals) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One monthly income-statement series per branch from 2020-01 to today, tied to the accountant's
official yearly statements (income statement + balance sheet), visible only to the named owners and the
accountant at `/bi`.

**Architecture:** New Django app `apps/bi`. It reads two existing sources (the finance sync's
`FinancialSnapshot` for 2020–2025 back-filled from SOFTECH, and the Finance GL `branch_pl` from 2026) plus
two accountant inputs (official yearly figures and "top-ups" for costs SOFTECH lacks). It stores the
result in one derived table `ActualMonth` that every later stage reads. A reconciliation per year × line
shows system vs official. One React page `/bi` with tabs.

**Tech Stack:** Django 4.2 + DRF, PostgreSQL, openpyxl (already installed), React 18 + TanStack Query +
Tailwind, existing `core/permissions.matrix_permission`, `apps.audit.models.AuditLog`.

**Spec:** `docs/superpowers/specs/2026-11-29-business-intelligence-base-design.md` (§6 is this stage).

**Deferred from spec §6 to later stages (on purpose):** the `invoices` and `average basket` drivers (they
come from the sales mirror, not the snapshot; S3 adds them with the plan engine); opening balances for a
base month that isn't a year end and the bank-pack lock (S3/S4, which own plans and the pack); the CPI
"real terms" toggle (S3).

## Global Constraints

- SOFTECH: read only, and only through the existing finance sync (`FinanceSyncEngine`); no new SOFTECH SQL; nothing written.
- Money is `Decimal` (2 dp, `ROUND_HALF_UP`) end to end; no floats; no AI anywhere in this stage.
- Every write (official figure, top-up, branch-history edit, reconciliation note, grant, rebuild) writes an `AuditLog` row: who / what / when / why / before-after.
- Access = both locks: RBAC module `bi` (granted to roles `admin` and `accountant`, all actions) **and** an active `BiAccess` row for the user. Either missing → 403, exports included.
- Company-level data: no branch scoping (reason comment like finance ruling R7 / decision B-1).
- Arabic-first UI, RTL; in-app help in Arabic + English for every tab (`apps/help/content/bi.py`, `useHelpTab(tab)`).
- Every list/report endpoint has a perf budget row + test; every export is registered in `apps/tests/new_value_registry.py` and goes through `core/export_safety.py`.
- No new `# nosec` / `# noqa` without a written reason.
- Work in the worktree `.claude/worktrees/bi-base-design` (branch `claude/bi-base-design`); never switch branches in the root folder. Ask the coordinator session before running local test suites; run security sweeps serially, never `--parallel`.
- Line codes reuse the GL's keys from `apps/finance/gl/statements.py` (`net_sales`, `cost_of_sales`, `gross_profit`, `other_revenue`, `capital_gains`, `general_expenses`, `selling_expenses`, `depreciation`, `operating_expenses`, `financing_expenses`, `net_profit`) plus `interest_income` and `income_tax`.
- Balance-sheet line codes: `cash`, `inventory`, `receivables`, `other_current_assets`, `fixed_assets_net`, `other_assets`, `payables`, `short_term_debt`, `long_term_debt`, `other_liabilities`, `equity`.
- A balance sheet "balances" when |assets − (liabilities + equity)| ≤ 1.00 EGP.

## Review Focus

1. **A year SOFTECH no longer holds** (back-fill returns no rows, e.g. 2020): reconciliation shows official only with system = "—" (not 0), and the official view spreads the year evenly over 12 months (sales share is undefined). Test in Task 6.
2. **Zero or negative total sales in a month** when allocating a top-up by sales share: fall back to equal shares across live branches that month; never divide by zero. Test in Task 4.
3. **Running the back-fill or a rebuild twice:** identical `ActualMonth` rows (same count, same sums). Tests in Tasks 3 and 4.
4. **Both an H1 2024 and a full-year 2024 official figure exist:** the full year wins for reconciliation and the official view; H1 stays visible as reference. Test in Task 6.
5. **Admin without a `BiAccess` row, or a revoked grant:** 403 on every `/api/bi/` endpoint including the Excel template and export, effective on the next request. Test in Task 1.

---

## File map

| File | Responsibility |
|---|---|
| `apps/bi/models.py` | `BiAccess`, `BiLine`, `OfficialFigure`, `TopUp`, `BranchHistory`, `BackfillMonth`, `ActualMonth`, `ReconNote` |
| `apps/bi/access.py` | the two-lock check (`can_open`, `BiAccessPermission`) |
| `apps/bi/backfill.py` | month-by-month SOFTECH back-fill around `FinanceSyncEngine` |
| `apps/bi/allocation.py` | spreading a top-up to branches/months |
| `apps/bi/actuals.py` | building `ActualMonth` for one month |
| `apps/bi/official.py` | official figures: template, upload, workbook import, balance check |
| `apps/bi/recon.py` | reconciliation + the official view |
| `apps/bi/views.py`, `serializers.py`, `urls.py` | `/api/bi/` |
| `apps/bi/management/commands/bi_backfill.py`, `bi_rebuild.py`, `bi_grant.py`, `bi_import_workbook.py` | commands |
| `apps/finance/engine/sync_engine.py` | one opt-in flag (Task 3) |
| `frontend/src/pages/BiPage.jsx` + `frontend/src/components/bi/*.jsx` | the `/bi` screen |
| `apps/help/content/bi.py` | help AR + EN |
| `apps/tests/test_bi_*.py`, `apps/tests/perf/test_budget_bi.py` | tests |

---

### Task 1: App, access (two locks), RBAC module

**Files:**
- Create: `apps/bi/__init__.py`, `apps.py`, `models.py` (only `BiAccess` in this task), `access.py`, `urls.py`, `views.py` (only `access` + `grants`), `management/commands/bi_grant.py`, migration `0001`
- Modify: `config/settings.py` (INSTALLED_APPS, after `apps.pic_analytics`), `config/urls.py` (`path('api/bi/', include('apps.bi.urls'))`), `apps/users/models.py` (`MODULE_CHOICES` += `('bi', 'ذكاء الأعمال للملاك')`), new migration `apps/users/migrations/0066_bi_module.py` (pattern of `0059_marketplace_module.py`: AlterField choices + RunPython get_or_create rows; GRANTS `admin` and `accountant` = all 8 actions, every other role denied), `apps/users/management/commands/seed_permissions.py` (same grants), `core/middleware/module_access.py` (`MODULE_BY_PREFIX['bi'] = 'bi'`), `docs/security/PERMISSION_MATRIX.md` (regenerate), `apps/tests/security/canary.py` (planter can build the bi models)
- Test: `apps/tests/test_bi_access.py`

**Interfaces:**
- Produces: `BiAccess(staff FK StaffProfile, note, granted_by, granted_at, revoked_by, revoked_at)` with partial unique constraint on active `staff` (copy `PicAnalyticsAccess`); `access.can_open(user) -> bool`; `access.BiAccessPermission` (DRF permission: an active grant for `request.user`'s `StaffProfile`; the role lock is `matrix_permission('bi')`, which uses `core.permissions.matrix_allows(profile, 'bi', …)`); `access.grant(staff, by, note='') -> BiAccess`, `access.revoke(staff, by) -> None` (both audited); views use `permission_classes = [IsAuthenticated, matrix_permission('bi'), BiAccessPermission]`.
- `GET /api/bi/access/` → `{"can_open": bool, "can_manage_grants": bool}` (grant management = active grant holders whose role is `admin`). `GET/POST /api/bi/grants/`, `POST /api/bi/grants/{id}/revoke/`.
- `manage.py bi_grant --username <u> [--revoke] --by <u>`.

- [ ] **Step 1: Write failing tests** `test_admin_without_grant_is_403`, `test_admin_with_grant_200`, `test_accountant_with_grant_200`, `test_pharmacist_with_grant_403` (role lock), `test_revoked_grant_403_next_request`, `test_grant_and_revoke_write_auditlog`, `test_second_active_grant_refused`.
- [ ] **Step 2: Run** `venv/Scripts/python.exe manage.py test apps.tests.test_bi_access` → FAIL (no app).
- [ ] **Step 3: Implement** the files above.
- [ ] **Step 4: Run** the same command → PASS; then `manage.py makemigrations --check --dry-run` → "No changes detected".
- [ ] **Step 5: Commit** `feat(bi): app shell, two-lock access, RBAC module bi`.

### Task 2: Line catalogue and data models

**Files:**
- Modify: `apps/bi/models.py`; migration `0002` (schema) + `0003_seed_lines` (data)
- Test: `apps/tests/test_bi_models.py`

**Interfaces (produces):**
- `BiLine(code unique, kind ∈ {'is','bs','driver'}, label_ar, label_en, order, is_total bool, bs_side ∈ {'asset','liability','equity',''})`. Seeded: the 13 IS codes and 11 BS codes from Global Constraints (labels from the GL `LABELS` where they exist; `interest_income`='فوائد', `income_tax`='ضريبة دخل'), drivers `branch_count`, `sales_per_branch_month`.
- `OfficialFigure(year, period ∈ {'FY','H1'}, line FK, amount Decimal(18,2), source_note, entered_by, updated_at)`; unique `(year, period, line)`.
- `TopUp(year, month null=whole year, line FK (kind 'is'), amount, rule ∈ {'sales_share','hq_only','equal_live','fixed'}, fixed_split JSON {branch_id: amount} for 'fixed', note, entered_by)`.
- `BranchHistory(branch OneToOne, opened YYYY-MM date (1st), closed date null, source ∈ {'derived','manual'})`.
- `BackfillMonth(year, month, status ∈ {'pending','done','no_source','failed'}, rows int, error text, ran_at)`; unique `(year, month)`.
- `ActualMonth(year, month, branch FK null=company-level, line FK, amount, source ∈ {'softech','gl','topup'}, provisional bool, built_at)`; index `(year, month)`; unique `(year, month, branch, line, source)`.
- `ReconNote(year, line FK, explanation, difference_at_note Decimal, entered_by, updated_at)`; unique `(year, line)`.

- [ ] **Step 1: Failing tests** `test_lines_seeded` (24 IS+BS codes + 2 drivers exist, orders unique), `test_official_unique_per_year_period_line`, `test_actualmonth_unique_key`.
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_models` → FAIL.
- [ ] **Step 3: Implement** models + migrations.
- [ ] **Step 4: Run** → PASS; `makemigrations --check` clean.
- [ ] **Step 5: Commit** `feat(bi): line catalogue and actuals data models`.

### Task 3: SOFTECH back-fill (night, resumable) + unknown-branch fix

Today `FinanceSyncEngine._sync_snapshots` resolves each `branchcode` with `_get_branch`; an unknown code
returns `None`, and `_upsert_snapshot(period, branch=None, …)` then **overwrites the company-total row**
with one branch's figures. Back-filling 2020 will hit closed branches the local DB doesn't know.

**Files:**
- Modify: `apps/finance/engine/sync_engine.py`: new kwarg `create_missing_branches: bool = False`; when true, an unknown `branchcode` creates `Branch(softech_branch_id=bid, name=f'فرع {bid}', name_ar=f'فرع {bid}', kind=Branch.KIND_CLOSED, is_active=False)` and logs it; when false, an unknown code is **skipped** (logged), never written to the `branch=None` row (this fixes the overwrite for every caller)
- Create: `apps/bi/backfill.py`, `apps/bi/management/commands/bi_backfill.py`
- Test: `apps/tests/test_bi_backfill.py`, add a case to the existing finance sync tests

**Interfaces:**
- `backfill.run_month(year:int, month:int, *, conn=None) -> BackfillMonth`: runs `FinanceSyncEngine(year, month, skip_coa=True, skip_journal=True, skip_inventory=True, skip_treasury=True, skip_expenses=False, create_missing_branches=True, sybase_conn=conn)`; status `done` with `rows` = per-branch snapshots written, `no_source` when SOFTECH returned 0 rows, `failed` with `core.errors.public_error` text on exception (no secrets).
- `backfill.next_pending(start:date, end:date) -> list[tuple[int,int]]`: months in range not `done`/`no_source`.
- `manage.py bi_backfill --from 2020-01 --to 2025-12 [--max-months 1] [--force-hours]`: refuses outside the window in SystemSetting `bi_backfill_window` (default `"01:00-06:00"`, Cairo local) unless `--force-hours`; processes up to `--max-months` (default 1) pending months on one connection.

- [ ] **Step 1: Failing tests** (engine mocked/patched at `get_monthly_branch_snapshot`): `test_unknown_branch_not_written_to_company_row` (flag off), `test_unknown_branch_created_closed_when_flag_on`, `test_run_month_no_rows_marks_no_source`, `test_run_month_twice_same_snapshots` (idempotent), `test_command_refuses_outside_window`, `test_next_pending_skips_done_and_no_source`.
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_backfill` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS, plus the existing finance sync tests (`manage.py test apps.tests.test_finance`) → PASS.
- [ ] **Step 5: Commit** `feat(bi): night back-fill of finance snapshots; never write an unknown branch over the company row`.

### Task 4: Allocation, branch history, and building `ActualMonth`

**Files:**
- Create: `apps/bi/allocation.py`, `apps/bi/actuals.py`, `apps/bi/management/commands/bi_rebuild.py`
- Test: `apps/tests/test_bi_actuals.py`

**Interfaces:**
- `actuals.live_branches(year, month) -> list[Branch]`: branches whose `BranchHistory` covers the month (opened ≤ month and (closed null or closed ≥ month)), kind not `hq`/`call_center`.
- `actuals.derive_branch_history() -> int`: for each branch with snapshots, sets `opened` = first month with `net_revenue ≠ 0`, `closed` = last such month if it is before the latest done back-fill month and the branch kind is `closed`; skips rows with `source='manual'`. Returns rows changed.
- `allocation.spread(amount:Decimal, rule:str, year:int, month:int, *, sales:dict[int,Decimal], fixed:dict[int,Decimal]|None) -> dict[int|None, Decimal]`: `hq_only` → `{None: amount}`; `sales_share` → by `sales` (falls back to `equal_live` when Σ sales ≤ 0); `equal_live` → equal over `live_branches`; `fixed` → the split as given (must sum to amount, else `ValueError`). Remainder cents go to the largest share (same approach as `gl.statements._allocate`). A whole-year top-up (`month=None`) is first split across months by monthly company sales, falling back to 1/12.
- `actuals.build_month(year:int, month:int) -> dict` (counts per source): in one transaction delete that month's `ActualMonth` rows and write:
  - **GL source** when `year ≥ 2026` and `FinancialPeriod(year, month, period_type='month').status == 'closed'`: one `gl.statements.branch_pl(first, last)` call; per branch column use `after` figures; HQ column → `branch=None`; `provisional=False`.
  - **SOFTECH source** otherwise, from `FinancialSnapshot(period=year/month, branch not null)`: `net_sales=net_revenue`, `cost_of_sales=cogs`, `gross_profit`, `general_expenses=total_expenses`; `provisional = year ≥ 2026`.
  - **Top-ups** for that month (and the month's share of whole-year top-ups) via `allocation.spread`, `source='topup'`.
  - Drivers: `branch_count` = len(live_branches), `sales_per_branch_month` = company net_sales ÷ branch_count (company-level rows, `branch=None`).
- `manage.py bi_rebuild --from YYYY-MM --to YYYY-MM` (default: all months with a source); nightly APScheduler job `bi_rebuild_recent` rebuilds the last 3 months (registered where other finance jobs are registered).

- [ ] **Step 1: Failing tests:** `test_spread_sales_share_sums_exactly`, `test_spread_zero_sales_falls_back_to_equal_live`, `test_spread_fixed_must_sum`, `test_year_topup_spread_by_monthly_sales_then_twelfths`, `test_build_month_uses_softech_before_2026`, `test_build_month_uses_gl_when_closed`, `test_build_month_open_2026_month_is_provisional_softech`, `test_build_month_twice_identical`, `test_derive_history_respects_manual`.
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_actuals` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(bi): build monthly actuals from SOFTECH/GL plus allocated top-ups`.

### Task 5: Official figures: entry, Excel template/upload, workbook import, balance check

**Files:**
- Create: `apps/bi/official.py`, `apps/bi/management/commands/bi_import_workbook.py`, model `ReferencePlan(name unique, source_file, years JSON {year: {line_code: amount}}, assumptions_text, imported_by, imported_at)` (migration `0004`)
- Test: `apps/tests/test_bi_official.py` (fixture: a small xlsx built in the test with openpyxl, same layout as the «نبيل» sheet)

**Interfaces:**
- `official.set_figure(year, period, line_code, amount, *, by, note) -> OfficialFigure` (audited before/after).
- `official.template_xlsx(years:list[int]) -> bytes`: sheet «قائمة الدخل» and sheet «الميزانية», one row per line code (Arabic label + code), one column per year, plus a `source_note` row.
- `official.load_xlsx(file, *, by) -> dict` → `{'saved': n, 'errors': [{'row','col','message'}]}`; all-or-nothing (no partial save when any error).
- `official.balance_status(year) -> {'balanced': bool, 'assets', 'liabilities', 'equity', 'difference', 'missing': [codes]}`.
- `official.import_workbook(path, *, by) -> dict`: reads sheet «نبيل»: row labels map to IS codes (`المبيعات`→`net_sales`, `تكلفة المبيعات`→`cost_of_sales`, `مجمل الربح`→`gross_profit`, `الايرادات`→`other_revenue`, `فوائد`→`interest_income`, `ارباح وخسائر راسمالية`→`capital_gains`, `المصاريف العمومية`→`general_expenses`, `مصاريف البيع والتوزيع`→`selling_expenses`, `الاهلاكات`→`depreciation`, `مصاريف التشغيل`→`operating_expenses`, `المصاريف التمويلية`→`financing_expenses`, `ضريبة دخل`→`income_tax`, `صافى الربح`→`net_profit`); header `2020`–`2023` → `FY`; `النصف الاول 2024` → `2024 H1`; columns marked `*2024`…`*2030` → one `ReferencePlan` "خطة تسهيل 20 مليون (2024)" with `assumptions_text` = "sales +30% (2025), +25% (2026), +20% (2027–2030); cost of sales 75%; overheads = previous ÷ branches × new branches × 1.15 (1.10 from 2029); financing costs typed; tax 22.5%; branches 6→12". Unknown row labels are reported, not guessed. Values from the cached (data_only) workbook.
- `manage.py bi_import_workbook <path> --by <username>`.

- [ ] **Step 1: Failing tests:** `test_template_has_all_lines_and_years`, `test_upload_all_or_nothing_on_bad_number`, `test_balance_status_balanced_within_one_pound`, `test_balance_status_reports_missing_codes`, `test_import_workbook_maps_years_and_h1`, `test_import_workbook_reference_plan_created_once` (re-import updates, no duplicate), `test_import_reports_unknown_label`.
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_official` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(bi): official statements entry, Excel template, workbook import`.

### Task 6: Reconciliation and the official view

**Files:**
- Create: `apps/bi/recon.py`
- Test: `apps/tests/test_bi_recon.py`

**Interfaces:**
- `recon.year_rows(year) -> list[dict]`: per IS line: `system` (Σ `ActualMonth` that year, or `None` when every month of the year is `no_source`/absent), `official` (FY if present, else `None`; H1 returned as `official_h1` reference), `difference = official − system` (None when either is None), `note` (ReconNote text), `note_stale` = note exists and |difference − difference_at_note| > 1.00.
- `recon.official_month(year, month, *, branch=None) -> dict[line_code, Decimal]`: system figures for the month plus a separate `reconciliation` entry per line = that line's year difference × (month company net_sales ÷ year company net_sales); when year net_sales is 0 or system is None → difference ÷ 12. Never merged into the line itself. With `branch` given, the branch's share of the month's reconciliation follows its share of that month's sales.
- `recon.set_note(year, line_code, text, *, by) -> ReconNote` (stores `difference_at_note`; audited).

- [ ] **Step 1: Failing tests:** `test_difference_official_minus_system`, `test_no_source_year_system_none_and_twelfths`, `test_fy_beats_h1`, `test_official_month_sums_to_official_year`, `test_note_goes_stale_when_difference_moves`.
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_recon` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat(bi): reconciliation to official statements and official monthly view`.

### Task 7: The API

**Files:**
- Modify: `apps/bi/views.py`, `serializers.py`, `urls.py`
- Create: `apps/tests/test_bi_api.py`, `apps/tests/perf/test_budget_bi.py`; Modify `apps/tests/perf/budgets.py` (rows), `apps/tests/new_value_registry.py` (exports)

**Endpoints** (all behind the three permission classes from Task 1; writes audited via the service functions):
- `GET/POST lines/`, `PATCH lines/{id}/` (the accountant adds or relabels a line; codes are immutable once figures use them) · `GET actuals/?year=&view=system|official&branch=` → `{months: [1..12], lines: [{code, label, values: [12], total}], reconciliation: [...] (official view only), provisional_months: [...]}`
- `GET actuals/export/?year=&view=` → xlsx via `core/export_safety.py`
- `GET/PUT official/?year=` (PUT body `{period, figures: {code: amount}, note}`) · `GET official/template/?years=2020,2021` · `POST official/upload/` · `GET official/balance/?year=`
- `GET/POST topups/`, `PATCH/DELETE topups/{id}/` (any change triggers `actuals.build_month` for affected months)
- `GET branch-history/`, `PATCH branch-history/{id}/` (sets `source='manual'`, rebuilds affected months)
- `GET recon/?year=` · `PUT recon/{year}/{line_code}/note/`
- `GET backfill/` (BackfillMonth list + counts by status)
- `GET reference-plans/`

- [ ] **Step 1: Failing tests:** one happy-path test per endpoint, `test_topup_change_rebuilds_month`, `test_upload_errors_return_400_with_rows`, `test_export_403_without_grant`; perf: `assert_budget` for `bi/actuals`, `bi/topups`, `bi/recon`, `bi/backfill` (query count flat as rows grow).
- [ ] **Step 2: Run** `manage.py test apps.tests.test_bi_api apps.tests.perf.test_budget_bi` → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** → PASS; `manage.py test apps.tests.security` (serially) → no new route unclassified, sweep green.
- [ ] **Step 5: Commit** `feat(bi): /api/bi endpoints with budgets and export registration`.

### Task 8: The `/bi` screen and help

**Files:**
- Create: `frontend/src/pages/BiPage.jsx`, `frontend/src/components/bi/ActualsTab.jsx`, `OfficialTab.jsx`, `TopUpsTab.jsx`, `ReconTab.jsx`, `BranchesTab.jsx`, `AccessTab.jsx`, `apps/help/content/bi.py`
- Modify: `frontend/src/App.jsx` (lazy route `bi`), `frontend/src/components/navGroups.js` (one entry «ذكاء الأعمال», shown only when `GET /api/bi/access/` says `can_open`), `frontend/src/api/client.js` (`biApi`)

**Tabs** (`?tab=`): `actuals` «الفعلي» (year picker, System/Official toggle, branch filter, 12-month grid, provisional months marked «مبدئي», export button) · `official` «القوائم الرسمية» (year × lines grid for income statement and balance sheet, inline edit, template download/upload, balance badge per year) · `topups` «مصروفات خارج سوفتيك» (inline table, rule picker) · `recon` «المطابقة» (year rows, difference, note inline, stale notes highlighted) · `branches` «الفروع» (open/close months, editable) · `access` «الصلاحيات» (visible only when `can_manage_grants`). No modals; inline edits; `useHelpTab(tab)`.

- [ ] **Step 1: Write help** `apps/help/content/bi.py` (route `/bi`, a section per tab, AR + EN, `updated='2026-11-29'`), then run `manage.py test apps.tests.test_help` → PASS (fails before the route has help).
- [ ] **Step 2: Implement** page, tabs, route, nav, client.
- [ ] **Step 3: Run** `cd frontend && npm run lint && npm run build` → no errors.
- [ ] **Step 4: Verify in the browser preview:** as a granted admin, every tab loads with seed data; as an ungranted admin, the nav entry is hidden and `/bi` shows the no-access message.
- [ ] **Step 5: Commit** `feat(bi): /bi screen (actuals, official, top-ups, reconciliation, branches, access) + help`.

### Task 9: Docs and final checks

**Files:** `docs/architecture/11_ERP_INDEX.md` (design row, module, API, screen rows), `docs/architecture/02_MODULE_REGISTRY.md` (bi section), `docs/architecture/12_PROJECT_CONTEXT_SUMMARY.md` (module table row), spec status line → "S1 BUILT".

- [ ] **Step 1:** Update the docs.
- [ ] **Step 2:** With the coordinator's go-ahead, run `manage.py test apps.tests.test_bi_access apps.tests.test_bi_models apps.tests.test_bi_backfill apps.tests.test_bi_actuals apps.tests.test_bi_official apps.tests.test_bi_recon apps.tests.test_bi_api apps.tests.test_help apps.tests.test_finance` → all PASS; then the security sweeps serially → green.
- [ ] **Step 3: Commit** `docs(bi): index, registry and summary for S1`; push the branch and open the PR (CI is the gate).

## Rollout (after merge, owner steps)
1. `bi_grant` for Bassem, Admin, Dr Fady, Magy; an owner grants the accountant from the «الصلاحيات» tab.
2. `bi_import_workbook` on the owners' file (2020–2023, H1 2024, reference plan).
3. The accountant enters official 2024–2025 income statements and 2020–2025 balance sheets (template upload).
4. Schedule `bi_backfill --max-months 1` nightly inside the window on the office server until 2020-01…2025-12 are done/no_source; then `bi_rebuild`.
