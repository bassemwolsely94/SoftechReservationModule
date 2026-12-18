# Table UX Wave 2a — one way to tick and act, on the everyday selection screens

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every everyday screen with ticked rows behaves the same way:
- a tri-state header box;
- Shift+click and Shift+↑/↓ ranges;
- a sticky bar at the bottom reading «N محدد من M», with «إلغاء التحديد» and the screen's actions;
- after a bulk action, done rows untick and stay faded in place, while failed rows stay ticked with
  the server's reason;
- a filter change clears ticks with a note.

**Architecture:**
- Three shared frontend pieces:
  - `useRowSelection`, the hook;
  - `SelectAllBox` and `SelectionBar`, the components;
  - `settleBulk`, a helper that applies a bulk result to the selection and to `useActedRows`.
- A Shift+↑/↓ hook-in in `useGridKeyboard`.
- A guard test with a pending-screens baseline.
- Screens are then converted in four batches.
- No server changes. Every bulk action keeps calling exactly the endpoint it calls today, with the
  same payload and the same confirmations.

**Tech Stack:** React + @tanstack/react-query, vitest + Testing Library, a Python unittest guard,
and Django help content.

**Spec:** `docs/superpowers/specs/2026-12-17-table-ux-design.md`. This plan covers behaviours 1–4,
the §8 design call "Selection scope", and the §5 guard test.

## Scope split (wave 2a here, 2b later)

The spec's wave 2 lists ~20 screens plus server "all matching" endpoints. This plan is **2a**: the
shared pieces plus the screens whose bulk actions change only our own data.

**Wave 2b is a separate plan, written only after the owner says go.** It covers every screen whose
bulk action writes to SOFTECH, the ledger, an external authority, or money:
- GL journal approve, exceptions redraft and period-close import;
- discount alignment (a SOFTECH write);
- invoices push-batch (an ERP write);
- reconciliation candidates (SOFTECH write/reverse, plus the existing filter-scope bulk);
- replication audit repair;
- the insurance claim-detail tick lists (claim amounts);
- incentives import (payout rules);
- the tax coding queue and codes send (ETA);
- the server "all matching" («تحديد الكل (N)») endpoints;
- per-row results for count-only endpoints.

In the guard baseline, each of these carries a `# reason: wave 2b — <write>` line.

## Global Constraints

- **Server calls are unchanged.**
  - Each converted screen's bulk handler calls the same client function with the same payload.
  - Its existing confirm step (confirmInline, typed count, reason field) stays exactly as it is.
  - No new endpoint, no migration, and no change to `frontend/src/api/client.js` payloads.
- **Copy (Arabic, exact):**
  - bar count: `{count} محدد من {total}`;
  - clear: `إلغاء التحديد`;
  - select loaded rows: `تحديد الظاهر ({n})`;
  - filter-clear note: `تم إلغاء التحديد بعد تغيير الفلتر`.
- **Header box:**
  - ☐ when none of the selectable rows is ticked, ▣ when some are (`indeterminate = true`), ☑ when all are;
  - clicking it in ▣ or ☐ ticks all selectable rows, and in ☑ it clears;
  - it is disabled when there are no selectable rows;
  - `aria-checked` is `'mixed'` for ▣.
- **Ctrl+A** ticks the visible selectable rows, or clears them if all are already ticked. This is
  existing grid behaviour: Devices and StockAudit toggle today.
- **Ranges:**
  - Shift+click ticks or unticks every selectable row between the anchor (the last row toggled
    without Shift) and the clicked row, in the current row order. The target state is the clicked
    row's new state.
  - Shift+↑/↓ moves the active row and ticks it (extending from the anchor).
  - Rows that are not selectable are skipped.
- **Selection scope:**
  - ticks survive refetch and load-more;
  - keys whose rows are no longer present are dropped from `selected`;
  - a `resetKey` change clears all ticks; if any were ticked it shows the note for 4 s.
