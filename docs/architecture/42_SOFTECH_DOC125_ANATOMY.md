# 42 — Native SOFTECH doc 125 «إذن صرف لفرع»: anatomy

**Status:** S0 of `docs/superpowers/plans/2026-11-29-branch-transfer-125.md` is complete. The live
rollback probes ran on 2026-11-29 and proved the insert (§9).
**Source:** read-only probe `manage.py probe_transfer_125`, 2026-11-29, on branch 150's own server.
- Snapshots: native 125s #26122 (3 lines, 150 → 170, received as 25 #33842 at 170), #26159, #26160 and
  #26161 at 150.
- Test fixture (user codes replaced): `apps/tests/fixtures/softech_125_native.json` (#26122).
- Also read: item master, `stkbal` and `stkbalexpiry` rows of #26122's items, and `lastdocnumbers` at 150.

Direct branch → branch 125s are common already. Last 30 days (transits mirror): 150 → 170 36 times,
130 → 150 27, 150 → 130 26, 130 → 170 24, 160 → 150 23. Of all 125s, 617 were issued by HQ and
101 / 97 / 86 / 73 / 57 by branches 150 / 160 / 130 / 170 / 140.

## 1. Header — `stktransm` (written on the ISSUING branch's own server)

| Column | Native value (#26122) | Source for the writer |
|---|---|---|
| branchcode | '150' | issuing branch |
| doccode | '125' | constant |
| docnumber | 26122 | allocated: `lastdocnumbers.lastdocnumberout` + 1 at the issuing branch (§5) |
| docdate | 2026-11-26 00:00 | today at midnight (`_TODAY_MIDNIGHT`) |
| supp_main_code | '' | constant '' |
| docnumber2 | NULL | NULL. The receipt (25) points back to us, not the other way. |
| comments | NULL | NULL (or a short note; the free-text candidate for the write attempt key is decided by the probe, §8) |
| docvalue | 570.27 | Σ line `transprice_total`, rounded to 2 decimals (570.2739) |
| cust_branch_code | '170' | receiving branch |
| origintaxp, custdiscp, specialdiscp | 0 | constant 0 |
| storecode | '150' | issuing store |
| docvaluepay, docvaluereturn, patientpayment, saleprice_extrap, docvalue3, docvaluepaybc | 0 | constant 0 |
| fatstatuscode | '10' | constant |
| ptcode | '00' | constant |
| ptclassifcode | NULL | NULL (the receipt 25 carries '1') |
| cust_branch_store | '170' | receiving store |
| fatcurrentstatus | '15' | constant |
| docwritedate, phcode, personnewbal, mitemsys, cashiercode, origdoc, refdoctorcode, docpaydue, vf1, vf2 | NULL | NULL |
| cust_professional | '' | constant '' |
| usercode | (user) | the approver's / packer's SOFTECH user code |
| trans_time | 10:03:24 | `getdate()` |
| table_dumped | = trans_time | **to confirm in the probe**: written by the client, or set by `tr_stktransm` |
| docvalue1 | 739.0 | Σ (line `itemsaleprice` × `transqty`) — sale value (81 + 198 + 2×230) |
| docvalue2 | 570.27 | = docvalue (cost value) |
| bcurrency, bcrate | 1, 1.0 | constant |
| docvaluebc | 570.27 | = docvalue |

## 2. Lines — `stktrans` (one row per item **and lot**)

| Column | Native value (line 3, item 88792) | Source for the writer |
|---|---|---|
| branchcode / doccode / docnumber / docdate / storecode | 150 / 125 / 26122 / 2026-11-26 / 150 | as the header |
| itemcode | '88792' | the item |
| transqty | 2.0 | packs; a part pack = strips / packqty, 5 decimals (§7) |
| transprice | 187.5749 | the issuing store's average cost **now**: `stkbal.nowcostprice` (187.5749 confirmed) |
| newqty | 3.0 | stock left after this line: `stkbal.nowqty` − Σ this item's qty so far in the document (5 → 3) |
| newcostprice | 187.5749 | = transprice (an issue does not change the average cost) |
| itemexpirydate | 2028-12-31 | the lot issued (an `stkbalexpiry.itemexpirydate` of that store) |
| itemsaleprice | 230.0 | `items.itemsaleprice` |
| itemsalestax | 0.0 | `items.itemsalestax` |
| itemsaleprice_tax | 202.4 | `items.itemcostprice` (list cost = sale × (1 − pharmacydiscp%), 230 × 0.88) |
| pharmacydiscp, additionaldiscp, custdiscp, specialdiscp, saleprice_extrap, bonusqty, retqty | 0 | constant 0 |
| transprice_total | 375.1498 | transprice × transqty |
| origintaxp | 1.0 | constant 1.0 |
| dblitemflag | 2 | line number, 1-based, unique within the document (order of entry; #26122 stored 3, 1, 2) |
| r_docnumber | 0 | constant 0 |
| r_docdate | 1900-01-01 | constant 1900-01-01 |
| suppliercode | '0' | constant '0' |
| r_doccode, s_doccode, s_docdate, item_partno, costcentercode, table_dumped, vf1–vf4, promsno, promtype | NULL | NULL (`item_partno`: the lot's `stkbalexpiry.batchno` when it has one, as the POS writer does — to confirm) |
| s_docnumber | 0 | constant 0 |
| usercode / trans_time | as the header | as the header |
| personcode | '170' | receiving branch |
| storecode2 | '170' | receiving store |
| rcostprice | 187.5749 | = transprice |

## 3. Lots and expiry

- There is **no side table keyed by the document.** Of the `%expir%` tables (`stkbalexpiry`,
  `stkbalexpiry_ash`, `_errors`, `_ssb9`, `_wsf2`, `_wsm`, `stkbalexpiryneg`), none has rows for the
  document's (branchcode, doccode, docnumber).
- The lot is the line's **`itemexpirydate`**. One item from two lots = two lines.
- Balances by lot live in **`stkbalexpiry`** (storecode, itemcode, itemexpirydate, itemqty, branchcode
  always '0', batchno, …). Example at 150: item 93933 holds 18 of expiry 2029-05-05 and 2.66667 of
  2029-10-10.
- They change through `sp_expirytrans`, called by `tr_stktrans` (as the invoice writer documents). The
  probe confirms the exact effect (§9).

## 4. Triggers

- **`tr_stktransm`** on the header and **`tr_stktrans`** on the lines. **Their source text is hidden**
  (syscomments status 5, NULL text), so we can only observe their effects.
- Evidence of their work: `stkbal.modif_lastupdate` of #26122's items equals the document's
  `trans_time` (2026-11-26 10:03:24), so the trigger updated the stock row. Procedures
  `sp_expirytrans` and `sp_stkbalexpiry_from_stkbal` exist.
- **Transaction mode:** the native client runs **unchained**, with explicit `begin tran` / `commit`.
  jConnect's `setAutoCommit(False)` (chained) makes `sp_expirytrans` fail with error 2732. The writer must
  send the whole document as **one batch** with `set chained off … begin tran … commit/rollback`,
  reusing the invoice writer's proven engine (`apps/invoices/writer.py::_insert_sql`, `_sql_literal`,
  `_run_batch_lastrow`, `_run_batch_sets`, `config.sybase.apply_write_batch_timeout`).

## 5. Document number

- Doc 125 at a branch is counted by **`lastdocnumbers.lastdocnumberout`** (branch 150: 26161 = the newest
  125). Doc 25 (receipts) uses `lastdocnumberin` (29005, while the newest 25 is 29001, so other inward
  documents share that counter).
- The writer reads `lastdocnumberout + 1` **holdlock** in the batch and uses it as the docnumber.
- **It must NOT update the counter.** The hidden `tr_stktransm` writes `lastdocnumberout` itself on the
  header insert (26161 → 26162 inside the transaction), as its visible sibling `tr_stktransm5` does.
  Updating it ourselves, before or after, makes the trigger refuse with «Error On OUT S/No» (§9).
- Whether any other outgoing document shares `lastdocnumberout` is a probe check (§8).

## 6. Link to the receipt (doc 25)

- The receiving branch saves its own 25 on its own server, with its own number (170: #33842).
- It points back with **`docnumber2` = the issue's docnumber AND `cust_branch_code` = the issuing branch**
  (also `cust_branch_store`).
- Both are needed: numbers are per branch. `softech_125.receipt_for(conn, issuing_branch, docnumber)`
  filters on both.
- Our transits mirror already pairs 125 ↔ 25 this way.

## 7. Strips (part packs)

- `transqty` and `stkbal.nowqty` hold packs with 5 decimals. Item 93933 (packqty 3) shows stock 20.66668
  and a line `newqty` 20.33334: one strip = 0.33333 pack.
- Writer rule: `transqty = round(strips / packqty, 5)`, half-up, the same as the POS writer.

## 8. Checks for the rollback probe (task 4)

1. Insert one document copying #26122's shape (qty 1, two lines, one item over two lots if the store has
   it). Read back every column and compare with §1–§2.
2. `table_dumped` on the header: client value or trigger?
3. Stock effect inside the transaction: `stkbal.nowqty` / `modif_lastupdate` and the `stkbalexpiry` lot rows
   before vs after the insert. Does the trigger decrement the right lot, from `itemexpirydate`?
4. Does the trigger validate `newqty` (as the invoice writer notes) and refuse a wrong one?
5. Does `lastdocnumberout` move by the trigger, or only by our update?
6. A free-text column for the write attempt key: decided = header `vf2` (§10); `comments` is left to users.
7. After ROLLBACK: 0 rows, stock and counters unchanged.

## 9. Probe result (2026-11-29, owner-approved, branch 150)

Run: `probe_transfer_125_write --branch 150 --like-doc 26122 --lines 2 --confirm`. `SOFTECH_PROBES_ENABLED`
was on in the worktree settings only, for each run.
- The plan copied two of #26122's lines (items 130983 and 88792, 1 pack each, live lots), receiver 170.

| Attempt | Batch order | Result |
|---|---|---|
| 1 | holdlock read `lastdocnumberout` (26161) → insert header #26162 + lines → update counter to 26162 | refused by the trigger: **«Error On OUT S/No»** |
| 2 | holdlock read → **update counter to 26162 first** → insert header #26162 + lines | refused, **same message** |

**After each attempt** (read-only check): counter still 26161, no #26162 / #26163, stock of both items
unchanged (`modif_lastupdate` still 2026-11-26 10:03:24), `@@trancount` 0. **Nothing was left.**

What we learned:
- The rule is neither «number = counter + 1, counter updated afterwards» nor «counter = number when the
  header goes in».
- The trigger text is hidden, as is `sp_expirytrans`'s (syscomments status 7). The server is **ASE 12.5.2
  (2004)**, which has no monitoring tables (`monSysSQLText` absent), so the native screen's own SQL cannot
  be captured there.
- The visible sibling trigger `tr_stktransm5` (POS table) shows SOFTECH's pattern. **The trigger itself
  writes the counter** (`update lastdocnumbers set lastdocnumberout = @docnumber from lastdocnumbers,
  inserted where …`), choosing the counter by doccode (< 99 → `lastdocnumberin`, else
  `lastdocnumberout`) and, for that table, the `'000'` row.
- `lastdocnumbers_date`, `lastdocnumberstt` and `lastdocnumbers_inv` hold no rows for branch 150. Node 150's
  `lastdocnumbers` has two rows: `'000'` (lastdocnumberout 5) and `'150'` (26161).

### Targeted runs (same night, owner-approved; stage markers show how far the batch got)

| Run | Variant | Stages reached | Result |
|---|---|---|---|
| A | counter updated first | allocated → counter updated → **refused at the header insert** | «Error On OUT S/No» |
| B | **counter left alone** | allocated → header → line 1 → line 2 | **no error**; verified (26162, 1 header, 2 lines), rolled back |
| C | counter left alone, full capture | — | verified; read-back = builder (**0 column diffs**, header and both lines); rolled back |

What the hidden triggers did inside run C's transaction (before → after the insert):
- **`lastdocnumberout`** 26161 → **26162**: the trigger writes the counter.
- **`stkbal.nowqty`**: 130983 2 → 1, 88792 3 → 2; `modif_lastupdate` set to the save time.
- **`stkbalexpiry`**: exactly the line's lot went down (130983 lot 2028-03-03 2 → 1; 88792 lot 2028-12-31
  2 → 1; its 2029-05-05 lot untouched). `sp_expirytrans` works in the unchained batch.
- **Header `table_dumped`**: NULL → the save time (the trigger). Line `table_dumped` stays NULL.
- **After rollback**: stock 2 / 3, counter 26161, no document.

**Result: the direct writer's insert is proven.**
- It is ONE unchained batch: read `lastdocnumberout + 1` holdlock, insert the builder's header and lines,
  never update the counter, never set `table_dumped`.
- This is now the default (`DEFAULT_COUNTER_MODE = 'none'`).

§8 answered:
1. Shape: 0 diffs.
2. `table_dumped`: the trigger.
3. Stock and lot effects: the trigger, by the line's `itemexpirydate`.
4. `newqty` as computed was accepted.
5. The counter moves by the trigger.
6. Reference column: **header `vf2`** (decided 2026-12-05, see §10). The builder stamps it with the attempt key
   `TR<n>`; the batch guards on it (`probe_transfer_125_write --stamp TR<n>` proves the stamp survives the triggers).
7. Rollback is clean.

Report: `media/reports/softech_125/probe_150_20261129_030038.json` (kept outside the repo).

## 10. Read-only check, 2026-12-05: the reference column and the stores

Read-only query over the last 90 days of native 125s (about 3,700 documents):
- **`vf2` is set on 0 of them** (header). Native screens never use it, so it is safe as the write attempt
  key. The builder stamps the header's `vf2` with `TR<n>`; lines keep `vf2` NULL.
- **Receiving store = the receiving branch code**, HQ included (`cust_branch_store` = `cust_branch_code`).
- **Branches issue from `storecode = branchcode`.** Only HQ uses several stores.

The batch (`writer_125.batch_sql`) now starts with `set lock wait 30`, and right after the counter
`holdlock` runs the in-batch guard: count and max docnumber of 125s with the same `vf2` at the branch. When one
exists the inserts are skipped and nothing commits (`existing`, `existing_count` in the status row).

The batch commits only when `@exn = 0 and @hdr = 1 and @lines = <n> and @err = 0` and the transaction is still
open (`@@trancount > 0`) — the `@err = 0` part added 2026-12-06 (R17): an insert that raised an error never commits,
even when the counts look right. Two batches with the same key at once are kept apart by that guard plus the
counter update (holdlock read here, and the hidden trigger's `lastdocnumberout` write on the header insert): they
deadlock on `lastdocnumbers` and SOFTECH rolls one back as the deadlock victim (unclear → its retry looks the stamp
up first).
