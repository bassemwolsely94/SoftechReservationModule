# Table UX Wave 2b — selection on the SOFTECH, ledger, ETA and money screens

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The screens whose bulk actions write to SOFTECH, the ledger, ETA or claim money tick and act the
same way as the 17 wave-2a screens. On top of that, a ticked row you can no longer see can never be sent,
and an empty selection can never mean "everything".

**Architecture:**
- The same shared pieces as wave 2a, unchanged: `useRowSelection`, `SelectAllBox`, `SelectionBar`,
  `settleBulk`/`countsToResult`, `useActedRows` and `runEach`.
- One server task first: two endpoints that today read an empty or missing id list as "all" are changed
  to refuse it unless the call says `all: true`.
- Then five screen batches.
- No new endpoints, no migrations, and no change to what any writer writes.

**Tech Stack:** React + @tanstack/react-query, vitest + Testing Library, Django/DRF tests, and the Python
unittest guard.

**Spec:** `docs/superpowers/specs/2026-12-17-table-ux-design.md`, behaviours 1–4 and the §8 design call
"Selection scope". Wave 2a's plan is `docs/superpowers/plans/2026-12-18-table-ux-wave2.md`; its
"Each screen conversion does the same steps" list applies here unchanged unless a task says otherwise.

**Inventory:** the per-screen facts (file:line, endpoints, response shapes, confirms, risks) are in
`.superpowers/sdd/2026-12-18-table-ux-wave2b/inventory.md`. Copy it there from the scratchpad at setup.

## Owner decisions (2026-12-18)

1. **Empty never means all.** The server refuses an empty selection. The existing "all" buttons send an
   explicit `all: true`. This changes only what can trigger a write, not what gets written.
2. **No «تحديد الكل (N)» on write screens.** They offer «تحديد الظاهر» only. Reconciliation's and
   replication audit's existing scope buttons stay as they are. Server "all matching" goes to a later
   wave, on own-data screens (notifications, stock audit, demand, reservations).
3. **A filter change clears ticks** on every write screen, with the wave-2a note. Nothing hidden can be
   sent.

## Design calls (the owner may overrule at plan approval)

- **Order of ids sent.** Two writers number things in the order the ids arrive: GL approve assigns entry
  numbers, and invoice push-batch gets SOFTECH docnumbers. They will receive ids in a fixed order, not in
  tick order:
  - journal: by `entry_date`, then `id`;
  - invoices: by the invoice's date, then `id`.

  ETA codes send and reconciliation write already sort on the server; they are left alone.
- **Out of scope, with a reason line in the code:**
  - PeriodClose cutover import. Unticked groups are parked, so a reset would change the import. It is
    also a one-off tool.
  - The insurance ResyncModal approve list, NameReview (each row carries a chosen name), the reprice
    `bSel` (it feeds a preview; the write is plan-based with a typed count), and the discrepancy
    price/category option boxes.
- **Reconciliation candidates keep their own cross-page selection.** Their ticks are meant to survive
  page changes, and the bar's counts come from row snapshots. The shared hook prunes to loaded rows and
  would drop the other pages' ticks. They get the shared bar's look and the server guard, not the hook.
- **IncentivesPage suggestions** is converted here even though it writes only rule items. It is a
  50-row list and a cheap way to clear its baseline line.

## Global Constraints

- **Writers unchanged.** No change to:
  - any SOFTECH writer, ledger, ETA or claim-total function;
  - any writer flag or its default (`PRICING_SOFTECH_WRITE_ENABLED`, `INVOICE_WRITER_ENABLED`,
    `REPLICATION_REPAIR_ENABLED`, `AP_RECONCILE_WRITER_ENABLED`, `TAX_ETA_CODING_ENABLED`,
    `TAX_ETA_CODING_PRODUCTION_ENABLED`);
  - `apps/tests/security/softech_write_manifest.py`.

  The only server edits are Task 1's two guards.