- **After a bulk action (behaviour 4):**
  - Rows in `done` untick and are marked acted via `useActedRows`, so they stay faded in place.
  - Rows in `failed` stay ticked and show `detail` on the row; this replaces `BulkResultNote`'s list
    where a screen has one, and the note's one-line count stays.
  - The scroll position is not reset by the screen. No `window.scrollTo`, and no remount of the list
    on success.
  - For endpoints that return counts only: if `skipped`/`failed` is 0, every sent key counts as done.
    Otherwise all sent keys untick, nothing is marked acted, and the counts line shows. A later wave
    can add per-row results.
- **UI:**
  - The bar is a slim `sticky bottom-0` strip inside the table's scroll area or the page. It is not a
    modal or a popup.
  - RTL first.
  - It uses the existing theme classes; copy the look of the PurchasingDashboard acted row for faded
    rows.
- **Untouched:** `pages/mobile/*`, POSOrderPage, and every file listed for wave 2b.
- **Help:** each converted screen's help (AR + EN) gains a tip on ticking, ranges and the bar, and
  its `updated` date becomes `2026-12-18`. `apps.tests.test_help` must pass.
- **Tests:** every shared piece has unit tests. Every converted screen has a vitest that covers its
  default render, plus one selection or after-action case.
- **Git:** commit with explicit pathspecs only. Never `git add -A`, a bare `git commit -a`, or stash.

## Review Focus

1. **Rows disappearing mid-selection.** A refetch drops a ticked row (another user acted on it). The
   count must drop and the bulk call must not send the vanished key. Test this in T1.
2. **A filter change with a ticked row.** Ticks clear, the note shows, and a bulk action right after
   sends nothing. Test this in T1 and in one screen test per batch.
3. **Shift+click after the anchor row has left.** Fall back to a single toggle and set a new anchor;
   never tick an unbounded range. Test this in T1.
4. **Non-selectable rows** (Approvals' non-pending rows, Devices' non-pending rows): the header ☑
   state ignores them, and ranges skip them. Test this in T1 and T5.
5. **A counts-only partial result** (`skipped > 0`): nothing is marked done and everything unticks.
   Test this in T2 and T6.

---

### Task 1: `useRowSelection` hook

**Files:**
- Create `frontend/src/hooks/useRowSelection.js`.
- Test `frontend/src/hooks/useRowSelection.test.jsx`.

**Interfaces:**
- Produces: `useRowSelection({ rows, getKey, isSelectable = () => true, resetKey })` returns:
  - `selected: Set<key>`: pruned to keys present in `rows` and selectable;
  - `count: number`;
  - `total: number`: the selectable rows in `rows`;
  - `isSelected(key) → bool`;
  - `toggle(key, { shift = false } = {})`;
  - `extendTo(key)`: ticks the range from the anchor to `key`; this is what Shift+↑/↓ uses;
  - `selectVisible()`: ticks all selectable rows, or clears if all are ticked;
  - `clear()`;
  - `setOnly(keys: Iterable)`: replaces the selection; used for keeping failed rows ticked;
  - `headerState: 'none' | 'some' | 'all'`;
  - `headerProps`: `{ checked, ref, onChange, disabled, 'aria-checked' }`; the ref sets `indeterminate`;
  - `boxProps(row)`: `{ checked, disabled, onClick(e) → toggle(key, { shift: e.shiftKey }), onChange: noop }`;
  - `kbProps`: `{ onToggle: row => toggle(getKey(row)), onSelectAll: selectVisible, onExtend: (_from, to) => extendTo(to) }`;
  - `clearedNote: string | null`.
- `getKey` must be stable or memoised (document this in the JSDoc header, as useActedRows does).

