# Plan — SOFTECH logic audit fix batches (2026-12-16)

Spec: `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md` (the audit). Every finding ID below
(INS-3, POS-1, …) is described there with SOFTECH evidence and our file:line. Read the rows for your
IDs before coding. Recovered SOFTECH source: `…\Claude Development\Softech-Copycat\recovered\`
(`decrypted/*.sql`, `db_procs/*.sql`, `schema/schema_ddl.sql`, `frontend/embedded_sql.txt`,
`frontend/datawindow_sources_full.txt`).

Already done on this branch (do not redo): INS-1 (insurance add/omit refused), PUR-1/T125-2
(`config.sybase.node_identity_error` called in `apps/invoices/writer.py::push_final` and
`apps/transfers/writer.py::_attempt_on`).

## Global Constraints (bind every task)

1. **Never connect to SOFTECH/Sybase** (HQ or branch) and never run management commands that do.
   Tests use the existing fakes/mocks in each module's tests.
2. Follow `CLAUDE.md` (repo root): backend owns rules; deterministic money/stock; every SOFTECH write
   idempotent and audited; permissions server-side; calm UI.
3. **Do not guess SOFTECH behaviour.** If a fix needs a value or formula that the recovered SQL does
   not show verbatim (marked "Inferred" / "confirm on a native capture" in the audit), do NOT invent it:
   implement the safe part (a guard that refuses, or a flag/warning) and list the item under
   "NEEDS NATIVE CAPTURE" in your report.
4. **New statements added to a live SOFTECH write batch** (a new UPDATE/INSERT, or changed values) go
   behind a NEW switch in `config/writers.py` + `config/settings.py`, default **False**, named
   `<AREA>_<WHAT>_ENABLED`, so the owner can enable it after a test-copy check. Stricter guards that
   only refuse (no new write) need no switch.
5. `apps/tests/security/softech_write_manifest.py`: edit ONLY the entries for write sites you change
   (keys are `path::Qualname`); never rename a write-site function unless you update its key. The
   static guard test (`apps/tests/security/test_static_guards.py`) must pass.
6. In-app help: any visible change to a screen/tab/status → `apps/help/content/<module>.py` (Arabic +
   English) and bump that screen's `updated` to `2026-12-16`. `apps/tests/test_help.py` must pass.
7. Tests: add/adjust tests for every finding you fix. Run ONLY your modules' tests plus
   `apps.tests.security.test_static_guards` and `apps.tests.test_help`, with your OWN test database
   (see "Running tests"). Do not run the full suite.
8. Arabic user-facing messages, matching the module's existing style.
9. Commit on your branch with clear messages ending with
   `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push, never merge.

## Running tests (every task)

Use the main venv by absolute path and a per-task test database:

```
TEST_DB_NAME=test_sdd_<task> "<repo>/venv/Scripts/python.exe" manage.py test <labels> --keepdb --noinput
```

First run creates the database from migrations (slow, once). Faster: clone the existing test DB once:
`"<repo>/venv/Scripts/python.exe" -c "import psycopg2,os;..."` → `CREATE DATABASE test_sdd_<task> TEMPLATE test_elrezeiky_db`
(read PG_* connection values from the repo-root `.env`; if the template is in use, fall back to
migrations). `<repo>` = `C:\Users\basse\OneDrive\ElRezeiky Depts\IT Software Development\Claude Development\Reservation Module`.

---

## Task 1 — Insurance edit completeness (`apps/insurance`, no line-edit add/omit)
IDs: INS-2, INS-3, INS-4, INS-5, INS-6, INS-7, INS-8, INS-9, INS-10, INS-11, INS-12, FRD-16.
- INS-3, INS-9: `isnull(dblitemflag,0)=?`, docdate in every key, exactly-one-row checks on every
  line/header statement in reprice, revert and backfill_bonusqty.
- INS-4: tender rows — update only the credit row(s) by delta; per-row before-values; revert exact.
  If the payment-type of the credit row cannot be proven from recovered SQL, refuse receipts with
  more than one `branchesales` row instead (guard), and list it.
- INS-5: re-foot `docvalue2` when cost changes; refuse edits when `docvaluepay>0` or a line has
  `retqty>0`; reset `retqty`/`s_doccode` only where rows are copied.
- INS-6/INS-7/INS-8: guards — refuse date edits that move more than 3 days back; refuse date edits
  when linked rows exist (returns `r_docdate`, `einv_transm`, `chequestrans`); refuse any edit when
  `einv_transm` shows the receipt was submitted. Read-only checks.
- INS-2: `personsdata.persondebit` ±Δ on HQ — new write → behind `INSURANCE_PARTY_BALANCE_SYNC_ENABLED`
  (default False), included in revert.
- INS-10: on replace, clear/recompute `newqty` only if recovered SQL proves the rule; else list it.
- INS-11, INS-12: fix if deterministic; else list.
- FRD-16: claim reads also require (or flag) `stktransm.fatcurrentstatus='15'`.

## Task 2 — Purchase, 125 transfer, ISR writers
IDs: PUR-2, PUR-3, PUR-4, PUR-6, PUR-8, T125-1, T125-3, T125-4, ISR-1, T125-5 (cross-check only).
Files: `apps/invoices/writer.py`, `apps/invoices/supplier_items.py`, `apps/transfers/writer.py`,
`apps/transfers/writer_125.py`, `apps/purchasing/isr_writer.py`, their tests.
- PUR-2: Decimal + fixed-point literals (qty 5 dp, money 4 dp) as `writer_125` does.
- PUR-3: accumulate `abs(@@error)` after every statement; commit only if `@err=0 and @@trancount>0`.
- PUR-4: SOFTECH `raiserror` codes 21100–21240 / 22100–22160 → definite failure (not TIMEOUT_UNKNOWN);
  pre-check `stkbal.nowqty` for returns.
- PUR-6: add `docdate` and `storecode` filters to the return's UPDATEs.
- PUR-8: later purchases fill NULL price columns of `itemssuppliers` rows (new write → switch).
- T125-1/T125-3: skip lot check for non-expiry items / NULL expiry; match lots on expiry only.
- T125-4: read `nowcostprice` inside the batch only if it needs no new write; else list.
- T125-5: refuse a direct 125 write when an RPA job for the same transfer exists (and vice versa if
  the RPA side is in scope); read-only check.
- ISR-1: lines without supplier code → `''` is NOT proven; drop them with a warning in `isr_guards`.

## Task 3 — Indirect POS writer (`apps/pos_orders`)
IDs: POS-1, POS-3, POS-4, POS-5, POS-6, POS-7, POS-8, POS-10, POS-11, POS-12, POS-13, CUS-1 (only the
deferred-points call in `apps/pos_orders/live_checks.py`). DEFERRED (list only): POS-2, POS-9.
- POS-1: `stkbal.nowqtyout + transqty` per stock line in the same transaction, released on our cancel
  → behind `POS_NOWQTYOUT_SYNC_ENABLED` (default False). Use the native statement shape from
  `embedded_sql.txt:2858`.
- POS-3: availability/FEFO subtract pending quantity (Σ pending `stktrans5` per store/item) —
  read-only, no switch.
- POS-4: move all reads (points, items, FEFO) before the counter `HOLDLOCK` read.
- POS-5: reconcile via `stktransm_5(docnumber5, docdate5, del_docnumber5)`; use `effective_db_host`.
- POS-6: header/tenders re-footed from Σ slice totals (last slice absorbs remainder).
- POS-7: recompute loose units (`pharmacydiscp`) for partial returns.
- POS-8: require `cust_branch_code` for named-account channels and any credit tender (validator).
- POS-10: one reservation placeholder date constant.
- POS-11/12: `docdate` in cancel DELETE and read-back keys; `pos_cancel` row only if the native
  column list is visible in recovered SQL (else list).
- POS-13: correct manifest entries + dry-run preview text.
- CUS-1 in `live_checks.py`: deferred sale points use the same codes as `apps/loyalty/pic_bridge.py`
  after Task 5 — coordinate by using a shared constant `apps/loyalty/pic_bridge.py::POINTS_BRANCH`
  /`POINTS_DOCCODE` if Task 5 adds them; if not present, leave live_checks unchanged and list it.

## Task 4 — Finance & BI figures (`apps/finance`, `apps/bi`, `apps/crews/softech_returns.py`)
IDs: FRD-1, FRD-2, FRD-3, FRD-4, FRD-5 (measure only), FRD-6, FRD-7, FRD-8, FRD-9, FRD-10, FRD-11,
FRD-12, FRD-13 (report only), FRD-17, FRD-18 (note only), RD-15 (report only).
- FRD-1: COGS = Σ transqty×newcostprice (115 +, 30 −) per branch/month — reuse the GLBranchCost source
  if it exists; BI actuals use it.
- FRD-2/3: SOFTECH VAT-exclusive formula (DW:305) on both sales and returns; relabel or fix
  "softech_gross_profit".
- FRD-6/7/8/9/10/11/12: align treasury/A-P/A-R with the GL treasury reader and SOFTECH semantics as
  the audit describes (cheqtype 10 received / 20 issued; deductions leg; cheqtype-signed direction;
  docvaluepay/patientpayment; cheqcashdate; ptcode='10').
- FRD-17: GL rules for paymenttype 25.
- No SOFTECH writes in this task. Snapshot/BI recomputation commands may need re-running by the
  owner — list them.

## Task 5 — Pricing, offers, points, personal, stock-control writers
IDs: PRC-1, PRC-3, PRC-4, PRC-5, PRC-7, PRC-8, OFF-1, OFF-2, OFF-3, OFF-4, OFF-5, CUS-1, CUS-2,
PER-1, PER-2, STK-2, STK-3. DEFERRED (list only): PRC-2, CUS-3.
Files: `apps/discount_approvals`, `apps/offers`, `apps/loyalty/pic_bridge.py`, `apps/personal`,
`apps/purchasing/coverage_writer.py`, `apps/purchasing/rate_writer.py`,
`apps/purchasing/shortage_writer.py`, `docs/architecture/SOFTECH_POS_DISCOUNT_WORKFLOW.md`.
- PRC-1: `itemsalestax` only if the native formula is visible in recovered SQL → behind
  `PRICING_ITEMSALESTAX_SYNC_ENABLED` (default False); else list.
- PRC-3: prefer restamp; make push mode refuse unless explicitly requested.
- PRC-4: refuse moving items into a tier with no `personsdatacomm`/`custdiscpclassifcomm` rows (guard).
- PRC-5: zero-pad new tier code to existing width; cp1256 encode the label.
- PRC-7: round `itemsaleprice`/`unitsaleprice` to 3 dp.
- OFF-1: `itemblock=0` in `specialoffersitems` insert. OFF-2: finishdate 23:59:59, real start time.
  OFF-3: refuse type-3 offers until fields are proven (guard). OFF-4: store previous posdiscp, real
  revert, refuse the same item in both channels. OFF-5: note only.
- CUS-1: points rows use branch `'100'` and doccode `'0'` like `points_removal.py`; expose module
  constants `POINTS_BRANCH`, `POINTS_DOCCODE`. CUS-2: `transdate = getdate()` in SQL.
- PER-1: docdate in key + one-row check. PER-2: `effective_db_host`.
- STK-2: clamp to column limits; guard the probe marker. STK-3: note/fix usercode fallback if trivial.

## Task 6 — Read accuracy (mirrors and reports)
IDs: RD-1, RD-2, RD-3 (doc), RD-4 (report only), RD-5, RD-6, RD-7, RD-8, RD-9, RD-10, RD-12, RD-13,
RD-14, RD-16, FRD-14, FRD-15.
Files: `apps/batches`, `apps/purchasing/{dead_stock,queries,engine}.py` (not the writers),
`apps/transits`, `apps/sync`, `apps/stock_audit`, `apps/stockcount/engine.py`, `apps/delivery`,
`apps/tax_invoicing`, `apps/customers` read/sync parts only. Migrations allowed for mirror columns
(e.g. RD-13 `dblitemflag`). No SOFTECH writes.