- **Confirms kept exactly.** Every existing confirm stays as it is, moved into the bar where the buttons
  move:
  - the invoice typed count and warnings reason;
  - the ETA typed counts and `sendBlock` reasons;
  - the reconciliation double-click for write and reverse;
  - `confirmInline` texts;
  - the insurance reason ask;
  - the reprice plan flow.

  A typed count is checked against `selection.count`, the pruned count.
- **What is sent.** A bulk call sends `[...sel.selected]` (pruned to loaded, selectable rows) or a list
  built from it. It never sends a raw Set or array kept outside the hook.
- **No hidden rows.** `resetKey` contains every server filter and query param of the list, plus the scan
  or claim id where there is one. Client-side search and sort use `visibleRows`, so ticks hidden by a
  client search are also dropped from what is sent: `rows = visible rows` on write screens. This is
  unlike wave 2a's availability and insurance claims lists.
- **Copy:** the wave-2a strings exactly (`{count} محدد من {total}`, `إلغاء التحديد`,
  `تحديد الظاهر ({n})`, `تم إلغاء التحديد بعد تغيير الفلتر`). New strings are listed in the task that
  uses them.
- **After an action:**
  - per-row results go through `settleBulk`;
  - counts-only results go through `countsToResult`, or through a refetch where a task says so;
  - failed rows stay ticked with the reason under the row;
  - nothing resets scroll.
- **Untouched:** `pages/mobile/*`, POSOrderPage, and every out-of-scope flow named above.
- **Help:**
  - each converted screen or tab's help (AR + EN) gains the selection tip and its `updated` date becomes
    the day of the change;
  - mention Space and Shift+↑/↓ only where the grid really wires `useGridKeyboard` with `sel.kbProps`;
  - remove or fix any open_hint that points at a moved bar;
  - `apps.tests.test_help` must pass.
- **Tests:**
  - TDD;
  - one vitest per converted list (header box, one failed-row-stays-ticked case, one filter-change case);
  - Django tests for Task 1;
  - backend runs only in a slot from the coordinator session: serial, `TEST_DB_NAME=test_table_ux_2b
    --keepdb`, never between 01:45 and 03:00 Cairo. If access tests fail on a kept DB, re-run them on a
    fresh `TEST_DB_NAME` before blaming the branch.
- **Git:**
  - branch `claude/table-ux-wave2b`;
  - explicit pathspecs only; never `git add -A`, `-a` or stash;
  - commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **An empty selection after pruning.** All ticked rows vanish or turn non-selectable on refetch, and
   the user presses the bulk button. The button is disabled, and if a call is made anyway the server
   refuses it. Test this in T1 (server) and in one screen per batch (FE).
2. **A typed count and a hidden or pruned tick.** The typed number must equal what is sent. Test this on
   InvoicePage and CodesTab Requests.
3. **Order-dependent numbering.** Journal approve and invoice push send ids in the design-call order
   whatever order they were ticked in. Test this in T2 and T3.
4. **Per-row results keyed by another id.** Discount alignment returns `softech_id` and replication
   returns `item_softech_id`; both map back to the ticked row keys, and an unmapped result counts as
   failed, never as done. Test this in T3.
5. **ETA stop-on-uncertain.** After a codes send that stopped part-way, rows still `prepared` stay
   ticked, and rows `submitted` untick and fade. Test this in T4.

---

### Task 1: Server — an empty selection never means "all"

**Files:**
- `apps/finance/recon_views.py` (`bulk_write_softech`, ~:762)
- `apps/insurance/views.py` (`apply_current_master`, ~:2580)
- tests next to each app's existing tests for these views
- the FE callers of the "all" paths: ReconciliationPage «كتابة كل المعتمد», InsuranceClaimDetail
  discrepancy «تطبيق على الكل», and `frontend/src/api/client.js` only where the payload gains `all: true`