- [ ] **Step 1: Write failing tests.** Use renderHook with rows `[{id:1},{id:2,locked:true},{id:3},{id:4}]` and `isSelectable: r => !r.locked`.
  - toggle(1) → count 1, headerState 'some'.
  - selectVisible() → selected {1,3,4}, headerState 'all', total 3. selectVisible() again → count 0.
  - toggle(1), then toggle(4, {shift:true}) → {1,3,4}: row 2 is skipped. Then toggle(3, {shift:true}): the anchor stays at 1, so 3's new state (unticked) applies over 1..3 → {4}.
  - Rerender without row 3 → selected has no 3 and count drops.
  - Anchor row removed, then toggle(4, {shift:true}) → only 4 toggles and 4 becomes the new anchor.
  - resetKey change with 1 ticked → count 0 and clearedNote === 'تم إلغاء التحديد بعد تغيير الفلتر'. After 4 s (fake timers) → null. A resetKey change with nothing ticked → clearedNote stays null.
  - setOnly([3]) → {3}.
  - headerProps: indeterminate is true on the box element when 'some'. With no selectable rows, headerProps.disabled is true.
  - extendTo(4) after toggle(1) → {1,3,4}.
- [ ] **Step 2:** run `npx vitest run src/hooks/useRowSelection.test.jsx` → FAIL (module missing).
- [ ] **Step 3:** implement. Keep internal state as `{ resetKey, keys: Set, anchor }`, with the same reset-by-key pattern as useActedRows. Derive `selected` as the state keys ∩ the current selectable keys, and do it in a memo, not an effect.
- [ ] **Step 4:** run the tests → PASS. Then run the full `npx vitest run` → green.
- [ ] **Step 5:** commit `feat(ux): useRowSelection — tri-state, ranges, prune, filter-clear note`.

### Task 2: `SelectAllBox`, `SelectionBar`, `settleBulk`

**Files:**
- Create `frontend/src/components/SelectionBar.jsx`.
- Create `frontend/src/components/SelectAllBox.jsx`.
- Create `frontend/src/utils/bulkSettle.js`.
- Tests: `frontend/src/components/SelectionBar.test.jsx` and `frontend/src/utils/bulkSettle.test.js`.

**Interfaces:**
- Consumes: T1's `headerProps`, `count`, `total`, `clear`, `selectVisible`, `setOnly` and `clearedNote`; wave 1's `useActedRows().mark(key, result, row)`; and `runEach` from `utils/bulkRun.js`.
- Produces:
  - `<SelectAllBox selection={sel} label="تحديد الكل" />`: renders `<input type="checkbox" {...sel.headerProps} aria-label=…>`.
  - `<SelectionBar selection={sel} testId>{actions}</SelectionBar>`:
    - renders nothing when `count === 0 && !clearedNote`;
    - when `count > 0`, shows the text `{count} محدد من {total}`, a «إلغاء التحديد» button, and `{actions}`;
    - adds `تحديد الظاهر ({total})` only when `count < total`;
    - when only `clearedNote` is set, shows that note alone;
    - is sticky bottom and `role="region"` with `aria-label="التحديد"`.
  - `settleBulk(result, { selection, acted, rowOf, doneResult, doneRow }) → failedByKey`:
    - `result` is `{ done: key[], failed: {id, detail}[] }`;
    - calls `selection.setOnly(failed ids)`;
    - for each done key, calls `acted.mark(key, doneResult, doneRow(rowOf(key)))`;
    - returns `{ [key]: detail }` for row-level reasons;
    - `acted` may be null; then it only updates the selection.
  - `countsToResult(sentKeys, { ok, done, updated, skipped = 0, failed = 0 })`:
    - returns `{ done: sentKeys, failed: [] }` when `skipped + failed === 0`;
    - otherwise returns `{ done: [], failed: [], partial: { ok: ok ?? done ?? updated, skipped: skipped + failed } }`;
    - `settleBulk` with `partial` calls `selection.clear()` and marks nothing.
- [ ] **Step 1:** write failing tests.
  - Bar hidden at 0; text `2 محدد من 5`; «إلغاء التحديد» calls clear; «تحديد الظاهر (5)» is hidden when 5/5.
  - Header box `indeterminate` when 'some'.
  - settleBulk: done [1,3] and failed [{id:2, detail:'x'}] → setOnly([2]); mark called for 1 and 3; returns {2:'x'}.
  - countsToResult partial → clear() is called and mark is never called.
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3:** implement.
- [ ] **Step 4:** run them, then the full vitest → PASS.
- [ ] **Step 5:** commit `feat(ux): SelectionBar, SelectAllBox, settleBulk`.

