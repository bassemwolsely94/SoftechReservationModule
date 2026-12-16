# Task 1: insurance edit completeness (report)

Branch: `worktree-agent-a8ed0e6e59adbf236`. Commit: `b4d6864a` (code) plus the report commit.
Base: fast-forwarded from 570190d0 to the documented base 4bf53394 (INS-1).
Nothing connected to SOFTECH. Every test uses in-memory fakes.

## Changes per ID

New shared module: `apps/insurance/receipt_guards.py` holds the docdate key, the receipt-state reader (read-only, fail-closed), the guard issues, the tender plan, the party-balance SQL and the cost delta.

### INS-3 / INS-9: exactly one row, `isnull(dblitemflag,0)=?`, docdate in every key
- `receipt_guards.py`: `RECEIPT_WHERE` (docnumber + branchcode + doccode + `docdate=CONVERT(datetime,?)`) and `docdate_param()` ('YYYYMMDD HH:MM:SS:mmm'; jConnect cannot bind datetime).
- `reprice_service.py:88` `_read_receipt`: reads the header first. More than one header for the key raises a refusal. Lines are read by the header's docdate.
- `reprice_service.py:119` `_exec_one`: rowcount must be exactly int 1.
- `reprice_service.py:315` `_write_receipt`: one UPDATE per re-priced line (`:485`), keyed by docdate and `isnull(dblitemflag,0)=?`. There is one header UPDATE, and the payment row is written by its PK. Every statement must hit exactly one row.
- `reprice_service.py:610` `_rebalance_locked`: docdate in the SELECT and the key, exactly one row.
- `reprice_service.py:696` `_revert_edit` (called from `_revert_locked` / `revert_run` `:670`): table/field whitelist. docdate is in the key when it was recorded (motalba is the exception: its PK has no docdate). Lines use the isnull flag and branchesales uses paymentsno. Each statement is exactly one row. A legacy branchesales edit without paymentsno must also be exactly one row.
- `line_edit_service.py:457` `_RECEIPT` now includes docdate. `_snapshot_node` (`:495`), `_write_line_node` (`:601`), `_revert_check_node` (`:1061`; refuses if the image's docdate is not the live one), `_revert_write_node` (`:1102`) and `_revert_softech_locked` (`:1242`) all key by docdate.
- `date_service.py:58` `_read_docdate_raw` requires exactly one header and refuses a docdate with a time of day. `:79` `_line_count`. `:86` `_set_docdate` is keyed by the full key including the current docdate: header must be 1 row, lines must equal the receipt's line count (at least 1). Revert passes `run.new_date` as from_date.
- `management/commands/backfill_bonusqty.py`: each node gets its own before-value via a SELECT with isnull flag + docdate (exactly one row). The UPDATE must hit exactly one row, and row_key carries docdate.
- The literal copies of the key (`_RECEIPT_WHERE` in reprice/date/backfill, `_RECEIPT` in line edit) exist because the static SQL guard trusts only module literals. A test checks they equal `rg.RECEIPT_WHERE`.

### INS-4: credit row only, per-row before-values, exact revert
- The credit payment type cannot be proven, so this is a guard. `receipt_guards.tender_plan`: zero rows means nothing to do. Exactly one row whose value equals the receipt's old docvalue means that row is updated to the new net. More than one row, or one row of a different value, is refused (preview: `reprice_service.py:139`; apply: `apply_reprice` `:347`, line edit `_apply_line_locked` `:752`).
- Writes and reverts go by `branchcode + paymentsno + docnumber + doccode + docdate` (`TENDER_WRITE_SQL`). Audit rows carry each row's paymentsno and its own before-value. Revert restores each row exactly.

### INS-5: docvalue2 re-foot, paid/returned refusal
- Refused when `stktransm.docvaluepay > 0` or any line has `retqty > 0`, for price, line and date edits (`receipt_guards.edit_issues`; preview blocks and apply re-checks via `reprice_service._state_blocks` `:164`).
- docvalue2 re-foot: `docvalue2 += round(Σ transqty × newcostprice change, 4)`. This is the native rule from `tr_pos_negsales`. It applies to a line-edit replace that changes cost, on both nodes, behind the new switch `INSURANCE_COST_REFOOT_ENABLED` (default False). Revert restores the snapshot value. Re-price never changes cost.
- retqty/s_doccode reset is not needed: no line is copied since INS-1 removed add.

### INS-6: date edits more than 3 days back are refused
- `softech_guard.py:126,141`: `DATE_MAX_BACK_DAYS = 3`, block code `date_back_limit`.

### INS-7: date edits refused when rows are linked by date
- `receipt_guards.date_issues`: returns (`stktrans.r_docnumber/r_docdate`), `chequestrans`, and any `einv_transm` row. Used in `date_service._date_state_blocks` (`:106`, apply) and `_preview_state` (`:446`, preview). A failed read blocks (`state_unreadable`).

### INS-8: e-invoice submitted means every edit is refused
- `receipt_guards.einv_submitted` is conservative. It counts as submitted on any of: `einv_submitstatus='Valid'`, `einv_jsonretstatus` in ('200','202'), or a non-empty submit uuid or uuid.

### INS-2: party balance
- `personsdata.persondebit += Δnet` on HQ only. It applies when the receipt's branch differs from HQ and the personcode is not '1500'/'1510' (this mirrors `tr_stktransm`). It is behind `INSURANCE_PARTY_BALANCE_SYNC_ENABLED` (default False). Before/after go into the audit (`SoftechRepriceEdit` table personsdata / `before_image['party']`). Revert applies −Δ whatever the current switch state. Code: `apply_reprice`, `_revert_edit`, `_write_line_node`, `_revert_write_node`; SQL is `receipt_guards.PARTY_SHIFT_SQL`.

### INS-10: newqty and the line flag
- A replace keeps the old line's `dblitemflag`. A clash with an existing (to, flag) is refused (`line_edit_service.compute_line_edit` `:87`).
- newqty cannot be recomputed deterministically. The preview warns with `newqty_stale` (`:249`). This item is listed below.
- A line linked to a reservation/delivery (`pos_negsales`) is refused (`receipt_guards.negsales_issues`).

### INS-11: backfill_bonusqty never writes HQ alone
- Branch offline means the receipt is skipped and reported. Both nodes are written together, each with its own before-value. The receipt date must match on both nodes. The run is created only after the reads succeed.

### INS-12: motalbas summary totals
- Not changed. The rule is not in the recovered SQL (listed below).

### FRD-16: claims read open receipts only
- `sybase_queries.py:234-310` (three motalba line queries) and `sync.py:73-96` (`MOTALBA_SELECT`) require `EXISTS stktransm ... fatcurrentstatus = '15'`. The rule is verified from the native motalba print datawindow (`invdel=1 AND stktransm.fatcurrentstatus='15'`).

### Also
- While a date edit is open (applied, not reverted), price/line apply and their reverts are refused (`reprice_service.py:127` `_refuse_open_date_edit`). Reason: branchesales and the others stay on the old date.

## New switches (default False)
- `INSURANCE_PARTY_BALANCE_SYNC_ENABLED`: `config/settings.py:952`, `config/writers.py:62`
- `INSURANCE_COST_REFOOT_ENABLED`: `config/settings.py:955`, `config/writers.py:63`. The brief asked for one switch. A second one was added because the global rule says changed values need their own switch.

## Manifest edits (`apps/tests/security/softech_write_manifest.py`, insurance entries only)
- Updated idempotency text and tables (+personsdata where written) on: `date_service._set_docdate`, `line_edit_service._write_line_node`, `_revert_write_node`, `backfill_bonusqty Command.handle`, `reprice_service._write_receipt`, `apply_reprice`, `_rebalance_locked`.
- `reprice_service.py::_revert_locked` was re-keyed to `::_revert_edit`, because the write moved there.
- New entry: `apps/insurance/receipt_guards.py::<module>` (kind sql-builder: TENDER_WRITE_SQL, PARTY_SHIFT_SQL).
- `apps/tests/security/baselines/sql_from_text.txt`: the existing line `reprice_service.py::_revert_locked` was renamed to `_revert_edit` (same code moved; table/field from a whitelist; values bound), with a reason comment.

## Help edits
- `apps/help/content/insurance.py`, screen `insurance.claim`, section `softech_reprice` (Arabic and English): receipt protection refusals, the 3-day limit, date-linked refusals, the open date edit blocking price/line edits, a replace keeping the sequence number plus the newqty warning, open receipts only, and the two switches. `change_note` was extended. `updated` was already `2026-12-16`.

## Tests
- New: `apps/tests/test_insurance_audit_t1.py` (41 tests). It covers:
  - Guard helpers, ambiguous headers, docdate keys.
  - Rowcount abort and rollback, NULL flag, the single payment row.
  - Paid, returned and e-invoice refusal; the open date edit.
  - Party balance apply and revert (switch on/off, HQ's own receipt); legacy revert exactness; the whitelist.
  - Line edit: party + docvalue2 round trip, the reservation-linked line, keeping and clashing the flag, the newqty warning.
  - Date edit: keys, line-count mismatch, linked rows, time-of-day, the 3-day limit, the preview block.
  - Backfill: offline skip and both-node writes.
  - FRD-16 SQL, the switches, and the key literals.
- Updated fakes: test_insurance_line_edit_apply / _revert / _preview, test_insurance_date_overlay, test_softech_date_guard, test_softech_reprice_guard, test_insurance_softech_net_refresh, test_money_insurance_replacement.
- Runs (`TEST_DB_NAME=test_sdd_t1 ... --keepdb`), all on the final code:
  - test_insurance_audit_t1 + test_money_insurance_replacement + security.test_static_guards + test_help: **222 tests OK**
  - 21 insurance modules (test_insurance, line_edit apply/compute/preview/revert/views/model, date_overlay, softech_reprice_guard, softech_date_guard, softech_net_refresh, softech_catalog_sync, r7, r7_claims, doccode_lookups, docnumber_keying, mixed_motalba_guard, import_batching, writer_instance, receipt_key, line_overlay): **331 tests OK**
- No lint tool is installed in the venv, so no lint was run.

## NEEDS NATIVE CAPTURE
1. **INS-4**: which `branchesales.paymenttype` is the insurance credit row. Until this is known, receipts with more than one payment row are refused.
2. `branchesales.paymentvaluebc` (NOT NULL) and `stktransm.docvaluebc` / `docvaluereturn` are not updated by our edits. The native rule is unknown.
3. **INS-10**: the native newqty rule for a replaced item, and whether SOFTECH moves stkbal/stkbalexpiry for the old and new items on a code change. Today our edits move no stock.
4. **INS-12**: the recompute rule for the `motalbas` summary totals (docvaluetotal, docvaluenet, mottot*).
5. **INS-8**: the exact meaning of "submitted" in `einv_transm`. A conservative rule is used.
6. A date edit leaves `branchesales`, `pos_negsales` and `stkbalexpiry` on the old date. We refuse only when returns, cheques or e-invoices are linked.

## Concerns
- Two new switches instead of one (`INSURANCE_COST_REFOOT_ENABLED` added for INS-5).
- The 3-day back limit and the paid/returned/multi-payment refusals will block some edits that used to be allowed.
- FRD-16 removes non-open receipts from claim reads and sync.
- One shared baseline line was renamed (`sql_from_text.txt`), so a merge conflict is possible.
- This report could not be written to the main checkout's W path because the worktree is isolated. It is committed at the same relative path in this worktree.
