# Grid columns + floating menus — Wave 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One shared floating `Popover` for every dropdown, and per-user drag-to-reorder columns (server-saved) on `/purchasing`, `/supply` and the procurement grids.

**Architecture:** Pure placement / merge functions under `frontend/src/utils/` (unit-tested); thin React wrappers (`Popover`, `useColumnOrder`, `ColumnHead` props) on top; a small own-data API in `apps/personal` stores `{grid: [keys]}` per staff member. Tables switch from hand-written header/cell lists to one `columns` array they map over in `ordered` order.

**Tech Stack:** React 18 + Vite + Tailwind + @tanstack/react-query + vitest; Django/DRF + PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-17-grid-columns-and-popovers-design.md`

## Global Constraints
- RTL app (`dir="rtl"`): "first" column = rightmost. Item grids default to «كود» then «الصنف» (adjacent).
- Exports keep their fixed column order — never derive export columns from the user's order.
- `personal` prefix stays EXEMPT; new endpoints go into `apps/tests/security/baselines/open_to_all_staff.txt` under the existing personal reason line.
- Grid key: `^[a-z0-9_.-]{1,60}$`; order: list of ≤ 80 strings, each ≤ 40 chars.
- No new modals; reset is one small link «استعادة الترتيب».
- No `# noqa` / `# nosec`; help updated (AR + EN) with `updated: '2026-12-17'` for each touched screen.
- Tests run only with coordinator clearance, serially, `TEST_DB_NAME=test_grid_columns_ms`.

## Review Focus
1. A saved order naming a column that no longer exists, or missing a new column → new column appears at its default place; stale keys dropped (tested in Task 2).
2. Popover anchored near the left/bottom screen edge → flips / clamps fully on screen (tested in Task 1).
3. Column widths on `/purchasing` follow the column, not the position, after a drag (tested in Task 4).
4. Another user's layout is never readable or writable (tested in Task 3).
5. Keyboard users can move columns (Alt+←/→) and the sort button still works with Enter/Space (tested in Task 2).

---

### Task 1: Shared `Popover` + switch every hand-built dropdown

**Files:**
- Create: `frontend/src/utils/popoverPlacement.js`, `frontend/src/components/Popover.jsx`, tests `frontend/src/utils/popoverPlacement.test.js`, `frontend/src/components/Popover.test.jsx`
- Modify: every dropdown found by `grep -rlE "absolute[^\"']*(top-full|shadow-lg|shadow-xl)" frontend/src --include=*.jsx` that is an anchored menu (PurchasingDashboard export + progress panels, AnalyticsFilterPanel, RecommendationsPage, ItemIntelPage, SalespersonPicker, CustomerTypePicker, ItemOperationalFiltersBar, SavedViewsMenu, ContractAssist, NotificationPanel/Bell if anchored).

**Interfaces — Produces:**
- `placePopover(anchor: DOMRect-like, panel: {width,height}, viewport: {width,height}, prefer = 'bottom-start', gap = 4) -> {top, left, placement}` — `start` = the anchor's inline-start edge in RTL (its right edge). Flip to top when bottom overflows and top fits better; clamp left/top to `[8, viewport - size - 8]`.
- `<Popover open anchorRef onClose placement="bottom-start" className="" role="dialog" ariaLabel>` — portal to `document.body`, `position: fixed`, `z-[60]`, repositions on scroll/resize, closes on outside mousedown (not inside anchor) and Escape, returns focus to the anchor.

- [ ] Step 1: tests for `placePopover`: fits below (RTL start = anchor.right - width); no room below → top; near left edge → left clamped to 8; panel taller than viewport → top 8.
- [ ] Step 2: run vitest → FAIL (module missing). Implement. Run → PASS.
- [ ] Step 3: `Popover.test.jsx`: renders into `document.body` (not inside the parent), Escape and outside click call `onClose`, click inside does not.
- [ ] Step 4: implement `Popover`; run → PASS.
- [ ] Step 5: switch each dropdown: wrapper keeps the button + `ref`; the panel becomes `<Popover open={x} anchorRef={ref} onClose=…>`; remove its own outside-click effect if Popover now does it. Run existing tests for touched components.
- [ ] Step 6: commit `feat(ui): shared floating Popover; dropdowns no longer hide under grids`.

### Task 2: `useColumnOrder` + drag/keyboard header props

**Files:** Create `frontend/src/utils/columnOrder.js`, `frontend/src/hooks/useColumnOrder.js`, tests `frontend/src/utils/columnOrder.test.js`, `frontend/src/hooks/useColumnOrder.test.jsx`; modify `frontend/src/api/client.js` (add `gridLayoutApi`), `frontend/src/components/SortTh.jsx` (accept and spread `colProps`).

**Interfaces — Produces:**
- `mergeOrder(savedKeys: string[]|null, columns: {key, pinned?}[]) -> string[]` — saved order first (known keys only), then unseen columns inserted after their default predecessor; pinned columns keep their default index.
- `moveKey(order, fromKey, toKey) -> string[]`, `shiftKey(order, key, delta) -> string[]` (never across a pinned column).
- `gridLayoutApi.get(grid)`, `.put(grid, order)`, `.reset(grid)`.
- `useColumnOrder(gridKey, columns) -> { ordered: column[], colProps(key) -> {draggable, onDragStart, onDragOver, onDrop, onDragEnd, onKeyDown, 'data-col': key, 'aria-roledescription'}, isCustom: bool, reset(): void, dropTarget: key|null }` — loads once (react-query key `['grid-layout', gridKey]`), saves with one PUT 600 ms after the last move, `reset` = DELETE + default order.
- `SortTh` gets `colProps` (spread on `<th>`), and shows a drop marker when `dropTarget === key`.

