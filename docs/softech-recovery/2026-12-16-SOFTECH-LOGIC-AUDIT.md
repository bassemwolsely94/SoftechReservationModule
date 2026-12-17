# SOFTECH logic audit — our writes and reads vs the recovered SOFTECH logic

Date: 2026-12-16. Status: **FINDINGS ONLY — nothing changed in code or config.** Every fix below waits
for an owner decision.

## Scope and method

Every SOFTECH write path in `apps/tests/security/softech_write_manifest.py` (~60 sites) and the main
SOFTECH read/sync paths were compared against the fully recovered SOFTECH logic in
`…\Claude Development\Softech-Copycat`:

- `recovered/decrypted/*.sql` + `recovered/db_procs/*.sql` — all 126 triggers/procs (incl. the
  previously encrypted `tr_stktrans`, `tr_stktransm`, `tr_lastdocnumbers`, `tr_branchesales*_insert`,
  `tr_pos_negsales`, `sp_expirytrans`, `tr_items*`, `tr_picpoints`).
- `recovered/schema/` — 738 tables, full DDL.
- `recovered/frontend/embedded_sql.txt` + `datawindow_sources_full.txt` — what the native
  PowerBuilder client issues.

Six read-only reviews ran in parallel (POS writer · purchase/125/ISR writers · insurance/A-P/personal
edits · pricing/offers/stock-control/customer writes · core sync mirrors · finance/BI/other reads).
No database was connected. Findings marked **[checked]** were re-verified by hand against both the
recovered SQL and our code.

Severity: **Critical** = wrong stock/money in SOFTECH or double-post, or wrong money figures used for
decisions · **High** = data SOFTECH depends on is missing/wrong · **Medium** · **Low/Info**.
Confidence: **V** = verified in recovered SQL · **I** = inferred (confirm on a test copy or a native
capture before fixing).

### Three facts that shape everything below

1. **Every posting trigger is INSERT-only** (`tr_stktrans`, `tr_stktransm`, `tr_branchesales*`,
   `tr_sacctrans*`, e-invoice and `dm_` triggers). Our UPDATEs never re-fire posting logic (no double
   effect) — but SOFTECH also never recomputes anything after an UPDATE, so whatever an edit touches,
   we must update completely ourselves. Any INSERT into `stktrans`/`stktransm` **does** post.
2. **The decrypted trigger text is the HQ copy** (`select @ver_branch='100'` is hard-coded per
   install). When the branch we write ≠ the `ver_branch` of the database we are connected to, the
   triggers take a different path (HQ-replica path: update `stkbal` and return; credit supplier
   balance itself). Several findings depend on this.
3. **ASE 12.5.2 binds only one trigger per table per operation.** `items` has three candidate UPDATE
   triggers (`tr_items`, `tr_items_update`, `item_etax_vat_trigger`); only one is bound. Check
   `sysobjects.instrig/updtrig/deltrig` for `items` at HQ and one node before acting on PRC-3/PRC-6.

---

## 1. Urgent — act before anything else

