# Table UX Wave 1 — /purchasing transfers: keep your place, acted rows, audited undo

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On /purchasing → «🔄 التحويلات المقترحة», approving or rejecting never loses the user's place.
- The row stays faded in place with its result and a time-limited, audited «تراجع».
- Focus moves to the next pending row, where A approves and R rejects.
- The grid fills the screen with one scrollbar and holds its scroll position through refreshes.

**Architecture:** four small shared frontend pieces (`useActedRows`, `useKeepPlace`, `useFillHeight`,
and two additions to `useGridKeyboard`), then one wiring task on `TransferRecsTab`. There is one new
server endpoint for undo, with permission, time window and audit enforced on the server. The pieces
are generic so that waves 2–3 reuse them.

**Tech Stack:** Django/DRF (apps/purchasing), React + @tanstack/react-query, vitest + Testing Library,
Django TestCase.

**Spec:** `docs/superpowers/specs/2026-12-17-table-ux-design.md` (behaviours 5, 7, 8 and §8 owner
decisions).

## Global Constraints

- Backend owns the rules. Undo is allowed only when the server says so; the frontend only shows
  `undo_until`.
- **Undo is a server move from approved/rejected back to pending. It is refused (HTTP 400) when:**
  - the rec is pending or executed;
  - a TransferRequest exists for it (`rec.transfer_requests.exists()`);
  - now > `reviewed_at` + 10 minutes (`TRANSFER_UNDO_MINUTES = 10`).
- **Who may undo (else HTTP 403):** the user must hold `purchasing:approve`, and must also either be
  `rec.reviewed_by` or hold `purchasing:finalize` (the supervisor override).
- Every undo writes `AuditLog.log('transfer_rec_status_undone', changes={'status': [old, 'pending']},
  extra={'original_reviewed_by': id, 'original_reviewed_at': iso})`.
- No SOFTECH read or write. The ISR writer reads recs by run, not by status, so undo has no SOFTECH
  effect.
