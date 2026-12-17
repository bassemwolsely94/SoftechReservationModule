# Grid columns (sort + drag order) and floating menus — design

Owner request 2026-12-17 (screenshots of `/purchasing`). Decisions taken in chat the same day.

## Why
- Staff want every data grid sortable by any column, and want to arrange the columns themselves
  (drag a header), so each person sees the order they work in.
- Dropdowns such as «تصدير» on `/purchasing` open *under* the grid and run off the screen edge: the
  header that holds them is `sticky z-10`, a stacking context the grid's own sticky header paints over.
  The same build (an `absolute` panel inside a `relative` wrapper) is used by ~15–25 menus.

## Goals
1. One shared floating panel (`Popover`) that every dropdown uses: drawn in a portal on `document.body`,
   `position: fixed` from the anchor's rectangle, flips above / to the other side when there is no
   room, clamps to the viewport, closes on outside click / Escape / scroll of the anchor's page,
   keeps focus inside while open. Replace the existing hand-built dropdowns with it.
2. Column order per user per grid, changed by dragging a header (and by keyboard: Alt+← / Alt+→ on a
   focused header), with «استعادة الترتيب» to go back to the default. Sorting stays as today
   (`SortTh` + `useSortableRows` / `useServerSort`); grids without it get it while converted.
3. Default rule for item grids: **«كود» first, «الصنف» immediately after it** (reading right-to-left),
   always adjacent. Dragging moves them separately if the user wants.

## Non-goals / anti-goals
- No change to what data a grid returns, to its filters, totals or exports (exports keep their fixed
  column order — the owner's Excel/Power Query files depend on it).
- No column hiding in this round (can come later on the same layout row).
- No new popups for common actions (CLAUDE.md rule 11); the reset is one small link in the header.

## Approaches considered
- **A. Column list per table + shared header (chosen).** Each table declares
  `columns = [{key, label, sort, cell, …}]` and renders headers and cells by mapping the ordered list.
  A shared `useColumnOrder(gridKey, columns)` hook and `<GridHead>` header do drag, keyboard move,
  reset and persistence. Works with both client and server sorting and keeps each table's own features
  (keyboard grids, sticky columns, totals row). Cost: every table is touched once.
- B. Move everything to the generic `DataTable`. Loses per-table features; bigger rewrite. Rejected.
- C. Reorder cells in the DOM after render. Fights React, breaks keyboard grids. Rejected.

## Saving the order (owner: per user, on the server)
- New model `apps.personal.GridLayout(staff, grid, order JSON, updated_at)`, unique `(staff, grid)`.
- `GET / PUT / DELETE /api/personal/grid-layouts/<grid>/` — own row only (the `personal` prefix is
  already EXEMPT as own-data, like saved views). `grid` must match `^[a-z0-9_.-]{1,60}$`; `order` is a
  list of ≤ 80 strings of ≤ 40 chars. No data, no rights: unknown keys are ignored on the screen.
- The screen merges: saved keys first in saved order, then any column added since (at its default
  place), dropping keys that no longer exist. Writes are debounced (one PUT after the drag ends).

## Rollout (owner: waves, busiest first — one PR each, merged by the coordinator)
- **Wave 1:** shared `Popover` + all existing dropdowns switched; `useColumnOrder` + `GridHead` +
  GridLayout API; convert `/purchasing` (all tabs) and the supply / procurement grids.
- Wave 2: sales, stock, expiry / batches, transfers, demand / shortage.
- Wave 3: insurance, finance, HR, delivery, call center, CRM.
- Wave 4: the remaining small tables (settings, admin lists).
A guard test lists grids not yet converted (a shrinking baseline, like the role-literal guard).

## Left to the builder
Exact drag visuals (a grab handle on hover, a drop marker line), the debounce time, and which
columns are pinned (a row's checkbox / action column never moves).

## Checks
Vitest for the hook (merge rules, keyboard move, reset), the Popover (placement, flip, clamp, close),
and each converted page; Django tests for the API (own row only, validation, other user's grid is
invisible); help text for each converted screen; perf budget row for the GET.