| ID | Sev | Conf | Finding | Action now |
|---|---|---|---|---|
| **INS-1** [checked] | Critical | V | Insurance line edit **"add line"** copies a template row with `INSERT … SELECT` into `stktrans` (`apps/insurance/line_edit_service.py:564`), and **"undo omit"** re-INSERTs the deleted row (`:1022`). `tr_stktrans` is `FOR INSERT`: it treats each as a new 115 sale — lowers `stkbal` for the **template** item (the later UPDATE re-keys the row, so the real item is never charged), and on a branch node also runs `sp_expirytrans` and queues `r3stktrans`. Code comments and the manifest say "stock never touched" — wrong for these two ops. Local `.env:194` has `INSURANCE_SOFTECH_LINE_EDIT_ENABLED=True`. | Set the flag to `False` (or stop using add / undo-omit) until fixed. Check whether any add or undo-omit was ever applied; if so, those items need a stock correction. |
| **FRD-1** [checked] | Critical | V | Finance snapshot: `cogs = net_purchases` (`apps/finance/engine/sync_engine.py:458`); BI actuals use it as cost of sales for every month not closed in the GL (`apps/bi/actuals.py:169`). SOFTECH COGS = Σ transqty × newcostprice (115 +, 30 −) / `stktransm.docvalue2`. Branches are stocked by transfer, not purchase → branch gross profit ≈ sales, HQ heavily negative. | Treat BI/finance-snapshot gross profit and margins as wrong until fixed; use GL-closed months only. |
| **PUR-1** | Critical if misconfigured | V | Purchase writer (and 125 writer, T125-2) never checks that the connected database **is** the invoice's branch. A branch with empty `db_host` falls back to HQ (`invoices/writer.py:611`, `branches/models.py:184`). At HQ the trigger itself adds `personcredit + docvalue` (`tr_stktransm` block 90) and we add it again (`writer.py:938`) → **supplier balance doubled**, no `stkbalexpiry` lot rows, an HQ counter consumed. | Confirm every branch that receives pushes has its own `db_host`. Fix = in-batch `ver_branch` identity check, no HQ fallback. |

---

## 2. SOFTECH writes

### 2.1 Indirect POS pending orders (`apps/pos_orders`)

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| POS-1 [checked] | High | V | Native POS adds `stkbal.nowqtyout + qty` when it saves a pending order and the cashier subtracts it on settle/delete (`embedded_sql.txt:2858`, `:2861`, `:2489`). We never add it → native terminals overstate free stock while our order is pending, and the cashier subtracts what we never added (`nowqtyout` drifts negative until the repair job). | Add `nowqtyout + qty` per stock-tracked line in the same transaction; release on our cancel. Confirm reservation-slice handling on a native capture. |
| POS-2 | High | V/I | The change discount (خصم فكة) is never written: tenders sum to `docvalue − change_discount` while header `docvalue` is full; no `paymenttype 60` row. At settle `tr_stktransm` books `docvalue − docvaluepay` as customer debt (unless 1500/1510). | Write a `branchesales5` row `paymenttype='60'`; confirm against a native capture. |
| POS-8 | High | I | Credit sale with empty `cust_branch_code` (`writer.py` `_header_row`) → at settle the trigger posts **no** customer debt (NULL fails `<> '1500'/'1510'`). Only the contract view sets it. | Require `cust_branch_code` for named-account channels and any credit tender. |
| POS-3 | Med-High | I | Availability and FEFO read `nowqty` / `stkbalexpiry.itemqty` without subtracting pending orders (`stock.py:54`, `_fefo_batches`). Two pending orders can draw the same batch → negative `stkbalexpiry` or 21225 at the cashier. | Subtract `nowqtyout` (after POS-1) or Σ pending `stktrans5`. |
| POS-4 | Medium | I | Counter read with `HOLDLOCK`, then points/items/FEFO reads and a second connection inside the transaction → long lock; native saves wait or deadlock. Native reads the counter without a lock. | Do all reads first; keep the transaction to the bare INSERTs. |
| POS-5 | Medium | I | Reconciler matches "settled" by `ref_docnumber` without `docdate`; returns by any 30 with that `r_docnumber`. SOFTECH keeps the pending→final map in `stktransm_5(docnumber5, docdate5, del_docnumber5)`. | Use `stktransm_5`; it also tells deletion from settlement. Use `effective_db_host`. |
| POS-6 | Medium | I | FEFO slices round each `transprice_total`; header/tenders round the whole line once → ±0.01 header ≠ Σ lines. | Re-foot header and tenders from Σ slices. |
| POS-7 | Medium | I | Partial return copies `pharmacydiscp` (loose units) from the sale → "In-Consistency of Item Quantity as Pkg & Unit". | Recompute loose units for the returned qty. |
| POS-9 | Medium | I | `branchesalescc5.moneyvalue = doc_value − cogs` is our own placeholder; it is copied into settled `branchesalescc`. | Take the formula from a native capture. |
| POS-10 | Medium | I | Reservation placeholder expiry dates differ (`2012-12-12` writer vs `2012-12-11` reservation.py) → split +/− `stkbalexpiry` rows. Dormant (no callers). | Unify before enabling. |
| POS-11 | Low | I | Our cancel writes no `pos_cancel` audit row; DELETE has no `docdate`. | Add both. |
| POS-12 | Low | V | Read-back counts `companiesitems5` without doccode/docdate (fails safe). | Add the full key. |
| POS-13 | Info | V | Manifest/dry-run preview out of date (reservation tables; pre-UPDATE of counter shown but never run). | Correct. |