- Calm UI: no modals. «تراجع» is a link on the row. Errors show on the row in red small text (the
  server's `detail`).
- Keys use `event.code` (`KeyA`, `KeyR`), so they work on the Arabic layout. They never act while
  typing in an input, select or textarea. Enter does nothing on this grid.
- Help AR + EN is updated with `updated: '2026-12-17'`, and existing `data-tour` anchors stay literal
  (`data-tour="…"`).
- No changes to POSOrderPage or `pages/mobile/*`. Don't touch the root project folder; work in the
  worktree.
- Backend test runs: ask the coordinator for a slot, run serially with
  `TEST_DB_NAME=test_table_ux_ms`, and never between 01:45 and 03:00.

## Review Focus

1. **A refetch returns the acted row with a different status than the local mark** (someone else
   changed it). Expected: the server's status shows, and the row stays in place but is no longer
   marked as acted by me.
2. **Two quick approvals before the first refetch lands.** Expected: both rows stay faded in place,
   and focus ends on the row after the second.
3. **«تراجع» clicked after the window ends while the page is open.** Expected: the server 400 reason
   shows on the row, and the row stays faded.
4. **A or R pressed while typing in the search box or a filter.** Expected: nothing happens to any
   row.
5. **A user without approve permission.** Expected: no action buttons and no A/R. A direct call to
   the undo URL gets 403.

Each of these has a test in the task that owns the code (marked RF1–RF5).

---

### Task 1: Server undo for transfer recommendations

**Files:**
- Modify: `apps/purchasing/views.py` (add `transfer_rec_undo` next to `transfer_rec_update_status`,
  ~line 2459)
- Modify: `apps/purchasing/urls.py` (add `transfer-recs/<int:pk>/undo/`, name
  `purchasing-transfer-recs-undo`)
- Modify: `apps/purchasing/serializers.py` (`TransferRecommendationSerializer`: add read-only
  `undo_until`)
- Test: `apps/purchasing/tests_transfer_undo.py` (new). If the app only discovers `tests/` packages,
  put it under `apps/tests/test_transfer_rec_undo.py`, and say which in the ledger.

**Interfaces:**
- Produces:
  - `POST /api/purchasing/transfer-recs/<pk>/undo/`, empty body. It returns
    `TransferRecommendationSerializer(rec).data` with status `pending`, or `{detail}` with 400/403/404.
  - The serializer field `undo_until`: an ISO datetime string, or null. It is set when the status is
    approved or rejected, `reviewed_at` is set, no transfer request exists, and the time is still
    inside the window.
- Consumes: `core.permissions.matrix_allows(staff, 'purchasing', action)`, `AuditLog.log`.

- [ ] **Step 1: Write the failing tests.** Reuse the fixture style of
  `apps/tests/test_button_safety_gaps.py:184` (`TransferRecommendationStatusTests`). The tests:
  - `test_actor_undoes_approve_within_window`: the actor approves via PATCH, then POST undo returns
    200 with `status == 'pending'`. In the DB the status is pending, and an audit row
    `transfer_rec_status_undone` exists with `changes['status'] == ['approved', 'pending']`.
  - `test_undo_reject_within_window`: same for rejected.
  - `test_other_approver_without_finalize_403` (RF5 server side).
  - `test_supervisor_with_finalize_may_undo`: grant `purchasing:finalize` to a second user, as the
    existing permission tests grant matrix rows; the undo returns 200.
  - `test_no_approve_permission_403` (RF5).
  - `test_after_window_400`: set `reviewed_at = now - 11 min` and assert 400. Use a `detail` string
    asserted to contain «انتهت مهلة التراجع».
  - `test_executed_400`, `test_pending_400`.
  - `test_actioned_400`: create a TransferRequest linked through `transfer_requests`, using the
    existing factory or minimal fields.
  - `test_serializer_undo_until`: set right after approve, null after the window, null for pending
    and executed.
- [ ] **Step 2: Run them and watch them fail.**
  Run: `TEST_DB_NAME=test_table_ux_ms ../../../venv/Scripts/python.exe manage.py test <module> --noinput`
  Expected: FAIL / ERROR on 404 for the undo URL, and on the missing `undo_until` field.
- [ ] **Step 3: Implement `transfer_rec_undo(request, pk)`.**
  - Use the same decorators and the same permission-first pattern as `transfer_rec_update_status`.
  - Refuse in this order: 403 (no approve); 404 (missing); 400 «لا يوجد قرار للتراجع عنه» when the
    status isn't approved/rejected; 400 «تم إنشاء طلب تحويل — لا يمكن التراجع» when actioned; 400
    «انتهت مهلة التراجع (10 دقائق)» when outside the window; 403 «التراجع لصاحب القرار أو المشرف»
    when the user is not the actor and has no finalize.
  - Then save `status='pending'` and clear `reviewed_by` / `reviewed_at`, in
    `update_fields=['status','reviewed_by','reviewed_at']`.
  - Audit as in Global Constraints, and log at info.
  - Keep the module constant `TRANSFER_UNDO_MINUTES = 10` and the serializer helper next to each
    other: one source of truth.
- [ ] **Step 4: Run the tests and watch them pass.** Expected: all pass. Also run
  `apps.tests.test_button_safety_gaps`: it still passes.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(purchasing): audited 10-minute undo for transfer recommendation decisions"`

### Task 2: `useActedRows`: acted rows stay where they were

**Files:**
- Create: `frontend/src/utils/actedRows.js`, `frontend/src/hooks/useActedRows.js`
- Test: `frontend/src/hooks/useActedRows.test.jsx`

**Interfaces:**
- Produces:
  - `mergeActed(prevKeys: string[], serverRows: object[], acted: Map<key, {row, result}>, getKey)
    → object[]`
  - `useActedRows({ rows, getKey, resetKey }) → { rows, mark(key, result, row), unmark(key, row?),
    actedOf(key) → {result, row} | undefined, clear() }`
  - `result` is a string the screen chooses (here `'approved' | 'rejected'`).

- [ ] **Step 1: Write the failing tests.**
  - The merge keeps server order and re-inserts acted rows that are missing from the server list at
    their previous index:
    `prev ['1','2','3']`, server `[r1, r3]`, acted `{2}` → keys `['1','2','3']`.
  - An acted row present in the server list uses the server row (RF1):
    `acted {2: row(status approved)}`, server has `r2` with status `rejected` → the output row's
    status is `rejected`, and `actedOf('2')` is undefined after the hook reconciles.
  - Two marks before any refetch both stay (RF2).
  - A `resetKey` change clears acted and drops missing rows; `clear()` does the same.
  - `unmark(key, row)` replaces the row in place, as after an undo.
- [ ] **Step 2: Run and watch them fail.**
  Run: `cd frontend && npx vitest run src/hooks/useActedRows.test.jsx`. Expected: FAIL (module not
  found).
- [ ] **Step 3: Implement.**
  - Keep `prevKeys` in a ref, updated after each render from the merged output.
  - Acted entries live in state, as a Map copy on change.
  - Reconcile RF1 in an effect: drop acted entries whose server row status differs from the marked
    row status.
- [ ] **Step 4: Run and watch them pass.**
- [ ] **Step 5: Commit.**

### Task 3: `useKeepPlace` and `useFillHeight`

**Files:**
- Create: `frontend/src/hooks/useKeepPlace.js`, `frontend/src/hooks/useFillHeight.js`
- Test: `frontend/src/hooks/useKeepPlace.test.jsx`

**Interfaces:**
- Produces:
  - `useKeepPlace({ containerRef, rows, getKey, resetKey, persistKey }) → { resetNote: string|null }`
    - Rows must carry `data-row-key={key}`.
    - Before rows change, the hook records the first visible row's key and its offset from the
      container top (from `getBoundingClientRect`). After render it sets `scrollTop` so that the
      same row sits at the same offset. If that row is gone, it uses the nearest surviving key from
      the previous order.
    - When `resetKey` changes, it sets `scrollTop = 0` and sets `resetNote` to «تم الرجوع لأول
      القائمة» for 3 s.
    - With `persistKey`, it saves `{key, offset}` to
      `sessionStorage['place:'+persistKey+':'+resetKey]` (throttled on scroll) and restores it once
      the rows first render.
  - `useFillHeight(ref, { gap = 16, min = 280 }) → { height }`: `window.innerHeight - rect.top - gap`,
    at least `min`. It recalculates on window resize and when its deps change.

- [ ] **Step 1: Write the failing tests.** Mock each row's `getBoundingClientRect` by index (rows
  30 px high) and the container's top at 100.
  - A refresh that removes a row above the anchor keeps the anchor at the same offset: `scrollTop`
    is adjusted by -30.
  - The anchor removed → the nearest surviving row is used.
  - A `resetKey` change → `scrollTop` 0, and `resetNote` is set, then cleared after 3 s (fake
    timers).
  - `persistKey`: unmount, remount with the same rows → the scroll is restored.
  - `useFillHeight`: `innerHeight` 900 and top 300 → height 584; a resize event recalculates.
