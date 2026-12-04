# Insurance re-allocation & SOFTECH-edit report (finance) — design + plan

**Date:** 2026-12-02 · **Status:** approved by owner in chat 2026-12-02.

## Intent
An internal Excel document for the finance department listing every prescription
**re-allocation / transfer** and every **SOFTECH edit** we made in a date range, compiled
**across all motalbas (claims)**, so finance can explain the discrepancy between SOFTECH's
motalbas/receipts and our claims. Elaborative: every useful detail per prescription.

## Decisions (owner)
- Period filter **A (default) = when the action was made** (exclusion `excluded_at`,
  manual add `added_at`, edit `applied_at`/`reverted_at`). Optional filter **B = claim period
  overlaps range**. Both dates (SOFTECH dispense date + effective/overlaid date) on every row
  with a «تغيّر الشهر» flag when they fall in different months (date swaps can move a
  prescription across months).
- All three movement kinds, each its own section; edits on a separate sheet.
- Both allocations on every row: **SOFTECH allocation** (motalba number(s) from MotalbaCache,
  SOFTECH personcode / ppersoncode, the SOFTECH client/category if resolvable) and **our
  allocation** (claim number, client, subclient/category, billing group, placement: in-period
  day vs ملحق سابق/لاحق, print date, supplement number/label where applicable).
- Paper reference sheet will come later; columns may be adjusted then.

## Build (Approach: Excel export, cross-claim, like existing exports)
- `apps/insurance/reallocation_report.py`: `collect_reallocations(date_from, date_to, mode='action'|'claim_period', claim_ids=None) -> dict` (pure data, our DB only, NO SOFTECH I/O) and `build_reallocation_excel(data) -> HttpResponse` (openpyxl, RTL, same helpers/styles as export.py, `neutralise_formulas`).
  - **Moved**: an exclusion on claim A + a manual add / detailed manual prescription of the same (docnumber, branchcode) on claim B ≠ A. One row: from-claim → to-claim. Reuse `apps/insurance/receipt_search.py` logic for "every claim a receipt sits in and how it came in".
  - **Removed only**: exclusions with no re-add elsewhere.
  - **Added only**: manual adds / detailed manual rx with no exclusion elsewhere (never in a SOFTECH motalba or SOFTECH put it elsewhere — show SOFTECH personcode + original_client_warning).
  - Row columns: receipt no., branch (BL label), patient (ours + SOFTECH spelling if different), SOFTECH dispense date, effective date, month-changed flag, SOFTECH allocation (motalba no., personcode, ppersoncode), from claim (no., client, subclient, period), to claim (no., client, subclient, billing group, placement, print date, supplement), local / imported / tarsia / gross before discount, discount per split + total, net after, discount %s used, reason, by whom, when, how it came in.
  - **Sheet «تعديلات سوفتك»**: SoftechRepriceRun, SoftechDateEditRun, SoftechLineEditRun in range: kind, receipt, branch, claim, before→after (dates / item prices / line ops with codes+names / totals / net delta), status, overlay on our documents, applied by/at, reverted by/at, reason.
  - **Sheet «ملخص»**: counts + amount totals per section, per claim (from/to), per branch; grand totals.
- Endpoint: `GET /api/insurance/claims/reallocation-report/?date_from=&date_to=&mode=action|claim_period[&claim=…]` on InsuranceClaimViewSet (detail=False), InsuranceModuleAccess; validates dates (400); filename `تقرير_إعادة_التوزيع_<from>_<to>.xlsx`.
- Frontend: a «📑 تقرير إعادة التوزيع» button on the insurance claims list page with from/to dates + mode toggle; blob download.
- Help (AR+EN) for the button; perf budget row + flat-query test; tests for each section, the month-changed flag, both modes, permission, and no SOFTECH access (patch config.sybase to raise).
- Privacy: no phone numbers; export via core/export_safety; claim-level data under insurance module permission (note branch-scope rationale).