### 2.2 Supplier purchase / return (`apps/invoices`)

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| PUR-1 | Critical/High | V | See §1. | — |
| PUR-2 | Medium | V/I | Quantities rendered as `str(float)` (`writer.py:625`, `:933`, `:1084-1092`) → float noise into `numeric(12,5)`; with numeric truncation on, valid pushes fail. | Decimal, 5 dp qty / 4 dp money, fixed-point text (as `writer_125` does). |
| PUR-3 | Medium | V | `@err` holds only the last statement's `@@error`; commit ignores it and `@@trancount` (`writer.py:1134-1140`). A duplicate-key header still counts 1. | Accumulate `abs(@@error)`; commit only if `@err=0 and @@trancount>0`. |
| PUR-4 | Medium | V | Trigger refusals (`raiserror 21225` negative balance, `21220`) are recorded as `TIMEOUT_UNKNOWN` (`writer.py:1337`); returns then stay blocked. | Treat 21100–21240 / 22100–22160 as definite failure; pre-check `nowqty` on returns. |
| PUR-5 | Medium | V/I | We never write the per-document `temp_r_stk` row the native save inserts (already a known gap). | Check at HQ whether documents without it are treated differently. |
| PUR-6 | Low | V | Return adds 2-dp `docvaluereturn` (native: 4-dp line value) and updates without `docdate`/`storecode` filters (`writer.py:930`). | Add filters; optionally 4-dp value. |
| PUR-7 | Info | V | Counter `_supp` written by us and by the trigger — same value, harmless. | Keep (native parity). |
| PUR-8 | Low | V | `inject_mapping` creates an `itemssuppliers` row without prices; later purchases skip the full insert. | Fill NULL columns on later purchases. |

### 2.3 Inter-branch transfer 125 (`apps/transfers/writer_125.py`) and ISR (`apps/purchasing/isr_writer.py`)

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| T125-1 | High | V/I | Recheck requires a matching `stkbalexpiry` lot (expiry **and** batchno) for every line (`transfers/writer.py:171-178`); `sp_expirytrans` only runs for `itemexpiry='1'` with a date → non-expiry items can never be transferred. | Skip the lot check for non-expiry items/NULL expiry; check `stkbal` only. |
| T125-2 | Medium | V | Same database-identity gap as PUR-1. | Same `ver_branch` check. |
| T125-3 | Low | V | Lot match also on `batchno`; SOFTECH keys lots by store+item+expiry only. | Match on expiry only. |
| T125-4 | Low | I | Line value uses plan-time cost; trigger stamps cost at insert. | Read `nowcostprice` inside the batch. |
| T125-5 | Info | V | Manifest lists `lastdocnumbers` (only probe modes write it). RPA path (`RPA-<id>`) and direct writer (`vf2 TR<pk>`) don't cross-check → one transfer keyed through both posts twice. | Correct manifest; add a cross-check. |
| ISR-1 | Medium | V | `stockisr.suppcode/posuppcode` are NOT NULL; we send `None` for items with no supplier (`isr_writer.py:241`) → whole ISR rolls back. | Send `''`/placeholder or drop with a warning. |
| ISR-2 | Low | I | `max(isrdocnumber) LIKE 'YY'+branch+'%'` assumes equal-length branch codes; native rule not in the recovered SQL. | Confirm native allocation. |
| ISR-3 / RPA-1 | Info | V | ISR tables have no triggers; RPA posts through the native screen. | — |