- [ ] **Step 2: Run and watch them fail.**
- [ ] **Step 3: Implement.** Record in a `useLayoutEffect` keyed on `rows`: the cleanup runs before
  the next commit, or record on scroll plus a pre-update snapshot ref. Restore in a
  `useLayoutEffect` after the commit.
- [ ] **Step 4: Run and watch them pass.**
- [ ] **Step 5: Commit.**

### Task 4: `useGridKeyboard`: letter actions and focusing a row

**Files:**
- Modify: `frontend/src/hooks/useGridKeyboard.js`
- Test: `frontend/src/hooks/gridHooks.test.js` (extend)

**Interfaces:**
- Produces: a new option `keyActions: { [code: string]: (row) => void }`. It runs for the active
  row when the key is pressed without Ctrl, Meta or Alt, and never while typing. It also adds
  `focusRow(key)` to the return value: it sets the row active and focuses the container (scrolling
  the row into view, as today).
- Consumes: the existing `TYPING` guard, `active`, and `rows`.

- [ ] **Step 1: Write the failing tests.**
  - KeyA with `keyActions: {KeyA: fn}` calls `fn(activeRow)`.
  - KeyA inside an `<input>` in the grid does nothing (RF4).
  - Ctrl+A still selects all and never calls KeyA's action.
  - KeyM / KeyJ / KeyK behave as before.
  - `focusRow('3')` makes row 3 active and `document.activeElement` the container.
