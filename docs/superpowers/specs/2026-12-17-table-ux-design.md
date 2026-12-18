# Table & workflow UX — design

Date: 2026-12-17 · Status: draft for owner approval · Follows: grid columns waves 1–4
(`2026-12-17-grid-columns-and-popovers-design.md`).

## 1. Why

Staff lose their place in long tables. The case the owner hit is on /purchasing → transfers. They
approve or reject a recommendation, the list refreshes, the row vanishes (the list is filtered to
«انتظار»), rows slide up, focus is lost, and they have to find their spot again. More generally,
each of the ~20 screens with selection built its own select-all and its own rules for what happens
after an action. Long tables scroll inside boxes inside a scrolling page, and every row is drawn
however many there are.

The owner wants one predictable, fast way of working through any list:
- tick and act without hunting;
- keep your place;
- get to the next task in fewer steps.

All seventeen behaviours below were confirmed one by one, as before/after pairs.

## 2. Goals, non-goals, anti-goals

**Goals:** the 17 behaviours in §4, the same on every screen they apply to, rolled out in waves
(busiest screens first), with /purchasing transfers fixed in wave 1.

**Non-goals:**
- New business actions.
- Any change to what the server decides: totals, statuses, permissions.
- Mobile pages (pages/mobile/*), which keep their own touch layouts.

**Anti-goals (it has failed if any of these happen, even if it "works"):**
- **An action happens the user didn't mean.** For example, Enter approving the wrong row after focus
  moves, or "select all 900" acting on rows the user never saw without saying so.
- **The UI gets louder.** No new popups or modals for common actions (project rule 11). Messages are
  quiet, in-page, and dismiss themselves.
- **The frontend decides business outcomes.** "Undo" must be a real server request through the
  existing API, never a local hide (project rule 7).
- **Something near POS checkout changes.** POSOrderPage cart, tender and receipt tables stay as they
  are (CLAUDE.md: stop and ask before checkout).
- **Working screens get rewritten.** Screens gain shared pieces; they are not rebuilt.

## 3. Approach (chosen by the owner)

| Option | What it means | Decision |
|---|---|---|
| **A. Shared pieces, then screens in waves, busiest first** | Build a few small reusable hooks and components once, then convert screens in waves (same pattern as the column waves, with a guard test listing screens still pending). | **Chosen** |
| B. One new standard grid, every screen moved onto it | Most uniform, but it rewrites 100+ working screens: high regression risk and slow. | Rejected |
| C. Fix /purchasing transfers only, unify later | Fastest for one screen, but keeps the inconsistency the owner wants removed. | Rejected |

## 4. Behaviours (each confirmed by the owner)

### Core: selection, place, long tables (1–8)

1. **Select all, one behaviour everywhere**
   - Header tick box is tri-state: ☐ none, ▣ some, ☑ all.
   - A selection bar reads «40 محدد من 900» and offers «إلغاء التحديد».
   - «تحديد الكل (900)» appears only where the bulk action accepts "everything matching the current
     filter" on the server. Otherwise the bar offers «تحديد الظاهر» (the loaded rows) and says how
     many rows that is.
   - Ctrl+A in keyboard grids keeps meaning "the visible rows".

2. **Range select**
   - Shift+click ticks every row between the last ticked row and this one.
   - Shift+↑/↓ extends the range from the keyboard.
   - Ranges follow the rows as currently sorted and filtered.

3. **Sticky selection bar**
   - While anything is ticked, a slim bar is pinned to the bottom of the table's visible area.
   - It holds the count, the screen's bulk actions and «إلغاء التحديد».
   - It replaces top-of-table action buttons that scroll out of view.

4. **After a bulk action, the same rules everywhere**
   - Rows that succeeded are unticked and shown as acted (see 8).
   - Rows that failed stay ticked and show the server's reason on the row.
   - The scroll position is kept.

5. **One scrollbar**
   - List screens give the table the remaining screen height.
   - The header row stays visible (sticky), and only the table body scrolls.
   - No table inside a box inside a scrolling page.

6. **Long tables stay fast**
   - Above a threshold (proposed: 300 rows), only the rows on screen are drawn.
   - Below the threshold, all rows are drawn: printing and the browser's Ctrl+F keep working on
     normal-size lists.

7. **Your place is kept**

   | Event | Behaviour |
   |---|---|
   | Background refresh, an action on a row, a run finishing | The row the user was looking at stays at the same height on screen. «جارٍ التحديث» shows outside the rows, so it never pushes them. |
   | Sort or filter change | Goes to the top on purpose, with a short note («مرتب حسب …» / «فلتر جديد»). |
   | Back from a detail page or another tab | Restores the previous scroll position and the active row. |

8. **A row you act on stays put** (approve, reject, mark done…)
   - The row stays where it is, faded, with its result («✓ تمت الموافقة» / «✗ مرفوض») and «تراجع».
   - Focus jumps to the next actionable row itself, with no button pre-selected. **A** approves and
     **R** rejects the focused row (by `event.code`, so it works on the Arabic layout). Enter does
     nothing there, so a stray key never acts. Owner decision 2026-12-17.
   - The row only leaves the list when the user changes a filter, presses «تحديث», or returns to the
     tab.
   - «تراجع» sends a reverse request to the server. If the server refuses, the row shows the reason.
     Which reverses exist is a server rule (see §8).

### Getting to the task faster (9–17)

9. **Saved views on every list screen**
   - A view is filters + sort + column order, saved with a name.
   - One view can be the user's default, so the screen opens that way.
   - Extends the existing `useSavedViews` (on 7 screens today).

10. **Filters survive reload**
    - List filters live in the page address (URL search params) on every list screen.
    - Back, reload and a shared link keep them. About 34 screens do this today.

11. **Quick-view side panel**
    - Clicking a row opens its detail in a side panel over the list. The list doesn't move.
    - ↑/↓ moves to the next row's detail; Esc closes the panel.
    - Screens with a full detail page keep it, reachable from the panel.

12. **Undo after actions, one message style**
    - One quiet message style in the bottom corner for all screens.
    - Actions the server can reverse get «تراجع» for about 8 seconds.
    - Replaces the ~40 screen-specific message styles.

13. **Shortcut sheet**
    - «?» on any screen shows that screen's keys (grid keys, column moves, screen-specific keys).
    - It is built from what each screen registers, not written by hand per screen.

14. **Unsaved-changes guard on every form**
    - Leaving a form with unsaved edits shows an in-page bar: «تغييرات غير محفوظة — حفظ / تجاهل».
    - Not a browser popup. Two screens have a guard today.

15. **Recent and pinned screens in Ctrl+K**
    - The existing command palette opens with the user's last 5 screens and their pinned screens.
    - Typing jumps to them.
    - Recents and pins are saved per user on the server (like column order).

16. **Helpful empty tables**
    - Shows «0 نتائج — 3 فلاتر مفعّلة» with «مسح الفلاتر», not a bare "no results".

17. **Row density**
    - A compact/comfortable switch, saved per user, so more rows fit on one screen.

## 5. Constraints (from CLAUDE.md and the existing code)

- **Backend owns business rules.** Bulk "all matching" actions, undo/reverse requests, and saved
  views/recents/pins are server endpoints with server-side permissions (MatrixPermission), audit,
  module access mapping, and perf budget rows, as the security definition of done requires.
  Per-user preferences follow the `apps.personal.GridLayout` pattern (own row only).
- **Help:** every changed screen gets its help updated (AR + EN), its `updated` date bumped, and its
  `data-tour` anchors kept. The wave 3–4 lesson: run `apps.tests.test_help` before each PR.
- **Guard test:** a pending-screens baseline per behaviour group (like `grid_columns_pending.txt`).
  It only shrinks; screens left out on purpose carry a `# reason:` line.
- **Untouched:** POS checkout files (`POSOrderPage.jsx` cart/tender/receipt) and `pages/mobile/*`.
- **Reuse, don't replace:**
  - `useGridKeyboard` (47 grids), `useColumnOrder`, `useSortableRows` / `useServerSort`;
  - the shared `Popover`, `useSavedViews`, `CommandPalette`;
  - the existing drawers (`CustomerDrawer`, `StockLookupDrawer`).
- **Calm UI:** no new modals for common actions; messages auto-dismiss; RTL first.
- **Tests:** each shared piece has unit tests, and each converted screen has a test for its default
  behaviour plus one acted-row/selection case.

## 6. Waves (busiest first)

1. **Wave 1: /purchasing transfers, end to end.**
   - Selection piece, "keep my place" piece and acted-row piece (1–4, 7, 8).
   - Plus the one-scrollbar layout (5) on /purchasing.
   - This fixes the owner's exact problem and proves the pieces.
2. **Wave 2: the other ~20 selection screens.**
   - Demand, shortage, insurance claims/detail, reservations, approvals, GL journal/period
     close/exceptions, follow-ups, dispatch, discount alignment, devices, incentives, invoices,
     notifications, reconciliation, availability inbox, in-transit, replication audit.
   - Server "all matching" bulk endpoints are added where the action already exists in bulk.
3. **Wave 3: long tables and keyboard grids.**
   - One scrollbar plus drawing only on-screen rows (5, 6), and keep-my-place (7) on the 47
     keyboard grids and the other long lists.
4. **Wave 4: getting there faster.**
   - Saved views (9), filters in the address (10), empty states (16), density (17).
5. **Wave 5: panels and messages.**
   - Quick-view panel (11), undo messages (12), shortcut sheet (13), unsaved guard (14), Ctrl+K
     recents/pins (15).

Each wave is its own PR with a whole-branch review. The owner approves each merge.

## 7. Left to the builder

- Exact hook/component names and file layout (following `useColumnOrder` / `SortTh` style).
- The windowing library: `@tanstack/react-virtual` is the natural fit with react-query; adding the
  dependency is a builder call.
- The exact row threshold for windowing (300 proposed), tuned on real screens.
- How each screen's bulk endpoint accepts "all matching", reusing the screen's existing filter
  parameters.
- Visual details of the bar, the faded row and the message: same tokens as the current theme.

## 8. Builder check — owner decisions and design calls

### Owner decisions (2026-12-17)
- **Audited undo for transfer recommendations.** The server gains two reverse moves:
  approved → pending and rejected → pending.
  - Allowed for the person who made the decision, or a supervisor (server-side permission).
  - Only within a short window after the decision (proposed 10 minutes; the owner may change it).
  - Never once the recommendation is executed or has led to any SOFTECH write (ISR, transfer
    writer). Those stay final.
  - Every undo is audited: who, when, from/to status, and the original decision.
  - Other screens get «تراجع» only where their server already allows the reverse, or after the owner
    approves a reverse step for that screen in its wave.
- **Focus after an action** lands on the next row with no button pre-selected; A / R act; Enter
  does nothing (behaviour 8).

### Design calls (decidable without changing what gets built; the owner may overrule)
- **Wave 1 scope:** /purchasing transfers has no row ticks today and only per-row actions. Wave 1
  there delivers 5, 7 and 8 plus the audited undo. The selection pieces (1–4) debut in wave 2 on a
  screen that already has selection and bulk actions, so wave 1 adds no new bulk action.
- **Saved views and columns:** a view stores column order only when it is the user's own. Opening a
  shared (role) view applies its filters and sort but never changes the user's own column layout.
- **Address vs default view:** filters in the address (a link or reload) win over the user's default
  view. The default view applies only when the address carries no filters.

- **Selection scope:** ticks survive scrolling, and loading more rows, but a filter change clears
  them, with a note «تم إلغاء التحديد بعد تغيير الفلتر». This avoids acting on rows the user can no
  longer see.
- **Where the acted row's result lives:** a client-side "acted" list keyed by row id, kept until the
  next list reset (filter change, «تحديث», tab return). The server's status is still the truth: when
  the refreshed row comes back with a different status than the local mark, the server's status wins.
- **Keep-my-place mechanism:** before a refetch, record the first visible row's key and its offset
  from the top; after render, scroll so that row sits at the same offset. If that row is gone, use
  the nearest surviving row.
- **Back-navigation restore:** scroll position and active row are kept per screen and filter set in
  sessionStorage, not on the server.
- **Mobile and print:** windowing (6) is off for print views and on pages/mobile/*.
