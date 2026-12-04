# «في ملفات الشراء» flag on /supply exports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every item-level /supply Excel export shows whether the item is requested on a pivot or Croston order file downloaded in the last N days.

**Architecture:**
- Croston downloads are recorded in the existing `PivotSheetSnapshot` table, with a new `sheet` field.
- One helper module, `apps/purchasing/order_file_flag.py`, looks the codes up in one query and returns the two cell values.
- Each export calls it while building rows.

**Tech Stack:** Django, openpyxl, PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-04-order-file-flag-design.md`

## Global Constraints

- Headers exact: «في ملفات الشراء (آخر N يوم)», with N = the setting's current value, and «تاريخ آخر ملف».
- Values exact:
  - «مطلوب — بيفوت DD/MM (qty)»
  - «مطلوب — كروستون DD/MM (qty)»
  - «غير موجود — يحتاج طلب منفصل»
- qty is written as an integer when whole, else 1 decimal. The date column is a real date cell (`DD/MM/YYYY` format), empty when not found.
- Setting: `SystemSetting` key `order_file_flag_days`, default 7, minimum 1. Read through `apps.config.models.SystemSetting.get`, the same pattern as `apps/procurement/receipt_check.py:35`.
- `PivotSheetSnapshot.sheet`: `CharField(max_length=10, choices=[('pivot','بيفوت'),('croston','كروستون')], default='pivot', db_default='pivot', db_index=True)`.
- The receipt check (`apps/procurement/receipt_check.py` `_sheets` and every other `PivotSheetSnapshot` query there) filters `sheet='pivot'`. Its behaviour is unchanged.
- Placement:
  - row-built sheets: right after the code + name columns;
  - formula-driven workbooks (`isr_fulfillment.build_workbook`): appended after the last column of «تجميعي» only, so no formula's column letters change.
  - Existing freeze panes, auto-filters and the «بيانات الصنف» block stay where they are, or move with their columns consistently.
- Notes line, exact, on each export's «الشرح» / notes sheet: «في ملفات الشراء: هل الصنف مطلوب (فرق موجب) في ملف بيفوت أو كروستون نُزِّل خلال آخر N يوم — لمنع تكرار الطلب. «غير موجود» = يحتاج طلب منفصل.» If an export has no notes sheet, the same text goes in a cell comment on the header.
- The flag never changes any other number in any export. No SOFTECH access.
- Tests one module at a time, never `--parallel`. No test runs 01:45–03:00 Cairo.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **The same item on a pivot 5 days ago and a Croston file 2 days ago.** Expected: the newest (Croston) wins. Test in Task 1: `test_newest_file_wins`.
2. **A snapshot exactly at the edge of the window** (N days ago, local date). Expected: inside the window, counted by local date like the receipt check. Test in Task 1: `test_window_edge_inclusive`.
3. **An export with thousands of items.** Expected: one lookup query, not one per item. Test in Task 1: `test_one_query_for_many_codes` (`assertNumQueries(2)`: the setting plus the snapshots).
4. **The receipt check after Croston snapshots exist.** Expected: unchanged flags. Test in Task 1: `test_receipt_check_ignores_croston`.
5. **The ISR fulfilment workbook after the new columns.** Expected: every existing «تجميعي» formula still points at the same columns. Test in Task 4: `test_compiled_formulas_unchanged_by_flag`, comparing formula strings from a run with the flag stubbed out against the real run.

---

### Task 1: Record Croston sheets + lookup helper

**Files:**
- Modify: `apps/purchasing/models.py` (`PivotSheetSnapshot.sheet`)
- Create: `apps/purchasing/migrations/<next>_pivotsheetsnapshot_sheet.py`
- Modify: `apps/purchasing/pivot_sheets.py` (`record_snapshot(..., sheet='pivot')`: same-day dedup also filters `sheet`)
- Modify: `apps/purchasing/views.py` `advanced_pivot_export` (~2717): after the response is built, `record_snapshot([{item_code, total_gap: total_boxes, supplier_code}], sheet='croston', staff=…, run=run, params=request.GET, file_name=…)` inside `try/except` with `logger.exception`.
- Modify: `apps/procurement/receipt_check.py` (filter `sheet='pivot'`)
- Create: `apps/purchasing/order_file_flag.py`
- Test: `apps/tests/test_order_file_flag.py`

**Interfaces:**
- Produces:
  - `flag_days() -> int`.
  - `lookup(codes: Iterable[str], *, days: int | None = None) -> dict[str, dict]`: `{code: {'sheet': 'pivot'|'croston', 'date': date, 'qty': float}}` for the codes found.
  - `headers(days: int | None = None) -> list[str]`: the two headers.
  - `cells(entry: dict | None) -> list`: `[text, date|None]`.
  - `NOTE(days) -> str`: the notes line.
  - `class OrderFlags`: built once per export, `OrderFlags(codes)` → `.headers`, `.cells(code)`, `.note`, which wraps the four functions above.

- [ ] **Step 1: Write the failing tests** (`TestCase`), creating snapshots directly:
  - `test_pivot_within_window_flagged`: pivot 3 days ago with CAT 40 gives `cells == ['مطلوب — بيفوت DD/MM (40)', date]`.
  - `test_outside_window_not_flagged`: 9 days ago, days 7, gives `['غير موجود — يحتاج طلب منفصل', None]`.
  - `test_croston_counts`: croston 1 day ago with 25 gives «مطلوب — كروستون … (25)».
  - `test_newest_file_wins`
  - `test_window_edge_inclusive`
  - `test_one_query_for_many_codes`
  - `test_setting_changes_window_and_header`: `SystemSetting order_file_flag_days=3` gives the header «في ملفات الشراء (آخر 3 يوم)» and a 5-day-old file not counted.
  - `test_advanced_pivot_export_records_croston`: GET the export with a seeded run (follow the existing advanced-export tests' fixtures) → one snapshot with `sheet='croston'` whose lines hold the bought items. A second same-day identical download stores nothing.
  - `test_receipt_check_ignores_croston`
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_order_file_flag -v 2`. Expected: FAIL.
- [ ] **Step 3: Implement.** The lookup is one query over the window, newest first, scanning `lines` in Python; the first hit per code wins.
- [ ] **Step 4: Run** the module, then `apps.tests.test_receipt_check` (or the module that tests `receipt_check`; find it with Grep on `receipt_check` under `apps/tests`), and `python manage.py makemigrations --check --dry-run`. Expected: PASS / "No changes detected".
- [ ] **Step 5: Commit** `feat(purchasing): record Croston order sheets + order-file lookup`.