### Task 3: `useGridKeyboard` Shift+↑/↓ extends the selection

**Files:**
- Modify `frontend/src/hooks/useGridKeyboard.js`.
- Test `frontend/src/hooks/gridHooks.test.js`.

**Interfaces:**
- Produces: a new option `onExtend(fromKey, toKey)`.
  - With Shift held, ArrowUp/ArrowDown (not J/K) move the active row as usual and then call `onExtend(prevKey, newKey)`.
  - Without `onExtend`, Shift+Arrow behaves exactly as before. The existing 26 tests stay green.
- [ ] **Step 1:** failing tests.
  - Shift+ArrowDown from row a → active b, onExtend('a','b').
  - Without onExtend → it only moves.
  - Shift+ArrowUp at the first row → no onExtend call.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** implement, and add `onExtend` to the deps.
- [ ] **Step 4:** PASS, plus the full vitest.
- [ ] **Step 5:** commit `feat(ux): useGridKeyboard onExtend for Shift+arrow ranges`.

### Task 4: Selection guard test + baseline

**Files:**
- Create `apps/tests/test_selection_guard.py`.
- Create `apps/tests/baselines/selection_pending.txt`.

**Interfaces:** mirrors `apps/tests/test_grid_columns_guard.py` (a unittest TestCase that needs no DB).
- A file is a **selection screen** when it is a `.jsx` (not `.test.`) under `frontend/src` (excluding `pages/mobile/`), contains `type="checkbox"`, and matches `\b(toggleAll|allTicked|selectAll|onSelectAll|selectedIds|setSelected|checkedIds|setTicked|setPicked|setSel)\b`.
- It is **converted** when it contains `useRowSelection`.
- **NEW** = unconverted and unlisted → fail with the message "use useRowSelection (frontend/src/hooks/useRowSelection.js) or list it with a # reason:".
- **STALE** = listed but converted or gone → fail.
- Baseline header: "Selection screens not yet on useRowSelection (table UX wave 2, spec docs/superpowers/specs/2026-12-17-table-ux-design.md). Only shrinks."
  - Each wave-2b file gets `# reason: wave 2b — <what it writes>`.
  - Files whose checkboxes are filters or forms get `# reason: not row selection (<what>)`.
  - Files to be converted in T5–T8 are listed with no reason and are removed by their task.
- [ ] **Step 1:** write the test and generate the baseline from the current tree. Use a one-off script (not committed) that prints `_unconverted()`, then hand-annotate the reasons. Use the inventory list in the dispatch to sort them.
- [ ] **Step 2:** run `../../../venv/Scripts/python.exe -m unittest apps.tests.test_selection_guard -v` → 2 tests OK.
- [ ] **Step 3:** commit `test(ux): selection guard — pending-screens baseline`.

### Tasks 5–8: convert screens (one task per batch)

**Each screen conversion does the same steps:**
1. Replace its own selection state (Set, array, map) and its toggle/toggleAll with `useRowSelection`:
   - `rows` are the rows as rendered, after the client filter and sort;
   - `getKey` matches today's key;
   - `isSelectable` follows today's rule (e.g. only pending, only new, only drafts);
   - `resetKey` is today's filter/page/status signature, i.e. whatever currently clears the selection.
2. The header box becomes `<SelectAllBox>`; row boxes use `boxProps(row)`.
3. The bulk buttons move into `<SelectionBar>`.
   - Existing top bars are removed.
   - Their confirm/reason inputs move with them, unchanged.
   - Existing `data-testid` / `data-tour` anchors move onto the bar's actions, keeping their values.
4. If the screen uses useGridKeyboard, spread `sel.kbProps` (onToggle / onSelectAll / onExtend). Its other keys stay as they are.
5. Use `useActedRows` for done rows:
   - `result` is the action's word ('approved', 'rejected', 'done', …);
   - `row` is the row with its new status where the screen knows it;
   - acted rows render faded, with the result chip, like `PurchasingDashboard`.
   - Render from `acted.rows`.