**Rules:**
- **`bulk_write_softech`:**
  - if `candidate_ids` is in the body and resolves to an empty list (including when every value fails
    `isdigit`), return 400 `{'detail': 'لا توجد صفوف محددة للكتابة'}` before any SOFTECH connection;
  - if `candidate_ids` is absent, the body must carry `all: true`, else 400 with the same detail;
  - `all: true` keeps today's filter-scope behaviour exactly.
- **`apply_current_master`:**
  - if `line_ids` is present and empty, it is refused, as today;
  - if `line_ids` is absent, the body must carry `all: true`, else 400
    `{'error': 'حدّد البنود أو اختر الكل'}`.
- **FE:** the two "all" buttons send `all: true`. Nothing else in their flow changes.

**Steps:**
- [ ] **Tests (RED):**
  - recon:
    - empty `candidate_ids` → 400, and no `get_sybase_connection` call (mock it and assert not called);
    - non-digit-only ids → 400;
    - no ids and no `all` → 400;
    - `all: true` → the existing path (writer mocked);
  - insurance:
    - no `line_ids` and no `all` → 400;
    - `all: true` → applies to all changed lines, as today.
- [ ] Before changing anything, list every caller of the two endpoints: grep
      `frontend/src` for `bulkWrite(` / `bulk-write-softech` / `applyCurrentMaster(`, plus e2e specs and
      `apps/` (management commands, tests). Every caller that relies on a missing id list gets
      `all: true`. Record the list in the task report.
- [ ] Implement both guards. Add `all: true` to those callers. Update the FE tests that assert those
      payloads.
- [ ] Run the two test modules in the coordinator's slot, plus the FE tests.
- [ ] Commit `fix(safety): empty selection never means all (recon SOFTECH write, claim master apply)`.

### Task 2: Ledger — JournalPage, ExceptionsTab

- **`finance/gl/JournalPage.jsx`:**
  - selection setup: `rows` = loaded drafts as sorted, `isSelectable` = draft and `perms.approve`,
    `resetKey` = JSON of `apiParams`;
  - kb: spread `sel.kbProps`;
  - send: sort ids by (`entry_date`, `id`) before `entriesApprove`;
  - results: `results[]` → `settleBulk` with `doneResult` `'approved'`, the number shown on the faded
    row, and refused rows ticked with `detail`. Keep the «اعتُمد n · رُفض m» line;
  - the 500 cap: the bar disables the button above 500 with «الحد ٥٠٠ في المرة».
- **`finance/gl/ExceptionsTab.jsx`:**
  - selection setup: `rows` = loaded exceptions, `isSelectable` = not `mixed_manual_entry`,
    `resetKey` = JSON of `params`;
  - window line: the bar shows what will really be redrafted, as
    «إعادة ترحيل الفترة {from} → {to} · {types}». It is computed from the ticked rows' `doc_date` and
    `source_type`, with the hint «كل مستندات الفترة دي هتتعاد، مش المحدد بس»;
  - after the job starts: untick all and mark nothing (it is a job); the resolved rows vanish on refetch.
- **PeriodClosePage:** its baseline reason becomes
  `# reason: not plain row selection — unticked mixed groups are parked (inverse); one-off cutover import`.
- **Tests:**
  - journal sends sorted ids even when ticked in reverse order;
  - refused rows stay ticked;
  - a filter change clears;
  - exceptions shows the window line and untick-all after start.
- **Help:** `finance.gl_journal`, which covers both tabs.
- [ ] RED → convert → vitest/lint/build → guard → commit `feat(ux): selection wave 2b — ledger`.

### Task 3: SOFTECH writers — DiscountAlignment, InvoicePage, ReplicationAudit

- **`DiscountAlignmentPage.jsx`:**
  - selection setup: `rows` = visible rows, `resetKey` = `search|flag|only_misaligned|include_inactive`;
  - send: both actions send from `sel.selected`; «تطبيق على SOFTECH» stops using `[...sel]`;
  - results: map `results[].softech_id` → `item_id` through the loaded rows. Unmapped or `ok:false` →
    failed with `error`. `unchanged:true` counts as done, with result 'unchanged';
  - the 1000 cap: above 1000 ticked, the button is disabled with «الحد ١٠٠٠ صنف في المرة».