### 2.4 Insurance edits on posted receipts (`apps/insurance`)

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| INS-1 | Critical | V | See §1. | Never INSERT into `stktrans` for add/undo-omit; refuse those ops or post a proper compensating movement with full before-image. Correct manifest. |
| INS-2 | High | V | Changing `docvalue` never updates the contract customer's `personsdata.persondebit` (the trigger set it from the original docvalue at insert). Receivables off by every edit's delta. | Apply ±Δ on HQ in the same transaction; include in revert. |
| INS-3 | High | V | Reprice/revert/backfill update lines with `dblitemflag=?` and never check `rowcount` (`reprice_service.py:239`, `:593`, `backfill_bonusqty.py:138`); SOFTECH stores NULL flags → 0-row updates while header/tender are re-footed. | `isnull(dblitemflag,0)=?` + exactly-one-row check (as line edit does). |
| INS-4 | High | V/I | `paymentvalue=docvalue` written to **every** `branchesales` row (`reprice_service.py:245`, `line_edit_service.py:586`) → receipt with co-pay + credit rows ends at 2× docvalue; reprice "before" is the header value, not real rows. | Update only the credit (type 10) row by delta; store per-row before-values. |
| INS-5 | Medium | V | `docvalue2` (cost) not re-footed; `docvaluepay`/`fatcurrentstatus` not checked (editing settled receipts); template copies keep `retqty`, `s_doccode`, `item_partno`, expiry. | Re-foot docvalue2; refuse when paid/returned; reset copied fields. |
| INS-6 | Medium | V | Date edit keeps `trans_time`; `sp_storebaldate_ws` writes each (date, store) snapshot once → a snapshot taken while applied stays wrong after revert. | Limit back-dating; keep windows short. |
| INS-7 | Medium | I | Date edit leaves `branchesales`, `einv_transm`, `chequestrans`, return links, `pos_negsales`, `stkbalexpiry` on the old date. | Refuse when such links exist, or move them too. |
| INS-8 | Medium | I | No check of `einv_transm` submit status before editing a receipt already sent to ETA. | Read and block, or require a credit/debit note. |
| INS-9 | Medium | V | Keys omit `docdate` (document key is branch+doccode+docnumber+docdate). | Carry docdate in every key. |
| INS-10 | Medium | V | Replace leaves the old item's `newqty` under the new itemcode → `sp_storebal_date` reports a wrong balance; new `dblitemflag` breaks `pos_negsales` links. | Recompute/clear newqty; keep flags. |
| INS-11 | Low | V | `backfill_bonusqty` writes HQ only when the branch is offline; records HQ's before-image for branch rows. | Queue the branch write. |
| INS-12 | Info | V/I | `motalbas` summary totals not updated (native does). | Update or confirm unused. |

### 2.5 Finance A/P reconciliation (`apps/finance/recon_writer.py`) and personal comments (`apps/personal/writeback.py`)

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| FIN-1 | Medium | I | Replication receiver (srep4_10) deletes and re-inserts a branch voucher's `chequestrans`/`cheques` → our HQ links can vanish while `docvaluepay` stays raised. | Periodic header-vs-Σ-links scan. |
| FIN-2 | Low | I | Capacity guard uses `cheqvalue` only, not discount/tax/damgha (errs safe). | Include deductions. |
| FIN-3 | Info | V | Native settlement also updates `patientdata.custtotalpay`; we skip (gated off). | Known divergence. |
| PER-1 | Medium | V | Comment UPDATE keyed without `docdate`; ownership check uses `fetchone()` → may hit several documents incl. another customer's. | Add docdate; require one row. |
| PER-2 | Low | V | HQ and branch written in separate steps; branch host is `db_host`, not `effective_db_host`. | Use effective host; queue retry. |
| PER-3 | Low | I | Unshipped branch doc can later overwrite the HQ comment. | — |