### Task 2: Purchasing-side /supply exports

**Files:**
- Modify: `apps/purchasing/supply_exports.py`: `distribution_excel`, `distribution_plan_excel`, `transfer_pairs_excel` (the `_notes` sheet gets the note).
- Modify: `apps/purchasing/rate_writer_views.py` `push_export`.
- Test: `apps/tests/test_order_file_flag_exports.py` (class `PurchasingExportsTests`)

**Interfaces:** Consumes `OrderFlags` (Task 1).

- [ ] **Step 1: Write the failing tests.** One per export: seed a pivot snapshot holding one exported item, build the file through its view or function, open it with openpyxl, and assert:
  - the two headers sit right after the name column;
  - the flagged item's row reads «مطلوب — بيفوت …»;
  - an unflagged item reads «غير موجود — يحتاج طلب منفصل»;
  - the notes sheet holds the note.
  - Names: `test_distribution_excel_flag`, `test_distribution_plan_excel_flag`, `test_transfer_pairs_excel_flag`, `test_rate_push_export_flag`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Build `OrderFlags(codes)` once per file, before the rows.
- [ ] **Step 4: Run** this module, then the existing tests of these exports (Grep `distribution_excel|transfer_pairs_excel|push_export` under `apps/tests`), one module at a time. Expected: PASS. Fix any existing test that asserted fixed column positions by updating the expected positions only.
- [ ] **Step 5: Commit** `feat(supply): order-file flag on distribution, transfer-pairs and rates exports`.

### Task 3: apps/supply exports

**Files:**
- Modify:
  - `apps/supply/views.py`: availability `export` (~343), cases `export` (~616), `supplier_code_report` xlsx (~936, only if its rows are items; otherwise leave it and note why in the report), `purchase_prices` xlsx (~979), `supplier_comparison` xlsx (~1016), and the `OrderListViewSet` excel action;
  - `apps/supply/dearer_views.py` `bought_dearer_export`;
  - `apps/supply/missing_bonus_views.py` `missing_bonus_export`;
  - `apps/supply/out_here_views.py` `out_here_export`.
- Test: `apps/tests/test_order_file_flag_exports.py` (class `SupplyExportsTests`)

**Interfaces:** Consumes `OrderFlags` (Task 1).

- [ ] **Step 1: Write the failing tests:** one per export, with the same four assertions as Task 2, named `test_<export>_flag`. Reuse each export's existing test fixtures (Grep the export function name under `apps/tests`).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** CSV exports (if any) get the two columns too, with the date as `DD/MM/YYYY` text.
- [ ] **Step 4: Run** this module, then each touched export's existing test module, serially, plus `apps.tests.perf` budget tests that cover these endpoints (Grep `budgets.py` for their paths). Expected: PASS, with query counts still flat. A budget ceiling may rise by exactly 2 (setting + lookup); write the reason in the commit message.
- [ ] **Step 5: Commit** `feat(supply): order-file flag on supply exports`.

### Task 4: ISR fulfilment workbook + help

**Files:**
- Modify: `apps/purchasing/isr_fulfillment.py` `_compiled_sheet`: two columns after the last column, header row styled like its neighbours, no formulas. Also the notes sheet (`_summary_sheet` notes or the existing notes block).
- Modify: `apps/help/content/purchasing.py`: the `purchasing.supply` entry gets one AR + EN paragraph («في ملفات الشراء» on every export, the N-day setting, the Croston limit for the first N days). Bump `updated`.
- Test: `apps/tests/test_order_file_flag_exports.py` (class `IsrWorkbookFlagTests`)

**Interfaces:** Consumes `OrderFlags` (Task 1).

- [ ] **Step 1: Write the failing tests:**
  - `test_compiled_sheet_has_flag_columns`: the «تجميعي» headers end with the two headers, and the CAT row is flagged, using `_cataflam_snap()` from `apps/tests/test_isr_fulfillment.py` plus a pivot snapshot with CAT.
  - `test_compiled_formulas_unchanged_by_flag`: per Review Focus 5.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** this module, `apps.tests.test_isr_fulfillment` and `apps.tests.test_help`, serially. Expected: PASS.
- [ ] **Step 5: Commit** `feat(isr): order-file flag on «تجميعي» + help`.