- **`InvoicePage.jsx`** (a card list):
  - selection setup: `boxProps` on each card's checkbox, `isSelectable` = PUSHABLE status, `resetKey` =
    `branch|status|attention`;
  - header box: add a `SelectAllBox` in the list header;
  - typed count: compared with `sel.count`;
  - send: ids sorted by (invoice date, id);
  - results: `results[]` → `settleBulk` (done = `ok`, detail = `error || detail`). The result modal
    stays.
- **`pricing/ReplicationAuditPanel.jsx`:**
  - selection setup: `resetKey` = `activeScan|status|source_channel`, `isSelectable` = not repaired;
  - the bar reads «{n} فجوة · {m} صنف (الإصلاح بيتعمل للصنف في كل الفروع)»;
  - results: map the `detail` keys (item_softech_id) to the ticked gaps. A gap counts as done when its
    item's result is ok, else failed with its message. The counts toast stays;
  - the all-gaps button: label «إعادة مزامنة كل فجوات الفحص ({n})», where n = unrepaired gaps in the
    scan, not the filtered count. It gains a `confirmInline` naming n, because today it has none. Its
    payload is unchanged.
- **Tests:**
  - the alignment softech_id mapping, including an unmapped result;
  - the invoice typed count = pruned count after a filter change, and the sorted ids;
  - replication: two gaps of one item, a mixed result.
- **Help:** `pricing.alignment`, `invoices.main`, `pricing.approvals`.
- [ ] RED → convert → checks → commit `feat(ux): selection wave 2b — SOFTECH writers`.

### Task 4: ETA and tax — CodesTab, ProductionRequestsPanel, QueueTab

- **`taxinvoicing/ui.jsx` `Grid`:** accept optional `onToggle` / `onSelectAll` / `onExtend` and pass them
  to its `useGridKeyboard`. Callers without them are unchanged.
- **`CodesTab.jsx`:**
  - the three prepare lists:
    - selection setup: `resetKey` = their `q`/`kind`;
    - results: `{created, skipped[]}` → done = created ids, failed = skipped (mapped by `itemcode` → row
      id);
  - Requests:
    - selection setup: `resetKey` = `status`, `isSelectable` = prepared|failed;
    - typed count: = `sel.count`, capped. Above 200, the button is disabled with «الحد ٢٠٠ في المرة»;
    - the bar shows the environment split «اختبار n · إنتاج m». A mixed selection disables send with
      «ابعت اختبار لوحده وإنتاج لوحده»;
    - after send: refetch. Rows now `submitted` count as done ('sent'). Rows still prepared/failed stay
      ticked with «لم يُرسل — {stopped || failed}». `refused[]` gives per-row reasons.
- **`ProductionRequestsPanel.jsx`:**
  - empty selection: an empty selection no longer means all. Two buttons, «أرسل المحدد ({n})» and
    «أرسل كل الجاهز ({m})». The second ticks every sendable row (`selectVisible`), then the user presses
    the first;
  - `sendBlock` and the typed count stay;
  - after send: same as Requests.
- **`QueueTab.jsx`:**
  - selection setup: `resetKey` = `page|ordering|premark|decided|recent|q`;
  - keyboard: keep `selection(row)`, so Enter/C/K act on the focused row when nothing is ticked. Keep the
    custom `onKeyDown` order;
  - results: `{decided, skipped[]}` → `settleBulk`.
- **Tests:**
  - Requests: a stop-on-uncertain refetch;
  - Production: no ticks → «أرسل المحدد» disabled;
  - Queue: C on the focused row with no ticks still decides it.