### 2.6 Pricing, offers, stock control, customers and points

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| PRC-1 | High | V/I | Price change never updates `items.itemsalestax` (per-unit tax read by POS and copied into `stktrans` → e-invoice) (`discount_approvals/services.py:66-80`). | Derive `itemsalestax`, include in compare-and-set; confirm formula on a native row. ⚠ pricing logic — needs approval. |
| PRC-2 | High | I | Native item save writes the `itemstrans` change log (price history, shelf-label reprint list); none of our `items` writers do. | Capture one native price save; replay its `itemstrans` DML. |
| PRC-4 | High | I | `create_new_tier` inserts only `custdiscpclassif`; POS reads contract discounts from `personsdatacomm` by (customer, tier) → items moved to the new tier lose contract discounts. | Block or copy the comm rows. ⚠ discount logic — needs approval. |
| PRC-3 | Medium | V/I | "Push" force-replication updates `items` on a node; `tr_items_update` (if bound) inserts `r3britems` keyed by node `itemlastupdate` → PK collision rollback (21100) or a spurious branch-price row at HQ. | Prefer restamp mode; confirm trigger binding. |
| PRC-5 | Medium | V/I | New tier code not zero-padded (`'13'` vs native `'00013'`); Arabic label sent without cp1256 encoding (stored as `?`). | Pad; use `_cp1256_out`. |
| PRC-6 | Info | V | `item_etax_vat_trigger` (if bound) deletes `items_etax_vat` on every items UPDATE — same as native. | — |
| PRC-7 | Low | V | Rounded to 4 dp; `itemsaleprice`/`unitsaleprice` are `decimal(10,3)`. | Round to 3 dp. |
| PRC-8 | Low | V | `SOFTECH_POS_DISCOUNT_WORKFLOW.md:136-161` says `tr_items_update` pushes HQ changes to branches — it does nothing at HQ. | Correct doc. |
| OFF-1 [checked] | High | V | `specialoffersitems.itemblock` is `tinyint NOT NULL` (schema_ddl.sql:9532); our insert omits it (`offers/channel_b.py:195`) → any multi-item gift offer fails and rolls back. | Add `itemblock=0` after checking a native row. |
| OFF-4 | High (money) | V | Channel A sets `posdiscp` with no end date and only a dry-run revert to 0, not the previous value; nothing stops the same offer via A and B → double discount. | Store old value; real revert; refuse second channel. ⚠ discount logic. |
| OFF-2 | Medium | V | Offer dates truncated to the day → offer ends 00:00 on its last day. | `finishdate` 23:59:59; real start time. |
| OFF-3 | Medium | I | Type-3 (spend) offers looked up by `classifcode`; we write `''`. | Copy fields from a native type-3 row. |
| OFF-5 | Low | V | Channel B uses chained mode; harmless (no trigger on `specialoffers`). | — |
| STK-1 | Info | V | Coverage/rate writers don't set `nowqty`/`nowqtyout` → `tr_stkbal_update` does nothing. | — |
| STK-2 | Low | V | No clamp for `maxnowqtymonths decimal(4,2)` / `decimal(7,1)` columns; probe marker can overflow. | Clamp. |
| STK-3 | Low | V | Suspended items (`itemnomoreuse='1'`) are excluded from the replication audit; usercode fallback `'00001'`. | — |
| CUS-1 | Medium | V | `pic_bridge` writes `picpoints` with branch `'CRM'` / doccode `'ADJ'`; `tr_picpoints` then creates `localcustomerspoints` with branch `'CRM'`. Deferred sale points also recorded as ADJ/CRM. Native and our other writers use `'100'`/`'0'`. | Branch `'100'`, numeric doccode. |
| CUS-2 | Low | V | `transdate` from the app clock at 1-second precision; PK `(phcode, transdate)` → same-second collisions. | Use `getdate()`. |
| CUS-3 | Low | I | Whether the native customer screen sets `table_dumped=NULL` to ship the row is unconfirmed. | Native capture. |
| CUS-4 | Info | V | Merge stamps `phcodestatususercode/time` (native doesn't) — harmless. | — |

---

## 3. SOFTECH reads — our understanding of the data

### 3.1 Stock, sales and customer mirrors

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| RD-1 | High | V | Receipts from HQ (doccode **15**) and 40 are priced arrivals in `tr_stktrans`, but `ARRIVAL_DOCCODES = ('10','25','30','50')` (`batches/expiry_audit.py:32`, also `purchasing/dead_stock.py:177`, `batches/queries.py:91`) → stock age, FIFO oldest unit, dead-stock age overstated at HQ-supplied branches. | Add 15 and 40. |
| RD-2 | High | V/I | Native status edits on `localcustomers` (close, merge pointer, deceased) don't move `trans_time`/`table_dumped` → customers delta (`sync/sybase_queries.py:259-268`) would miss them once switched on. `pphcode` (merge pointer) is not read. | Keep daily full read; add `phcodestatustime`/`custdateactive` to the delta; read `pphcode`. |
| RD-3 | Medium | V | `tr_stkbal_update` stamps only one row per statement and only on UPDATE of `nowqty`/`nowqtyout`; native bulk resets are set-based → stock delta misses them until the 04:00 full read. | Keep daily full read mandatory; per-store sum check. |
| RD-4 | Medium | I | HQ `stkbal` for branch stores is HQ's own recalculation, lagging replication; we read HQ stkbal for all branches. | Treat the branch node as truth; reconcile. |
| RD-5 | Medium | V | `stkbalexpiry` holds signed rows (−qty for unknown-expiry outs) and synthetic `doccode='50'` placeholder-date rows; we read `itemqty > 0` only (`batches/stock_expiry.py:23-29`). | Net signed rows; flag placeholders as untracked; cap at `nowqty`. |
| RD-6 | Medium | V | A partial/split 25 receipt marks the whole 125 as received (`transits/…/sync_in_transit.py:91-100`, `:690`). HQ trigger adds received qty to the 125 line's `bonusqty`. | Remaining = 125 qty − Σ matched 25 lines. |
| RD-7 | Medium | V | Incremental windows by `docdate` (sales 2 days + 7-day catch-up; ledger 3 days) miss back-dated/late documents and post-posting edits; SOFTECH-deleted invoices stay in PurchaseHistory. | Weekly 35–60-day re-sync with delete; optional header delta on `stktransm.trans_time`. |
| RD-8 | Medium | I | Dead-stock/overstock/lost-margin use `items.itemcostprice` (card cost, never updated by the trigger), not `stkbal.nowcostprice`. | Value at `nowcostprice`. |
| RD-9 | Medium | I | Negative store balances dropped (`nowqty > 0`) before summing per branch → branch total overstated. | Sum signed, clamp after. |
| RD-10 | Medium | V | Demand engine excludes only 102/103/105; catalog also excludes HQ store 110 and closed/pending branches. | Use `unsellable_q`. |
| RD-12 | Low | V | 170 labelled «صرف مصروفات» (FRD-20 agrees — expense issue); 80 called "reservation sales" but it is an IN (115 out → 80 back → 180 out on delivery). Revenue on 115 only is correct. | Fix labels. |
| RD-13 | Low | V | Ledger mirror lacks `dblitemflag` → equal-`trans_time` lines ordered arbitrarily → false newqty "breaks". | Add column; sort by (trans_time, dblitemflag). |
| RD-14 | Low | V | `bonusqty` = received qty on 125 lines (not only purchasing); `storecode2` overloaded (dest store / source store / tax flag). | Document; fix newqty_check. |
| RD-15 | Info | I | 1–5% gross-profit gap candidates: `docvalue2` adjustments, `itemtrans='0'` lines at cost 0, return cost at return time. | Compare Σ lines vs `docvalue`. |
| RD-16 | Info | V | `stkbal` key is (storecode, itemcode); docstring says +branchcode. | Fix docstring. |

### 3.2 Finance, BI, treasury, delivery, e-invoice, insurance

| ID | Sev | Conf | Finding | Suggested fix |
|---|---|---|---|---|
| FRD-1 | Critical | V | See §1. | COGS = Σ transqty×newcostprice or `docvalue2` (same source as GLBranchCost). |
| FRD-2 | High | V | VAT removed per unit, not per line (`finance/queries/sybase_finance.py:540`, `:646-666`): SOFTECH net = `transprice_total − transqty×itemsalestax` when `additionaldiscp≠0`. Net sales minus VAT-inclusive returns (`sync_engine.py:453`). | Use SOFTECH's CASE on both 115 and 30. |
| FRD-3 | High | V | "SOFTECH gross profit" (`finance/gl/statements.py:399`, `crews/softech_returns.py:27`) is VAT-inclusive; SOFTECH's own reports are VAT-exclusive. | Strip VAT or relabel. |
| FRD-6 | High | V | Cash inflow sums every `branchesales` row > 0 (`sybase_accounting.py:425-437`) incl. refunds (30), credit (10), change discount (60), store credit (25). | Sign by doccode; treat 10/25/60 separately as `gl/sources/sales.py` does. |
| FRD-7 | High | V | `sybase_accounting.py` reads cheqtype 10/20 as cash/cheque (it is received/issued) and maps paymenttype codes '1'…'7' that don't exist; `CHQ-{cheqsno}` key repeats across branches/years. | Retire or align with the GL treasury reader; key (branch, cheqsno, date). |
| FRD-8 | High | V | Settlements count `cheqvalue` only; SOFTECH adds discount + tax + damgha + other (DW:467) → insurer withholding never clears 1341; supplier deductions leave 2341 high. | Add a deductions leg. |
| FRD-9 | High | V | A/P direction from party type, not cheqtype (`recon_ingest.py:177`) → supplier refund lowers what we owe. | Sign by cheqtype. |
| FRD-10 | High | V/I | A/P model ignores cash paid on the invoice (`docvaluepay` at HQ / `patientpayment` at branch) — likely the "unexplained" branch-supplier gap. | Subtract per invoice. |
| FRD-4 | Medium | V | `tr_pos_negsales` rewrites sale cost when a reserved 115 is delivered (180); our cost snapshots are one-time. | Re-sync last N months nightly. |
| FRD-5 | Medium | I | Inter-branch transfer markup not eliminated in the consolidated total. | Measure and eliminate. |
| FRD-11 | Medium | V | Bank balance posts on due date; SOFTECH uses `cheqcashdate`, deducts `cheqcashfees`, excludes refused cheques. | Align. |
| FRD-12 | Medium | V | Recon treats every ptcode ≠ 20 as a customer; GL reader uses ptcode = '10'. | Use '10'. |
| FRD-13 | Medium | I | SOFTECH's live branch accounting (`sacctrans`, `accdocnumbers`) is ignored (`confirm_finance_tables.py:38`). | Check row counts; use as a GL reconciliation source. |
| FRD-14 | Medium | V | CRM order status 80 is terminal in SOFTECH (`tr_piccrmorderstatus_ins`); our STATUS_MAP lacks it and still applies later 90/100 (`delivery/…/sync_crm_orders.py:36`). | Map 80; stop after it. |
| FRD-15 | Medium | I | e-receipts issued without checking SOFTECH's own `einv_transm` → possible double report to ETA. | Read and skip/flag. |
| FRD-16 | Medium | V | Claim reads filter `invdel=1` only; native also requires `fatcurrentstatus='15'` (open) (`insurance/sybase_queries.py:249/274/297`, `sync.py:91`). | Add the join or flag 90. |
| FRD-17 | Low | V | paymenttype 25 (store credit) has no GL rule (shows as `no_rule`, safe). | Add rules. |
| FRD-18 | Low | V | SOFTECH `intervaldocdate` moves after-midnight sales to the previous business day; we group by docdate. | Note for day-level compares. |
| FRD-19/20/21 | Info | V | `sp_mtob_profits*` sums 125 and 25 both positive (don't copy); 170/70 = expense issues; `chequeslevels` = credit limits, not cheque states. | — |

---

## 4. Copycat documentation errors (fix there so nobody codes from them)

- **RD-11:** `REBUILD-SPEC.md:34` and `POWERSCRIPT-POSTING-DECOMPILED.md:26` label
  110/125/140/150/160/170/190/195 as **IN**. The trigger is authoritative: `doccode < 100` = IN,
  `≥ 100` = OUT; `tr_stktransm` uses `lastdocnumberin` for `< 99`, otherwise `lastdocnumberout`.
- **FRD-20 / RD-12:** 170/70 are expense issues (صرف أصناف مصروفات), not a sale channel.

## 5. Confirmed correct (highlights)

- Rule `<100 IN / ≥100 OUT`; sales = 115 − 30 with positive `transqty`; `retqty` not double-subtracted;
  revenue on 115 only (80/180 not double-counted); pending `*5` tables not counted as sales.
- POS counters (`lastdocnumberout_cust` / `lastdocnumberin_cust` on row `'000'`, read N insert N+1),
  `paymentsno` per tender, idempotency (claim + `vf2` adoption + no retry on unknown commit), cancel
  deletes all 5 tables children-first. No triggers on `stktrans5`/`companiesitems5`/`branchesalescc5`.
- Purchase lines leave `newcostprice`/`trans_time` to the trigger; moving average
  `round(((nowqty*nowcost)+transprice_total)/newqty,4)` matches; we never write `stkbal`,
  `stkbalexpiry`, `r3*`; no accounting rows needed; return linking done by us as native does.
- 125 writer `counter_mode='none'` is correct (pre-bumping trips error 21193); single-row inserts.
- A/P settlement statements match the native capture; no `cheques` numbering by us.
- Points sign (`tr_picpoints`), branch-copy flag writes, single-row `items` writes, unchained pricing
  compare-and-set, `stkbal` coverage/rate writes not firing `tr_stkbal_update`.
- `newcostprice` as cost-at-sale (matches SOFTECH COGS); party balance formula; GL treasury cheqtype;
  purchase VAT from `docvalue3`; procurement 10/120 pairing.

---

## 6. Proposed fix batches (each needs owner approval; ⚠ = CLAUDE.md "stop and ask" area)

| Batch | Contents | Why first |
|---|---|---|
| **0 — Containment (config only)** | INS-1: line-edit flag OFF; check past add/undo-omit runs. PUR-1: verify every pushing branch has its own `db_host`. | Live stock / supplier-balance risk. |
| **1 — Write safety ⚠** | INS-1 code fix; PUR-1/T125-2 `ver_branch` identity check; PUR-3 error accumulation; INS-3 rowcount; INS-4 per-row tenders; INS-9/PER-1 docdate in keys; OFF-1 itemblock. | Prevents wrong posting / partial writes. |
| **2 — POS parity ⚠** | POS-1 nowqtyout, POS-2 fakka tender, POS-8 account code, POS-3 availability, POS-4 lock scope, POS-5 `stktransm_5` reconcile. | Touches checkout/settlement — needs native captures first. |
| **3 — Finance figures** | FRD-1 COGS, FRD-2/3 VAT, FRD-6 cash inflow, FRD-7 retire/align, FRD-8/9/10 A/P settlement. | Wrong figures shown to owners/BI. |
| **4 — Pricing & offers ⚠** | PRC-1 itemsalestax, PRC-2 itemstrans, PRC-4 tier comm rows, OFF-2/3/4. | Discount/pricing logic. |
| **5 — Read accuracy** | RD-1, RD-5, RD-6, RD-7, RD-8, RD-9, RD-10, RD-13, FRD-14, FRD-16, FRD-15. | Mirrors and reports. |
| **6 — Insurance edit completeness** | INS-2, INS-5…INS-12. | Correct but lower urgency once INS-1 is fixed. |
| **7 — Docs & hygiene** | Manifest corrections (INS-1, T125-5, POS-13), PRC-8, RD-11/12/16, Copycat doc fixes. | — |

**Before Batches 2 and 4:** several fixes depend on one native capture (`capture_save_sql`) on a
test copy — a native pending POS save with change discount, a native price save, a native type-3
offer, a native multi-item gift offer — plus the `items` trigger-binding check. These are cheap and
remove most of the "Inferred" labels.
