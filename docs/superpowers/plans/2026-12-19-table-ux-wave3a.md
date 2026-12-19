# Table UX Wave 3a — One Scrollbar and Keep Your Place — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On every main list, only the table scrolls, and a refresh, an action or coming back never loses
the user's row.

**Architecture:** One hook, `useListBox`, joins the existing `useFillHeight` and `useKeepPlace` and allows
for the pager and selection bar under the table. Screens adopt it on the box they already have. Two shared
tables (tax `Grid`, `DataTable`) adopt it once, as an option.

**Tech Stack:** React, @tanstack/react-query v5, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-17-table-ux-design.md`, behaviours 5 and 7, and §8.

**Depends on:** `2026-12-19-list-cap-and-sticky-fix.md`, merged first. It changes six of these screens and
the page shell that the height calculation relies on.

## What exists today

- `index.css:476` already caps every table box at `100dvh - 12rem` with a sticky header. The fault is the
  second scrollbar: the box scrolls inside a page that also scrolls.
- `useFillHeight` and `useKeepPlace` run only on the three /purchasing grids.
- `useFillHeight` reads the box's top relative to the window, so it is wrong if the page is scrolled when it
  measures. It also ignores anything below the box.
- `useKeepPlace` restores the scroll position but not the active row.

## Decisions

**Owner, 2026-12-19:** two PRs. 3a is this plan. 3b, drawing only on-screen rows, gets its own plan after
3a merges.

**Design calls (the owner may overrule):**
- A list shorter than the space takes only the height it needs (`max-height`, not `height`).
- Pages with several stacked tables keep page scroll, because no single table can own the screen: tax
  document detail, receipts and codes, Exception Center, PIC analytics Numbers, daily count, code maps,
  period close.
- Card and entry screens are left alone: invoice lines, SOFTECH-style invoice grid, shortage items,
  pack/prepare panels, branch requests.
- Reconciliation candidates (div rows, up to 500) move to 3b, which needs a different approach for them.
- If less than 280 px is left under the filters, the table takes 280 px and the page scrolls.

## Global Constraints

- Frontend and help only: no server, payload, permission, writer or migration change.
- Ticks, acted rows, keyboard keys, column order and sort behave as before.
- One scroll container per list, and it is the element holding the `useGridKeyboard` ref where there is one.
- `resetKey` is the same value the screen already gives `useRowSelection` or `useActedRows`.
- `persistKey` is `<module>.<list>`, unique across the app. Only row keys and offsets are stored, never names
  or phone numbers.
- «جارٍ التحديث» shows outside the rows.
- `POSOrderPage.jsx` and `pages/mobile/*` are not edited. No new modals.
- Help AR + EN per changed screen, `updated` set to the build date; tour and hint `text` ≤ 160.

## Review Focus

1. **First tick makes the selection bar appear.** The box shrinks to make room; the row just ticked does not
   move and is not covered.
2. **A menu or picker opened on the last visible row.** It is fully visible, not clipped by the box.
3. **Back after the saved row has left the list.** The list opens at the top, with no error and no jump.
4. **Filters wrap to a second line, or a banner appears.** The box resizes; no second scrollbar.
5. **Printing a long list.** Every row prints, as today.

---

### Task 1: The shared hook

**Files:**
- Create: `frontend/src/hooks/useListBox.js`, `frontend/src/hooks/useListBox.test.jsx`
- Modify: `frontend/src/hooks/useFillHeight.js`, `useKeepPlace.js`, `useGridKeyboard.js`, and their tests
- Modify: `frontend/src/index.css` (print rule)

**Interfaces:**
- Produces: `useListBox({ boxRef, rows, getKey, resetKey, persistKey, active, setActive })` →
  `{ boxProps: { ref, style, 'data-list-box': persistKey }, footerRef, resetNote }`. `footerRef` goes on the
  element under the box that holds the pager and selection bar.
- Produces: `useGridKeyboard().rowProps(r)` also returns `'data-row-key': String(getKey(r))`.

- [ ] Write failing tests: the measurement adds `window.scrollY`; the footer's height is subtracted; a
  `ResizeObserver` on the box's parent and footer re-measures, and its absence in jsdom does not throw.
- [ ] Write failing tests: the active row is saved with the place and restored once; Review Focus 3.
- [ ] Implement. Keep /purchasing working through its current calls, then move it to `useListBox`.
- [ ] Add `[data-list-box]` to the print rule with `max-height: none !important` (the height is inline).
- [ ] Playwright: Review Focus 1, 4 and 5 on /purchasing transfers.
- [ ] Commit `feat(ux): useListBox — one scrollbar that keeps your place`.

### Task 2: The two shared tables

**Files:** `frontend/src/pages/taxinvoicing/ui.jsx`, `frontend/src/components/DataTable.jsx`, their tests, and
the screens that opt in.

**Interfaces:**
- Produces: `Grid` and `DataTable` accept `listBox={{ persistKey, resetKey }}`. Absent means no change.

- [ ] Test first: without the prop the markup is unchanged; with it, rows carry keys and the box is fitted.
- [ ] Opt in single-main-list tabs only: tax Documents, Items, Claims, Exceptions, Queue. For `DataTable`,
  opt in only where it is the last block on the page, replacing its fixed `maxHeight`.
- [ ] Commit `feat(ux): tax Grid and DataTable can own the screen`.

### Task 3: Daily operations lists

Transfers, In transit, Reservations list, Demand, Follow-ups, Missed sales, Approvals, Audit log, Customers,
Insurance claims list.

- [ ] Per screen, in order: write the test (box fitted; a refetch keeps the anchor row; a `resetKey` change
  goes to the top), convert, update the help.
- [ ] Transfers, In transit, Audit and Demand poll every 30–120 s: test that a poll does not move the row.
- [ ] Commit per three or four screens: `feat(ux): wave 3a — daily lists keep your place`.

### Task 4: Stock, supply and money lists

Return window, Near expiry, Receipt check, Availability inbox, ISR lines, Dead stock, Discount alignment, GL
journal, GL exceptions, GL parties, Reconciliation exceptions, Stock-audit findings.

- [ ] Same three steps per screen.
- [ ] Availability inbox, ISR lines and Discount alignment have their own fixed height: replace it.
- [ ] Journal, exceptions and parties load 100 more at a time: test that «تحميل المزيد» keeps the place.
- [ ] Rows that open a detail line: the key goes on the main row only, and opening one does not scroll.
- [ ] Commit `feat(ux): wave 3a — stock, supply and money lists keep your place`.

### Task 5: Remaining single lists

Marketplace listings and orders, RPA jobs, discovery and remainders, devices, HR employees, counselling, PIC
table, and the insurance claim's billing, roster and name-review tabs.

- [ ] Same three steps per screen. Devices and HR employees have inputs inside rows: test that text being
  typed survives a refetch.
- [ ] Review Focus 2: check each screen with a menu or picker in its rows (devices, listings, roster).
- [ ] Commit `feat(ux): wave 3a — remaining lists keep your place`.

### Task 6: Guard, checks and PR

**Files:** `apps/tests/test_list_box_guard.py`, `apps/tests/baselines/list_box_pending.txt`

- [ ] Guard, same shape as `test_selection_guard.py`: a non-test, non-mobile `.jsx` that calls
  `useGridKeyboard(` or `useRowSelection(` must use `useListBox` or `listBox=`, or be listed with a
  `# reason:`. The stacked, card and 3b screens above are the starting list. It only shrinks.
- [ ] Assert every `persistKey` is unique.
- [ ] With a coordinator slot: the guards and `test_help`. No server code changes, so no security sweep.
- [ ] Full vitest, lint, build; the Playwright checks; a screenshot pass at 1366×768 and 1920×1080.
- [ ] Whole-branch review, one fix wave, then the PR.

## Wave 3b, for later

Draw only on-screen rows above about 300. Lists with evidence that they can pass it: near expiry and return
window (no server cap), receipt check (2000), discount alignment (3000), ISR lines (500), reconciliation
candidates (500), the three GL lists (no ceiling), and the lists that can now load 500 or more. Arrow keys,
`useKeepPlace` and Shift ranges all look up drawn rows, so 3b starts there.