- **Help:** `tax_invoicing.main`.
- [ ] RED → convert → checks → commit `feat(ux): selection wave 2b — ETA and tax`.

### Task 5: Insurance claim detail — lists A, B, C, E, F, I

In `InsuranceClaimDetailPage.jsx`:
- **A, the main Rx list:**
  - selection setup: `rows` = visible Rx, `resetKey` = the claim id plus the list's filter/search
    signature;
  - after exclude (counts only): refetch, then excluded rows are done, the rest untick.
- **B, the billing suggestions:**
  - selection setup: `resetKey` = `show`, `isSelectable` = has a target group;
  - the per-group loop: each group's call is all-or-nothing; a 409 keeps that group's rows ticked, with
    the conflict panel unchanged.
- **C, the billing board:**
  - selection setup: `resetKey` = view plus `q`;
  - kb: spread `kbProps`;
  - 409: keep the conflict panel and «انقلها أيضاً» flow.
- **E, the roster:**
  - selection setup: `resetKey` = load plus `cats`;
  - kb: spread `kbProps`.
- **F, separation:** `resetKey` = load.
- **I, discrepancy:**
  - empty no longer means all. The buttons are «تطبيق على المحدد ({n})» and «تطبيق على كل البنود
    المتغيّرة ({m})»; the latter sends `all: true` (Task 1);
  - results: per-row `skipped[]` → `settleBulk`.
- **Leave D, G and H as they are.** Add a one-line comment at each:
  `// table UX 2b: not row selection — <why>`.
- **Tests:** one per converted list. A on a filter change; B 409; I with no ticks → only the explicit
  all-button can act.
- **Help:** `insurance.claim` (it uses `useHelpTab`, so each converted tab's text) and
  `insurance.separation_lists`.
- [ ] RED → convert → checks → commit `feat(ux): selection wave 2b — insurance claim detail`.

### Task 6: Reconciliation candidates look, and Incentives suggestions

- **`ReconciliationPage.jsx` `CandidatesTab`:**
  - keep the `Map` selection and every action, chunking and double-click confirm;
  - change only these:
    - the local bar renders inside the shared `SelectionBar` shell (sticky, «{n} محدد», «إلغاء التحديد»).
      When ticks sit on other pages it adds «(منها {k} في صفحات تانية)»;
    - on every refetch, refresh the snapshots of loaded ticked rows from the new rows, so the counts
      (nProp/nAppr/nWrit) don't use stale status;
    - the write and reverse buttons are disabled when their own id list is empty.
  - add the comment line `// table UX 2b: own cross-page selection by design (see plan)`.
- **`IncentivesPage.jsx` SuggestionsTab:** the standard conversion. `resetKey` = the load counter.
  Results are counts only → `countsToResult`. Its baseline line goes.
- **Tests:**
  - snapshot refresh changes nAppr after a refetch;
  - the write button is disabled with zero approved ticks;
  - the incentives standard case.
- **Help:** `finance.reconciliation`, `incentives.programs`.
- [ ] RED → convert → checks → commit `feat(ux): selection wave 2b — reconciliation look, incentives`.

### Task 7: Baseline, help and backend checks

- [ ] **`selection_pending.txt`:**
  - only PeriodClosePage stays among the 2b files, with its new reason;
  - every other 2b line goes;
  - the header line explaining the 2b `# note:` for the reconciliation candidates is updated to "own
    cross-page selection, by design".
- [ ] **Backend runs, serial, in the coordinator's slot:**
  - `apps.tests.test_help`, `test_selection_guard`, `test_grid_columns_guard`, `test_button_safety_gaps`;
  - the Task 1 test modules;
  - the `apps.tests.security` sweep in the background. Re-run any access failures on a fresh DB.
- [ ] Full `npx vitest run`, `npm run lint`, `npm run build`.
- [ ] Final whole-branch review (most capable model), one fix wave, then the PR. The PR body states
      writers unchanged, no migrations, Task 1's two server guards, and the design calls.