- [ ] **Step 2: Run and watch them fail.**
- [ ] **Step 3: Implement.** Add the `keyActions` lookup after the existing branches, so that J, K
  and M keep their meaning. If a screen maps the same code, its action wins only for codes that
  aren't built in, and the doc comment says so.
- [ ] **Step 4: Run and watch them pass.** All existing `gridHooks` tests still pass.
- [ ] **Step 5: Commit.**

### Task 5: Wire `TransferRecsTab`

**Files:**
- Modify: `frontend/src/pages/PurchasingDashboard.jsx` (`TransferRecsTab`, line 792 on)
- Modify: `frontend/src/api/client.js` (`purchasingApi.transferRecUndo: id =>
  api.post(`/purchasing/transfer-recs/${id}/undo/`)`)
- Test: `frontend/src/pages/PurchasingDashboard.transfers.test.jsx` (new; copy the mocking style of
  `PurchasingDashboard.columns.test.jsx`)

**Interfaces:** consumes Tasks 1–4 exactly as listed above.

- [ ] **Step 1: Write the failing tests.** Mock `purchasingApi.transferRecs` to return three pending
  rows; `transferRecStatus` resolves with the row at its new status and `undo_until` 10 min ahead.
  - Click ✓ on row 1. The row stays in the DOM in position 1 with the class `opacity-50`, the text
    «✓ تمت الموافقة» and a «تراجع» link. This holds even after the refetch mock returns only rows
    2 and 3.
  - After the action, row 2 is the active row (`ACTIVE_ROW` class, or `aria-selected` if present).
  - Pressing A approves row 2 (calls `transferRecStatus(2, {status:'approved', …})`); pressing R
    rejects; Enter calls nothing.
  - A and R inside the search input do nothing (RF4).
  - «تراجع» calls `transferRecUndo(1)`. On success the row shows «انتظار» and its ✓ / ✕ buttons
    again, in the same place. On a 400 the server `detail` shows on the row and the row stays faded
    (RF3).
  - A filter change (status filter) drops acted rows.
  - Without approve permission (`canReview=false`) there are no buttons, and A does nothing (RF5).