6. After the bulk call:
   - for per-row results (`runEach` / `decideMany` / an endpoint `results[]`), call `settleBulk(result, …)`;
   - for counts only, call `settleBulk(countsToResult(sentKeys, resp), …)`;
   - show `failedByKey[key]` under the row in small amber text;
   - keep the screen's count line / toast;
   - remove the code that clears the selection wholesale.
7. The bulk call sends `[...sel.selected]`, which is already pruned.
8. Help: add a tip in AR + EN to that screen's `apps/help/content/<module>.py`, and set `updated` to `2026-12-18`.
9. Delete the screen's line from `selection_pending.txt`.
10. Add one vitest per screen (extend the existing test file if there is one):
    - the header box ticks all selectable rows;
    - after a mocked bulk response with one failure, the failed row is still ticked with its reason and a done row shows faded;
    - for counts-only screens, a partial response unticks all.

**Task 5 (per-row results already):** convert these and give each a test.
- `pages/ApprovalsPage.jsx`, using `approvalsBulk.decideMany` (its result shape is `{done, failed}`);
- `pages/MissedSalesPage.jsx`;
- `pages/ExceptionCenterPage.jsx`;
- `components/ReturnWindowTab.jsx`;
- `pages/cash/DeadStockTab.jsx`. Its client loop stops at the first error today. Switch it to `runEach` so a refusal doesn't stop the rest; the calls per row stay the same.

**Task 6 (counts-only id-list endpoints):**
- `pages/DemandPage.jsx`;
- `pages/ReservationsPage.jsx`. Selection is per page; resetKey includes the page;
- `pages/NotificationsInboxPage.jsx`. Delete stays behind its existing confirm;
- `pages/DevicesPage.jsx`, pending only;
- `pages/StockAuditPage.jsx`.

**Task 7 (mixed lists):**
- `pages/FollowUpsPage.jsx`. The existing fixed bottom bar becomes the SelectionBar. The WhatsApp campaign button keeps its confirm. The `errors[]` count line stays;
- `pages/ReconciliationPage.jsx`, **exceptions grid only (15b)**. Candidates stay as they are (2b). The file keeps a baseline line only if the guard still flags it; if it does, add `# reason: candidates grid wave 2b`;
- `pages/supply/AvailabilityInboxTab.jsx`. «تحديد المطلوب فقط» becomes `sel.setOnly(requiredKeys)`;
- `components/InTransitTab.jsx`. It is export only: a successful export unticks nothing; the ticks stay;
- `pages/DispatchBoard.jsx`. It has no select-all today; add the header box over the order cards. A successful create-route unticks all, because one route takes them all; it marks nothing acted;
- `components/NearExpiryWorklistTab.jsx`.

**Task 8 (insurance list):**
- `pages/InsuranceClaimsPage.jsx` claims grid (3a). Delete keeps its inline confirm; it uses `runEach` over the existing per-row delete, and failed rows stay ticked with their reason.
- The discover/import sub-view (3b): the import results `results[]` map to done/failed by `${subclient_id}__${motalbano}`. «تحديد الكل غير المستورد» becomes `selectVisible` with `isSelectable = not imported`.
- The claim-detail tick lists stay listed: wave 2b.

**Step pattern for each of Tasks 5–8:**
- [ ] Write the screen tests (RED).
- [ ] Convert the screens one at a time.
- [ ] Run that screen's tests and the full `npx vitest run`, plus `npm run lint` and `npm run build`.
- [ ] Run `python -m unittest apps.tests.test_selection_guard` → OK.
- [ ] Commit per batch with explicit paths: `feat(ux): selection wave 2a — <batch>`.

### Task 9: Help check + batch wrap

- [ ] Run `apps.tests.test_help`, `test_selection_guard`, `test_grid_columns_guard` and `test_button_safety_gaps`. The coordinator slot is needed for test_help; use `TEST_DB_NAME=test_table_ux_ms --keepdb`, serially.
- [ ] Commit any help fixes.
