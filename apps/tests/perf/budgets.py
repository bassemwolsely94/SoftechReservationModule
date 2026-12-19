"""
Query budgets per guarded endpoint (performance stage 1, design
docs/superpowers/specs/2026-11-19-performance-boost-design.md §4 and §6 Stage 1).

`ceiling` = the most SQL queries one call may run in the budget test. It is "measured on the date in
`note` + a small margin", not a goal: Stage 3 lowers the ceilings as the screens get faster.
`kind` maps to the speed target the route is measured against on the VPS (wall time is not asserted
in CI): poll ≤ 300 ms, list ≤ 800 ms, report ≤ 2 s, track ≤ 100 ms (p95 at 40 users).

Every new list / report endpoint gets a row here and a test in apps/tests/perf/ (CLAUDE.md, definition
of done item 9).
"""
from typing import Literal, NamedTuple


class Budget(NamedTuple):
    kind: Literal['poll', 'list', 'report', 'track']
    ceiling: int
    note: str


TARGET_MS = {'poll': 300, 'list': 800, 'report': 2000, 'track': 100}

BUDGETS: dict[str, Budget] = {
    # ── polled by every open screen ──────────────────────────────────────────────
    'notifications/': Budget('poll', 4, 'measured 2 on 2026-11-19'),
    'notifications/category-counts': Budget('poll', 4, 'measured 2 on 2026-11-19'),
    'notifications/?view=action': Budget('poll', 4, 'C26 2026-11-20: the bell default; same scan as the '
                                                    'list + a type filter (+ auth)'),
    'sync/status': Budget('poll', 5, 'measured 3 on 2026-11-19'),
    'sync/freshness': Budget('poll', 8, 'measured 47 on 2026-11-19; 5 core queries after Stage 3 (+ auth)'),
    'dashboard/summary': Budget('poll', 12, 'measured 34 on 2026-11-19; 8 core queries after Stage 3 (+ auth)'),
    # ── lists and search ─────────────────────────────────────────────────────────
    'reservations': Budget('list', 11, 'measured 9 on 2026-11-19'),
    'customers': Budget('list', 9, 'measured 7 on 2026-11-19 (pharmacist, branch-scoped, phone masking)'),
    'customers?search': Budget('list', 9, 'measured 7 on 2026-11-19'),
    'items?search': Budget('list', 8, 'measured 6 on 2026-11-19'),
    'search/universal': Budget('list', 20, 'measured 18 on 2026-11-19'),
    'supply/cases': Budget('list', 7, 'measured 5 on 2026-11-19'),
    'pos-orders': Budget('list', 9, 'measured 7 on 2026-11-19'),
    'pos-orders/missed-sales': Budget('list', 12, 'C28, 2026-11-20: first ceiling (pos-orders 9 + the '
                                                  'bought-in-cart order + its lines prefetch + the matrix '
                                                  'check); lower it to CI\'s measure + 2'),
    'insurance/claims': Budget('list', 10, 'measured 8 on 2026-11-19'),
    'insurance/claims/softech-lineedit/runs': Budget('list', 15, 'line-edit runs, 2026-12-02: measured 13 (claim get_object + '
                                                                   'runs + prescriptions map (+ auth)'),
    'insurance/claims/reallocation-report': Budget('report', 30, 'finance re-allocation workbook, 2026-12-02: '
                                                                   'measured 28 flat (12→36 rows) — one bulk query per lookup, '
                                                                   'never per row'),
    'softech_parallel_gates': Budget('list', 6, 'Task 7, 2026-12-16: measured 4 (gates + live branches + auth) flat; ceiling = measured + 2'),
    'softech_parallel_parity': Budget('list', 5, 'Task 7, 2026-12-16: measured 3 flat; ceiling = measured + 2'),
    'purchasing/metrics': Budget('list', 7, 'measured 5 on 2026-11-19'),
    # list-cap fix, 2026-12-19: these lists honour ?page_size= up to 500 (core/pagination.py); ceilings = measured + 2
    'transfers': Budget('list', 10, 'measured 8 → 7 (flat) at page_size=500 (auth + scope + count + page + items prefetch)'),
    'transits': Budget('list', 7, 'measured 5 flat at page_size=500'),
    'audit/logs': Budget('list', 6, 'measured 4 flat at page_size=500'),
    'audit/flags': Budget('list', 6, 'measured 4 flat at page_size=500 (after joining staff__branch: was +1 query per row)'),
    'followups/tasks': Budget('list', 10, 'measured 8 flat at page_size=500, every relation the card reads set per row (customer, item, call list, demand record, pinner, assignee, assignment)'),
    'purchasing/transfer-recs': Budget('list', 10, 'measured 8 flat at page_size=500'),
    'forecasting/kpi-board': Budget('report', 18, 'KPI board snapshot, 2026-12-14: fixed reads (sync time, '
                                                  'rollups, branches, targets, order, call-center crew) '
                                                  '+ auth; not measured locally — CI first run'),
    'purchasing/filter-options': Budget('list', 14, 'measured 12 on 2026-11-19'),
    'delivery/payouts/rides': Budget('list', 12, 'C22, 2026-11-20: estimate (scope + count + one joined page); '
                                                 'set from the first CI run'),
    'delivery/payouts/periods': Budget('list', 12, 'C22, 2026-11-20: estimate (scope + count + one joined page); '
                                                   'set from the first CI run'),
    'personal/saved-views': Budget('list', 6, 'C23, 2026-11-20: own + role-shared views in one query (+ auth); '
                                              'not measured locally yet — CI first run'),
    'personal/grid-layouts': Budget('list', 6, 'grid columns wave 1, 2026-12-17: one own-row read (+ auth); '
                                               'read once per grid on open; not measured locally — CI first run'),
    'purchasing/phantom/monthly': Budget('list', 8, 'C30, 2026-11-20: one item query (+ auth); not measured '
                                                    'locally (shared PC), CI is the first run'),
    'purchasing/aggregated': Budget('list', 9, 'C16 2026-11-20: not measured yet (CI first run); '
                                               'the cover limit is read once per response, not per row'),
    'delivery/stuck-orders': Budget('list', 14, 'C21, 2026-11-20: 3 settings + count + one joined page '
                                                '(+ auth); first measured in CI'),
    'qa/fridge-readings': Budget('list', 12, 'C31, 2026-11-20: page + count, fridge/recorder joined (+ auth); '
                                             'first measured in CI'),
    'finance/gl/exceptions/mixed-patterns': Budget('list', 9, 'measured 7 on 2026-11-20'),
    'hr-attendance-lg-devices': Budget('list', 5, 'HR Linked Gates task 7, 2026-11-20: measured 3 (access + one joined '
                                                  'device query); CI confirms'),
    'bi/topups': Budget('list', 8, 'BI S1 T7, 2026-12-03: measured 6 (auth + grant + one joined top-up query)'),
    'bi/grants': Budget('list', 10, 'BI final wave, 2026-12-04: auth + grant + manager check + one joined grant '
                                   'query; not measured yet (no-tests window), set from the first run'),
    'bi/lines': Budget('list', 12, 'BI final wave, 2026-12-04: auth + grant + lines + 4 used-line id sets; '
                                  'not measured yet (no-tests window), set from the first run'),
    'bi/branch-history': Budget('list', 8, 'BI final wave, 2026-12-04: auth + grant + one joined query; '
                                           'not measured yet (no-tests window), set from the first run'),
    'bi/reference-plans': Budget('list', 8, 'BI final wave, 2026-12-04: auth + grant + one query; '
                                            'not measured yet (no-tests window), set from the first run'),
    'bi/facilities': Budget('list', 9, 'BI S2 T6, 2026-12-05: measured 7 (auth + grant + facilities + one DISTINCT ON latest-month query)'),
    'bi/loan-outflows': Budget('list', 8, 'BI S2 T6, 2026-12-05: measured 6 (auth + grant + one loans query)'),
    'bi/cash': Budget('report', 48, 'FRD-1 2026-12-16: measured 45 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S2 T6, 2026-12-05: measured 41, flat in rows (auth + grant + 2 official grids + 13 month-end '
                                 'figure reads + official half/year figures); GL-closed months add the GL statement reads'),
    'bi/ratios': Budget('report', 51, 'FRD-1 2026-12-16: measured 48 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S2 T6, 2026-12-05: measured 44, flat in facilities and months (grids shared with the '
                                  'cash history, one facility + one facility-month query)'),
    'bi/plans': Budget('list', 8, 'BI S3a T6, 2026-12-07: measured 6, flat in plans (auth + grant + one plans query annotated with the last run time; never builds the inputs)'),
    'bi/plan-detail': Budget('report', 67, 'FRD-1 2026-12-16: measured 64 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S3a T6, 2026-12-07: measured 57, flat in assumptions and events (auth + grant + plan + one full inputs build for is_current + opening/assumption/event lists)'),
    'bi/plan-results': Budget('report', 58, 'FRD-1 2026-12-16: measured 55 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S3a T6, 2026-12-07: measured 49, flat in the horizon (12→48 months; auth + grant + plan + the one stored run row + one inputs build for is_current)'),
    'bi/plan-shifts': Budget('report', 12, 'BI S3b T7, 2026-12-13: measured 10, flat in assumptions, events and horizon (12→24 months; auth + grant + plan + two shift reads); the engine re-runs in memory'),
    'bi/plan-stress-scenarios': Budget('report', 60, 'FRD-1 2026-12-16: measured 57 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S3b T7, 2026-12-13: measured 52, flat in assumptions, events and horizon (12→24 months; auth + grant + plan + one inputs build for the draft digest and is_current + the run rows); the engine re-runs in memory'),
    'bi/plan-stress-sweep': Budget('report', 58, 'FRD-1 2026-12-16: measured 55 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S3b T7, 2026-12-13: measured 50, flat in assumptions, events and horizon (12→24 months; auth + grant + plan + one inputs build + the run rows); the engine re-runs in memory'),
    'bi/plan-stress-grid': Budget('report', 58, 'FRD-1 2026-12-16: measured 55 (+1 query per shown year: SOFTECH-cost-missing months, actuals.cost_missing_months); was: BI S3b T7, 2026-12-13: measured 50, flat in assumptions, events and horizon (12→24 months; auth + grant + plan + one inputs build + the run rows); the engine re-runs in memory'),
    'bi/backfill': Budget('list', 9, 'BI S1 T7, 2026-12-03: measured 7 (auth + grant + counts + one month query)'),
    'transfers/{id}/prepare': Budget('list', 22, 'Branch transfer S1, 2026-11-29: measured 19 (engine config pre-seeded); '
                                                 'transfer + lines (lots prefetched) + one stock-expiry lot query + '
                                                 'receive stock + rates + in-transit + route (+ auth + scope); live '
                                                 'SOFTECH stock is patched out, so no per-line SOFTECH query'),
    'transfers/routes': Budget('list', 8, 'Branch transfer S1, 2026-11-29: measured 5; retail '
                                          'branches + all saved routes, pair matrix built in memory (+ auth)'),
    # ── reports on screen ────────────────────────────────────────────────────────
    'hr-attendance-month': Budget('report', 16, 'HR Linked Gates final review, 2026-11-21: not measured yet '
                                                '(test slot closed); access + employees + LG month totals + '
                                                'month_rows punches/leave, flat as employees grow; CI confirms'),
    'hr-attendance-lg-compare': Budget('report', 13, 'HR Linked Gates task 7, 2026-11-20: measured 11 (access + employees + '
                                                     'compare_month 5 + machine_day_counts 3); CI '
                                                     'confirms'),
    'batches/stock-expiry/summary': Budget('report', 7, 'measured 33 on 2026-11-19; 2 core queries after Stage 3 (+ auth)'),
    'delivery/small-orders': Budget('report', 8, 'C20, 2026-11-20: invoice heads + one grouped line query '
                                                  '(+ auth); not measured locally, CI is the first run'),
    'analytics/margin-board': Budget('report', 16, 'C19 2026-11-20: measured 7 warm in CI (10 cold); one '
                                                   'grouped line query + branches + delivery fees + auth'),
    'supply/missing-bonus': Budget('report', 16, 'C18 2026-11-20: not measured yet (CI first run); branches, '
                                                 'lines, profiles, history, items + auth + scope'),
    'supply/out-here': Budget('report', 16, 'C06 2026-11-20: not measured yet (CI first run); six fixed queries '
                                            '(branches, run, candidates, stock, metrics, items) + auth + scope'),
    'supply/bought-dearer': Budget('report', 14, 'C17, 2026-11-20: lines + suppliers + items + buyers + branches + '
                                                 'refresh marker (+ auth); not measured locally, CI is the first run'),
    'stockcount/variance-report': Budget('report', 10, 'C14, 2026-11-20: session + snapshots + item costs + one '
                                                       'grouped sales query (+ auth); CI is the first run'),
    'qa/fridges/<id>/month': Budget('report', 10, 'C31, 2026-11-20: fridge + one month of readings (+ auth); '
                                                  'first measured in CI'),
    'stock-audit/discount-policy': Budget('report', 20, 'C07, 2026-11-20: rule row + ledger window + invoices + '
                                                       'items + branches + user names (+ auth); first measured in CI'),
    'bi/actuals': Budget('report', 16, 'BI S1 T7, 2026-12-03: measured 14 (auth + grant + lines + month/provisional sets + one grouped sum + recon year slices)'),
    'bi/losses': Budget('report', 17, 'F4, 2026-12-18: the actuals grid + company-level ids + stored losses + closed months'),
    'bi/recon': Budget('report', 13, 'BI S1 T7, 2026-12-03: measured 11 (auth + grant + lines + year sums + figures + notes)'),
    'incentives/targets': Budget('report', 16, 'measured 12 → 52 with 10 targets on 2026-11-19; flat after Stage 3 '
                                               '(one KpiResolver + one grouped query per metric and period); '
                                               '+2 on 2026-12-17: the KPI cut-off (sales sync log, PurchaseHistory '
                                               'fallback) read once per request'),
    # ── export jobs (Stage 4): the start answers ≤ 1 s, the status is polled every 1.5 s ─────
    'export-jobs/<id>': Budget('poll', 8, 'Stage 4, 2026-11-19: own job + stale check (+ auth)'),
    'purchasing/export/jobs': Budget('list', 16, 'Stage 4, 2026-11-19: validate + housekeeping + one insert, '
                                                 'no export query (+ auth)'),
    # ── tracking ─────────────────────────────────────────────────────────────────
    'audit/screen-view': Budget('track', 5, 'measured 3 on 2026-11-19'),
    'sync/delta-shadow': Budget('report', 12, 'doc 40 shadow report, 2026-11-20: aggregates + watermarks + last 20 (+ auth)'),
}