- [ ] **Step 2: Run and watch them fail.**
- [ ] **Step 3: Implement.**
  - `const acted = useActedRows({ rows, getKey: r => String(r.id), resetKey })`, with
    `resetKey = JSON.stringify([statusFilter, abcFilter, fromBranchFilter, toBranchFilter, search,
    ordering, itemFilters])`.
  - Render `acted.rows`. A `<tr>` gets `opacity-50` when `acted.actedOf(key)`, plus
    `data-row-key={key}` and `{...kb.rowProps(rec)}`.
  - The action cell shows the result label and «تراجع» while `Date.now() < Date.parse(undo_until)`,
    and the error on the row.
  - `reviewMutation.onSuccess(data, vars)`:
    1. `acted.mark(String(vars.id), vars.status, data)`;
    2. `kb.focusRow(nextPendingKey)`, where `nextPendingKey` is the next row after this one in
       `acted.rows` with `status === 'pending'` and not acted;
    3. then the existing invalidations.
  - `const kb = useGridKeyboard({ rows: acted.rows, getKey, keyActions: canReview ? { KeyA: r =>
    r.status === 'pending' && approve(r), KeyR: r => r.status === 'pending' && reject(r) } : {} })`.
    No `onConfirm`. Spread `kb.containerProps` on the scroll container, merging its `ref` with the
    `useFillHeight` / `useKeepPlace` ref.
  - The scroll container's `style={{ height }}` comes from `useFillHeight`; this replaces
    `maxHeight: calc(100vh - 490px)`.
  - `useKeepPlace({ containerRef, rows: acted.rows, getKey, resetKey, persistKey:
    'purchasing.transfers' })`. Show `resetNote` in the toolbar next to the count.
  - Add a «تحديث» button to the toolbar: `acted.clear()` then `refetch()`.
  - Undo mutation: `purchasingApi.transferRecUndo(id)`. On success, `acted.unmark(key, data)` and
    invalidate summary + recs. On error, set a per-row error map from `err.response.data.detail`.
- [ ] **Step 4: Run and watch them pass.** Then run the existing
  `PurchasingDashboard.columns.test.jsx` and `purchasingColumns` tests: still green.
- [ ] **Step 5: Commit.**

### Task 6: Network and by-branch tabs keep their place; help text

**Files:**
- Modify: `frontend/src/pages/PurchasingDashboard.jsx` (`AggregatedTab` ~line 544, `BranchTab`
  ~line 690)
- Modify: `apps/help/content/purchasing.py` (screen `purchasing.engine`)

- [ ] **Step 1: Move «جارٍ التحديث...» out of the scroll box.** In `AggregatedTab`, move it from
  inside the scroll box (line ~578) to the row above the box. Add `useFillHeight` + `useKeepPlace`
  (`persistKey` `purchasing.network` / `purchasing.branch`; `resetKey` from their query keys
  without `runId`) and `data-row-key` on their rows. Add a test to
  `PurchasingDashboard.columns.test.jsx`: the «جارٍ التحديث» text is not inside the scroll
  container. Watch it fail, implement, watch it pass.
- [ ] **Step 2: Help.** On `purchasing.engine`, add tips in AR and EN:
  - after ✓ / ✕ the row stays faded in place, and focus goes to the next row;
  - A = approve, R = reject, Enter does nothing;
  - «تراجع» within 10 minutes, for the person who decided or a supervisor; not after a transfer
    request was created or after execution;
  - «تحديث» clears decided rows;
  - the list keeps your place, and a sort or filter change goes to the top.
  Set `updated: '2026-12-17'` and a matching `change_note`. Keep every existing `data-tour`; any new
  anchor is a literal attribute.
- [ ] **Step 3: Check.** Full `npx vitest run`, `npx vite build`, `npx eslint src --quiet`. Then,
  in a coordinator slot, the backend
  `apps.tests.test_help apps.tests.test_grid_columns_guard apps.tests.test_button_safety_gaps
  <Task 1 module>` plus the route sweep `apps.tests.security` (serially), to catch the new URL.
  Expected: all green.
- [ ] **Step 4: Commit.**

## Rulings recorded at planning time

- **The supervisor override is the matrix action `purchasing:finalize`.** Why: it keeps the rule
  server-side and matrix-driven, and there is no literal role list (the role_literals guard). Cost if
  wrong: a supervisor without finalize must ask the decider, or the owner grants finalize in the
  matrix.
- **«Actioned» blocks undo.** A TransferRequest created from the rec ends the window early. Why: a
  downstream document already exists. Cost: none, because the request itself can still be
  cancelled in the transfers module.
- **No pending-screens guard test in wave 1.** The table-UX guard starts in wave 2, when the
  selection pieces reach their first list of screens. Cost: wave 1 has one screen, which is tested
  directly.