- [ ] Step 1: `columnOrder.test.js` — merge with stale + new keys; pinned stays; moveKey both directions; shiftKey stops at pinned and at ends.
- [ ] Step 2: run → FAIL; implement; run → PASS.
- [ ] Step 3: `useColumnOrder.test.jsx` (mock `gridLayoutApi`): default order without saved row; saved order applied; drag A onto C reorders and PUTs once after the timer; Alt+ArrowLeft on a header moves it one step toward the end (RTL); `reset` DELETEs and restores default.
- [ ] Step 4: implement hook + SortTh prop; run → PASS; existing `gridHooks.test.js` still PASS.
- [ ] Step 5: commit `feat(grid): per-user column order hook and draggable headers`.

### Task 3: `GridLayout` model + `/api/personal/grid-layouts/<grid>/`

**Files:** Modify `apps/personal/models.py`, `apps/personal/urls.py`; create `apps/personal/grid_layouts_api.py`, `apps/personal/migrations/0006_gridlayout.py`, `apps/tests/test_grid_layouts.py`; modify `apps/tests/security/baselines/open_to_all_staff.txt` (GET/PUT/DELETE lines + reason text mentions grid column order), `apps/tests/perf/budgets.py` (GET row).

**Interfaces — Produces:** `GridLayout(staff FK StaffProfile CASCADE, grid CharField(60, db_index), order JSONField(list), updated_at auto_now)`, `UniqueConstraint(staff, grid)`. GET → `{grid, order: [] }` (empty when none); PUT `{order}` → 200 same shape; DELETE → 204. Bad grid key → 400; bad order → 400.

- [ ] Step 1: tests: GET with no row = `{order: []}`; PUT then GET returns it; second user's GET is empty and PUT doesn't touch the first; invalid key `'A B'` → 400; order with 81 items / non-string / 41-char → 400; DELETE then GET empty; anonymous → 401; perf budget assert flat.
- [ ] Step 2: run (cleared, serial) → FAIL; implement model, migration, views, url; run → PASS; also `apps.tests.security.test_role_sweep` + the open-to-all-staff guard test.
- [ ] Step 3: commit `feat(personal): per-user grid column layouts API`.

### Task 4: Convert `/purchasing` grids

**Files:** Modify `frontend/src/pages/PurchasingDashboard.jsx` (4 tables: network ABC, by-branch, transfers, the 4th table), its local `SortTh`/resize code; test `frontend/src/pages/PurchasingDashboard.columns.test.jsx`; help `apps/help/content/purchasing.py`.

**Interfaces — Consumes:** Task 2 `useColumnOrder`, `SortTh colProps`. Grid keys: `purchasing.network`, `purchasing.branch`, `purchasing.transfers`, `purchasing.<4th>`.

- [ ] Step 1: test: network grid header order starts «كود», «الصنف»; a saved order from the mocked API is applied; column width state follows key after a move.
- [ ] Step 2: run → FAIL; convert each table to a `columns` array (`{key, label, field, align, width, title, cell(row)}`), widths keyed by column key (`colW[key]`), header via `ordered.map`, cells via `ordered.map`; «كود» before «الصنف». Exports untouched.
- [ ] Step 3: run → PASS; add help tip (drag a header to move a column, «استعادة الترتيب» resets) AR+EN, `updated`.
- [ ] Step 4: commit `feat(purchasing): draggable columns, code before name`.

### Task 5: Convert `/supply` tabs + procurement pages

**Files:** Modify the tables in `frontend/src/pages/SupplyPage.jsx`, `frontend/src/pages/supply/*.jsx` (data grids only — config/editor tables such as `ColumnMapper`, `AvailabilityControls` rule editors stay fixed and go in the guard baseline with a reason), `frontend/src/pages/Procurement{Margin,Optimization,History,Dashboard}Page.jsx`; tests per page (one header-order test each, mocked API); help in `apps/help/content/supply.py` / `procurement.py`.

- [ ] Step 1: per file: test asserting the default header order (code before name where both exist) and that a saved order is applied → FAIL.
- [ ] Step 2: convert as in Task 4 (grid key `supply.<tab>` / `procurement.<page>.<table>`); tables without sorting get `useSortableRows` headers.
- [ ] Step 3: run → PASS; help tip + `updated` per screen; commit per 3–4 files.

### Task 6: Unconverted-grid guard + docs

**Files:** Create `apps/tests/test_grid_columns_guard.py`, `apps/tests/baselines/grid_columns_pending.txt`; modify `docs/architecture/28_IN_APP_HELP.md`? (no) — add a short section to the spec "Status: wave 1 done".

**Interfaces:** Guard scans `frontend/src/**/*.jsx` (not tests) for files with `<table` and without `useColumnOrder`; each must be listed in the baseline (path + `# reason:` for fixed tables). NEW unlisted file → fail; STALE listed file that is now converted → fail.

- [ ] Step 1: write guard + generate baseline from the tree after Tasks 4–5; run → PASS; remove one converted file from baseline mentally verified by adding it back → STALE fail message.
- [ ] Step 2: commit `test(grid): baseline of grids not yet converted (waves 2–4)`.

### Task 7: Verify + PR
- [ ] Vitest (all), eslint, `vite build`; cleared serial backend run: `apps.tests.test_grid_layouts apps.tests.test_grid_columns_guard apps.tests.test_help apps.tests.security.test_role_sweep` + the open-to-all-staff test.
- [ ] Browser check on the dev server: `/purchasing` export menu fully visible above the grid at the left edge; drag «فجوة» before «مخزون», reload → kept; reset → default.
- [ ] Push branch, PR body (what changed, migration `personal 0006`, waves left), message the coordinator.
