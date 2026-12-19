# List cap and sticky bar fix — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lists stop hiding rows past the first 50, and the selection bar really stays in view.

**Architecture:** One opt-in server paginator is attached to the affected list views. One frontend hook
pages through them, and one footer says how many rows exist. The sticky fix removes the two scroll
containers in the page shell that never scroll.

**Tech Stack:** Django/DRF, React, @tanstack/react-query v5, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-17-table-ux-design.md` (behaviour 3 for the sticky bar). The row
cap has no spec: the owner chose "Fix first, own PR" on 2026-12-19.

## The two faults

**1. Rows are hidden.** `config/settings.py` uses DRF's stock `PageNumberPagination` (50 rows), which has
no `page_size` parameter. These screens ask for more, receive 50, and discard `count` and `next`:

| Screen | Call | Asks for | View |
|---|---|---|---|
| Transfers | `TransfersPage.jsx:207` | 500 | `TransferRequestViewSet` |
| In transit | `InTransitTab.jsx:1148` | 200 | `InTransitTransferViewSet` |
| Reservations board | `ReservationsKanban.jsx:366` | 500 | `ReservationViewSet` |
| Audit log, abuse flags | `AuditPage.jsx:159, 339` | 100 | `AuditLogViewSet`, `AbuseFlagViewSet` |
| Follow-ups | `FollowUpsPage.jsx:2162` | 100 | `FollowUpTaskViewSet` |
| /purchasing network | `PurchasingDashboard.jsx:559` | 200 | `AggregatedListView` |
| /purchasing branch | `PurchasingDashboard.jsx:720` | 200 | `MetricsListView` |
| /purchasing transfers | `PurchasingDashboard.jsx:865` | 300 | `TransferRecommendationListView` |

The owner was told about the first four. The others were confirmed while this plan was written.

**2. The selection bar does not stick.** `Layout.jsx` has `overflow-auto` on `<main>` and on the page
wrapper, inside a `min-h-screen` root. The root grows with its content, so the window scrolls and those
two boxes never do. `position: sticky` binds to the nearest of them and has no effect. A Chromium check
of the same layout (700 px window) put the bar at y=840 under a 70vh table and y=3552 under an uncapped
one. With the two classes removed it sat at y=670, in view. The sticky page headers (`sticky top-0` on
about 20 pages) fail for the same reason.

## Global Constraints

- The global default paginator is not changed: only the views in the table above opt in.
- `page_size` default 50, maximum 500. Filters, ordering, branch scope and permissions are unchanged.
- No SOFTECH read or write, no migrations, no change to what any action does.
- `POSOrderPage.jsx` and `pages/mobile/*` are not edited.
- Never label a count of loaded rows as a total.
- Help AR + EN for each changed screen, with `updated` set to the build date; tour and hint `text` ≤ 160.
- Backend tests: get a slot from the coordinator, run serially, never 01:45–03:00. Work in the worktree.

## Review Focus

1. **A row is added or moves between two page loads.** It may come back on both pages; it shows once.
2. **A background poll after «تحميل المزيد».** The loaded pages stay loaded; the list does not shrink.
3. **A filter change after loading three pages.** The new list starts from its first page.
4. **Ticks with more rows loaded.** Loading more keeps the ticks; the header box covers loaded rows only.
5. **A wide page with no scroll box of its own.** Its content stays reachable after the shell change.

---

### Task 1: Server honours the requested size

**Files:**
- Create: `core/pagination.py`
- Modify: `apps/transfers/views.py`, `apps/transits/views.py`, `apps/reservations/views.py`,
  `apps/audit/views.py`, `apps/followups/views.py`, `apps/purchasing/views.py` (views in the table)
- Modify: `apps/tests/perf/budgets.py`
- Test: `apps/tests/test_list_page_size.py`

**Interfaces:**
- Produces: `ListPagination(PageNumberPagination)` with `page_size = 50`,
  `page_size_query_param = 'page_size'`, `max_page_size = 500`.

- [ ] Write the failing test: for each view, create 60 rows, then assert `?page_size=500` returns 60
  results with `count == 60`, no parameter returns 50, and `?page_size=9999` is capped at 500 (patch
  `max_page_size` to 55 to prove the cap without 501 rows).
- [ ] Add a branch-scope case: a branch user asking for 500 reservations still sees only their branch.
- [ ] Run it and see the `page_size=500` cases fail with 50.
- [ ] Add the class and set `pagination_class = ListPagination` on the nine views.
- [ ] Every ordering used with paging needs a unique last key. Use `StableOrderingMixin` where a view lacks
  one. `FollowUpTaskViewSet` sorts in `get_queryset`, so append `id` there instead.
- [ ] Add a `BUDGETS` row and `assert_budget` test per list that has none. Query count must stay flat as
  rows grow; fix any per-row query found, because 500 rows make it ten times dearer.
- [ ] Run the tests, then commit `fix(lists): server honours page_size up to 500 on nine lists`.

### Task 2: Frontend loads and counts honestly

**Files:**
- Create: `frontend/src/hooks/usePagedList.js`, `frontend/src/components/ListCount.jsx`, and a test for each
- Modify: the six screen files in the table, and their help in `apps/help/content/`

**Interfaces:**
- Produces: `usePagedList({ queryKey, fetchPage, pageSize, getKey, ...queryOptions })` →
  `{ rows, total, hasMore, loadMore, isLoadingMore, ...query }`. It wraps `useInfiniteQuery`;
  `fetchPage(page)` resolves to the DRF body `{ count, next, results }`. `rows` is de-duplicated by `getKey`.
- Produces: `<ListCount shown total hasMore onMore busy />` → «المعروض 500 من 1,240» and «تحميل المزيد».

- [ ] Write failing tests: the hook's Review Focus 1–3; the footer shows no button when all rows are loaded.
- [ ] Build both, then convert the screens. Keep each screen's poll interval, filters and `pageSize`.
- [ ] Transfers header and board column counts: use `total` for the overall number. While `hasMore` is
  true, the per-status numbers read «… من المعروض».
- [ ] `ReservationsKanban` writes its cache optimistically as a flat array: update it to the paged shape,
  and test that a failed status change rolls the card back.
- [ ] Review Focus 4: test on `InTransitTab` that ticks survive `loadMore`.
- [ ] Update the help, run vitest, lint and build, then commit `fix(lists): show how many rows exist, load more`.

### Task 3: Sticky works inside the shell

**Files:**
- Modify: `frontend/src/components/Layout.jsx:376, 445` (remove `overflow-auto` from both)
- Test: `frontend/e2e/sticky-shell.spec.js`

- [ ] Write the failing Playwright test with mocked API routes, at 1280×700. On a long selection list, tick
  a row and scroll to the middle: the bar's bottom edge is within the window. On `/transfers`, scroll:
  the page header stays at the top.
- [ ] Remove the two classes and see it pass.
- [ ] Find every `<SelectionBar` whose ancestors include `overflow-hidden` or `overflow-auto`. Those still
  trap the bar, so change `overflow-hidden` cards to `overflow-clip`, or move the bar outside the box.
- [ ] Review Focus 5: open each route at 1280 px and list those where the document becomes wider than the
  window. Give each one its own `overflow-x-auto` wrapper.
- [ ] Compare screenshots before and after on the POS order screen, reservations board, invoices, shortage
  and item intelligence. They use `h-full` or sticky parts and are the likeliest to shift.
- [ ] Commit `fix(shell): selection bars and page headers stick`.

### Task 4: Checks and PR

- [ ] With a coordinator slot: the new tests, `test_help`, the perf budgets, then the security sweep.
- [ ] Full vitest, lint, build; whole-branch review; one fix wave.
- [ ] Open the PR. State plainly that the sticky bar from PRs 341 and 345 did not stick until this fix.
