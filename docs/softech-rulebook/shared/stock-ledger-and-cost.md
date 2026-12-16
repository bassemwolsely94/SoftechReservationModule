# Shared rules: stock ledger, balance and cost price

What SOFTECH does when a line is inserted into `stktrans` (`tr_stktrans`) and a header into
`stktransm`. Marks and evidence roots are explained in [../README.md](../README.md). Evidence paths
are relative to `Softech-Copycat/`. `tr_stktrans` is stored as a few very long lines: its logic is on
line 3 of `recovered/decrypted/trigger_tr_stktrans.sql` and the rules name the trigger's own block
comments. The decrypted text is the HQ copy (node `100`); see REP-1.

### STK-1  doccode below 100 adds stock, 100 and above removes it

- Statement: `transqty` is always a positive amount. The direction comes only from the doccode,
  converted to an integer: below 100 is IN (stock goes up), 100 and above is OUT.
- Worked example (made-up): doccode 10 purchase, `transqty` 12 -> store balance +12. doccode 120
  purchase return, `transqty` 3 -> -3. doccode 125 branch issue, 5 -> -5. doccode 25 branch receipt,
  5 -> +5. doccodes 80 and 30 are IN; 110, 115, 120, 125, 170, 180 are OUT.
- Tables and columns: `stktrans.doccode`, `stktrans.transqty`, `stkbal.nowqty`.
- Trigger, proc or screen: `tr_stktrans` blocks `/* 4.1 */` (IN) and `/* 4.2 */` (OUT);
  `sp_stores_stkbal_from_stktrans` (reconciliation).
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`if @doccode_I < 100`);
  `recovered/db_procs/proc_sp_stores_stkbal_from_stktrans.sql:55`. Corrections applied: doccodes
  110, 125, 140, 150, 160, 170, 190, 195 are OUT, not IN (`REBUILD-SPEC.md:34`, audit RD-11,
  `audit:206-208`); doccodes 170 and 70 are expense issue and its return, not a sale channel (audit
  RD-12 / FRD-20, `audit:209`, `audit:172`); also `REBUILD-SPEC.md:33` lists 20, 25, 40, 50, 70, 90, 95
  as OUT, which is wrong for the same reason (all below 100, so IN).
- Confidence: V
- Parity test: `parity:purchase:STK-1` (planned), `parity:purchase-return:STK-1` (planned)

### STK-2  The trigger computes `newqty` and rewrites the line

- Statement: for every counted line the trigger reads `stkbal.nowqty` for (`storecode`, `itemcode`),
  computes `newqty = round(nowqty +/- transqty, 5)`, and then writes `newqty`, `newcostprice` and
  `trans_time` onto the inserted `stktrans` row, overwriting whatever the writer supplied. Two
  rounding snaps apply. IN: when `(int(newqty)+1) - newqty` is within 0.0001 of zero, `newqty` becomes
  the next whole number. OUT: when `newqty` is within 0.0001 of zero it becomes 0 and the working
  `transqty` is replaced by the old balance; otherwise when `newqty - int(newqty)` is within 0.0001
  of zero, `newqty` becomes the whole number.
- Worked example (made-up): balance 4.00000, IN 0.99995 -> 4.99995 snaps to 5.00000 (the stored
  `transqty` stays 0.99995). Balance 3.00000, OUT 2.99996 -> 0.00004 snaps to 0 and the working
  `transqty` becomes 3.00000.
- Tables and columns: `stkbal.nowqty`, `stktrans.newqty`, `newcostprice`, `trans_time`, `transqty`.
- Trigger, proc or screen: `tr_stktrans` blocks `/* 4.1 */`, `/* 4.1.1 */`, `/* 4.2 */`, and the
  final `update stktrans set newqty, newcostprice, trans_time` (error 21240).
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (blocks above; the final update after
  `raiserror 21235`); `audit:218` (purchase lines leave `newcostprice` and `trans_time` to the trigger).
- Confidence: V
- Parity test: `parity:purchase:STK-2` (planned), `parity:stock-count:STK-2` (planned)

> **SOFTECH defect:** the snaps are not symmetrical and they change `newqty` by up to 0.0001 from
> balance plus or minus quantity, while `stktrans.transqty` keeps the original value. A ledger replay
> (balance + qty) can differ from `newqty` by the snap. Writers must apply the same arithmetic in
> Decimal and not "correct" it.

### STK-3  A missing balance row is created on the fly

- Statement: if no `stkbal` row exists for (`storecode`, `itemcode`) the trigger inserts one with
  zero balance, `openqty = 0`, `opendate` = the document date, and `opencostprice = nowcostprice` set
  to the line's `transprice` for an IN document or to the item card cost `items.itemcostprice` for an
  OUT document. The row copies `items.itemexpiry`, the user and the branch. A failure raises 21110.
- Worked example (made-up): first ever purchase of item 5001 in store 101, `transprice` 40.0000 ->
  new row with `nowqty` 0, `nowcostprice` 40.0000, then the normal IN step brings it to the new
  balance.
- Tables and columns: `stkbal` (`storecode`, `itemcode`, `openqty`, `opendate`, `opencostprice`,
  `nowqty`, `nowcostprice`, `itemexpiry`, `usercode`, `branchcode`, `monthlyqty`, `maxnowqty`,
  `nowqtyout`, `opentrans`, `nowqtyhq`, `rcostprice`, `onorderqtymonths`, `maxnowqtymonths`).
- Trigger, proc or screen: `tr_stktrans` block `/* 3.1 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 3.1 */`, `raiserror 21110`).
  `stkbal` is keyed by (`storecode`, `itemcode`) only (audit RD-16, `audit:176`).
- Confidence: V
- Parity test: `parity:purchase:STK-3` (planned)

### STK-4  Purchases and receipts use a weighted-average cost on the line total

- Statement: for IN doccodes 10, 15, 25 and 40, when both the old balance and the new balance are
  above zero, the new cost is `round(((nowqty * nowcostprice) + transprice_total) / newqty, 4)`. If
  either balance is zero or below, the new cost is `round(transprice, 4)`. The new cost goes to
  `stkbal.nowcostprice` and to `stktrans.newcostprice`. The formula uses `transprice_total`, the
  line total as stored, not `transqty * transprice`.
- Worked example (made-up): balance 10 at cost 20.0000, purchase of 10 with `transprice_total`
  300.0000 -> `newqty` 20, new cost `round((200 + 300) / 20, 4)` = 25.0000. Balance 0, purchase of 6
  with `transprice` 40.0000 -> cost 40.0000.
- Tables and columns: `stktrans.transprice`, `transprice_total`, `newcostprice`;
  `stkbal.nowqty`, `nowcostprice`.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.1.2 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.1.2 */`); matches `audit:218-219`.
  Correction applied: `REBUILD-SPEC.md:66-69` calls the formula inferred, says money has 2 decimals (the trigger rounds cost to 4 and totals are numeric(13,4)) and uses unit cost times
  `transqty`; the trigger uses the stored line total.
- Confidence: V
- Parity test: `parity:purchase:STK-4` (planned), `parity:transfer-receive:STK-4` (planned)

> **SOFTECH defect:** because the line total is used, a discount, a bonus quantity or a total that
> is not exactly `transqty * transprice` changes the average. A zero-cost bonus line with a total of 0
> dilutes cost; there is no check that total and price agree. Writers send the same `transprice_total`
> the native screen would and never recompute it.

### STK-5  Other IN documents keep the current cost; returns of reserved sales keep the line cost

- Statement: for IN doccodes other than 10, 15, 25 and 40 the new cost is the current
  `stkbal.nowcostprice` (rounded to 4). The exception is doccode 30 or 80 whose `s_doccode` starts
  with `'1'` (a return of a sale): the cost is the `newcostprice` the writer put on the line, and
  `stkbal.nowcostprice` is not updated (only `nowqty`).
- Worked example (made-up): customer return (30, `s_doccode` '115') of 2 units; the line carries
  `newcostprice` 18.5000 (the sale's cost), card balance cost is 20.0000 -> the line keeps 18.5000
  and `stkbal.nowcostprice` stays 20.0000.
- Tables and columns: `stktrans.s_doccode`, `stktrans.newcostprice`; `stkbal.nowcostprice`.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.1.3 */` (`@is_reserve = substring(s_doccode,1,1)`,
  `@updt_whcost = '0'`).
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.1.3 */`).
- Confidence: V
- Parity test: `parity:customer-return:STK-5` (planned)

> **SOFTECH defect:** the test is only "first character of `s_doccode` is 1", so it is also true for
> 110, 120 and 125 as source codes. This is why the customer-return writer must set `s_doccode`
> exactly as the native screen does. What the meaning "reserve" stands for is not recovered (G).

### STK-6  OUT documents sell at the current cost

- Statement: for OUT doccodes the new cost is the current `stkbal.nowcostprice` rounded to 4, and
  that is what `stktrans.newcostprice` records (cost at the time of the movement). The balance cost
  does not change. The exception is doccode 115 or 180 whose `s_doccode` starts with `'1'`: the
  line's own `newcostprice` is kept and the balance cost is not updated.
- Worked example (made-up): balance cost 25.0000, sale of 4 -> line `newcostprice` 25.0000, balance
  cost stays 25.0000, cost of goods for the line 100.00.
- Tables and columns: `stktrans.newcostprice`; `stkbal.nowcostprice`.
- Trigger, proc or screen: `tr_stktrans` blocks `/* 4.2.1 */`, `/* 4.2.2 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.2.1 */`); `audit:225`
  (`newcostprice` as cost at sale matches SOFTECH COGS).
- Confidence: V
- Parity test: `parity:purchase-return:STK-6` (planned), `parity:transfer-send:STK-6` (planned)

### STK-7  A balance below zero is refused unless the branch allows it

- Statement: after the new balance is computed, a null balance or cost raises 21220. A negative
  `newqty` is refused with 21225 unless `branches.negbal = 1` for the document's branch. A negative
  cost is replaced by 0. The refusal rolls back the whole insert.
- Worked example (made-up): balance 2, OUT 3, `branches.negbal` 0 -> 21225, nothing saved. With
  `negbal` 1 the balance becomes -1 and the document posts. G: when `branches.negbal` is NULL or the
  branch has no row, `@allow_negbal <> 1` is unknown or the variable keeps its value, and the result
  depends on the server's `ansinull` setting. Native-capture case: negative balance with no `branches`
  row or a NULL `negbal`.
- Tables and columns: `branches.negbal`, `stkbal.nowqty`, `stkbal.nowcostprice`.
- Trigger, proc or screen: `tr_stktrans` (after block `/* 4.3 */`).
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`raiserror 21220`, `raiserror 21225`);
  `audit:82` (PUR-4: 21225 and 21220 must be treated as definite failures).
- Confidence: V
- Parity test: `parity:purchase-return:STK-7` (planned), `parity:transfer-send:STK-7` (planned)

### STK-8  Items with `itemtrans = '0'` never touch the balance

- Statement: for an item whose card has `itemtrans = '0'` (not stock-tracked) on the node's own
  branch, the trigger sets `stktrans.newcostprice = 0` and `trans_time`, copies the line to the
  replication table when the node is not HQ (REP-2), and stops. `stkbal` is not read or written, and
  `newqty` is left as the writer supplied it. For another branch's line it just returns.
- Worked example (made-up): service item 9001 (`itemtrans '0'`) sold on branch 130: `newcostprice` 0,
  no `stkbal` row, no lot.
- Tables and columns: `items.itemtrans`, `stktrans.newcostprice`, `stktrans.trans_time`.
- Trigger, proc or screen: `tr_stktrans` blocks `/* 2.1.1 */` (own branch) and `/* 2.2 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:1` and `:3` (`/* 2.1.1 */`, `/* 2.2 */`);
  `audit:175`, RD-15 (`itemtrans='0'` lines at cost 0 can explain a 1-5% gross-profit gap).
- Confidence: V
- Parity test: `parity:purchase:STK-8` (planned)

### STK-9  The HQ-replica path updates the balance and two linked rows

- Statement: when the line's `branchcode` is not the node's own branch (HQ receiving a branch's
  line), the trigger recomputes `newqty` from HQ's own `stkbal`, updates `stkbal.nowqty` (and
  `nowcostprice` unless the reserve rule in STK-5 or STK-6 applies; errors 21200 and 21210) and
  returns. It does not refuse negative balances, does not rewrite the `stktrans` row, does not call
  the lot procedure (LOT-8) and does not copy to `r3stktrans`. Blocks `/* 4.1.5.1 */` (doccode 30:
  `docvaluereturn` on the 115 header, STK-11) and `/* 4.1.6 */` (doccode 25 at node 100: `bonusqty` on
  the 125 line, STK-10) run before the `/* 4.3 */` return, so they also apply on this path.
- Worked example (made-up): branch 130 posts a purchase of 10 on its own node. HQ later receives the
  line and raises HQ's `stkbal.nowqty` for that store by 10.
- Tables and columns: `stkbal.nowqty`, `stkbal.nowcostprice`, `stktransm.docvaluereturn`,
  `stktrans.bonusqty`.
- Trigger, proc or screen: `tr_stktrans` blocks `/* 4.3 */`, `/* 4.1.5.1 */`, `/* 4.1.6 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.3 */`, `raiserror 21200`,
  `raiserror 21210`); `audit:35-38` (HQ copy and replica path); `audit:165` (RD-4).
- Confidence: V
- Parity test: `parity:transfer-receive:STK-9` (planned)

### STK-10  A receipt (doccode 25) adds to `bonusqty` on the issuing 125 line, at HQ

- Statement: at node `100`, an IN line of doccode 25 adds its `transqty` to `stktrans.bonusqty` of
  the 125 line it answers, found by `branchcode = inserted.personcode`, `docnumber = s_docnumber`,
  `docdate = s_docdate`, `storecode = storecode2`, same `itemcode` and `dblitemflag`. Failure raises
  21165. A partial or split receipt therefore still stamps the issuing line.
- Worked example (made-up): 125 line of 10 units, `bonusqty` 0. A 25 receipt line of 4 units makes
  `bonusqty` 4; a second receipt of 6 makes it 10.
- Tables and columns: `stktrans.bonusqty`, `personcode`, `s_docnumber`, `s_docdate`, `storecode2`.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.1.6 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.1.6 */`, `raiserror 21165`);
  audit RD-6 and RD-14 (`audit:167`, `audit:174`).
- Confidence: V
- Parity test: `parity:transfer-receive:STK-10` (planned)

### STK-11  A customer return (doccode 30) adds to `docvaluereturn` on the sale header

- Statement: for a doccode 30 line with a non-null `r_docnumber`, the trigger adds the line's
  `transprice_total` to `stktransm.docvaluereturn` of the 115 header with the same `branchcode`,
  `docnumber = r_docnumber` and `docdate = r_docdate`. Failure raises 21150.
- Worked example (made-up): sale 115 number 9001 has `docvaluereturn` 0. A return line with total 45.50
  makes it 45.5000; a second return line of 10.00 makes it 55.5000.
- Tables and columns: `stktrans.r_docnumber`, `r_docdate`, `transprice_total`;
  `stktransm.docvaluereturn`.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.1.5.1 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.1.5.1 */`, `raiserror 21150`).
  The accumulation of `stktrans.retqty` on the sale line is done by PowerScript, not the trigger:
  `SQLHANDLE-MINED-POSTING.md:92-95`.
- Confidence: V
- Parity test: `parity:customer-return:STK-11` (planned)

### STK-12  The trigger reads one row of `inserted`

- Statement: all values are read with `select @x = col from inserted`, so only one row of a
  multi-row INSERT supplies the variables, while the `update ... from inserted` statements touch every
  inserted row. Every posting INSERT into `stktrans` and `stktransm` must therefore be a single-row
  statement.
- Worked example (made-up): an `INSERT ... SELECT` of 5 lines into `stktrans`: `stkbal` moves for one
  line's quantity only, and every inserted item's `stkbal.nowqty` is set to that single computed value
  (and all 5 lines get that line's `newqty`).
- Tables and columns: `stktrans`, `stktransm`, `stkbal`.
- Trigger, proc or screen: `tr_stktrans`, `tr_stktransm`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:1` (first `select ... from inserted`);
  `audit:31-34` (every posting trigger is insert-only; INSERT posts), `audit:221` (125 writer uses
  single-row inserts), INS-1 (an `INSERT ... SELECT` posts; `audit:49`).
- Confidence: V
- Parity test: `parity:transfer-send:STK-12` (planned), `parity:stock-count:STK-12` (planned)

> **SOFTECH defect:** multi-row inserts silently corrupt balances. Our writers insert one line per
> statement inside one transaction.

### STK-13a  `tr_stkbal_update` only stamps `modif_lastupdate`

- Statement: an UPDATE of `stkbal.nowqty` or `stkbal.nowqtyout` sets `modif_lastupdate = getdate()`
  for one (`storecode`, `itemcode`) row (the first row of `inserted`). It does not change quantities.
  `tr_stktrans` does not maintain `nowqtyout`.
- Worked example (made-up): `stkbal.nowqty` updated from 20 to 25 for store 101, item 5001 ->
  `modif_lastupdate` set to now for that row only.
- Tables and columns: `stkbal.nowqty`, `nowqtyout`, `modif_lastupdate`.
- Trigger, proc or screen: `tr_stkbal_update`.
- Evidence: `recovered/decrypted/trigger_tr_stkbal_update.sql:1`; `audit:164` (RD-3, one row per
  statement).
- Confidence: V
- Parity test: `parity:stock-count:STK-13a` (planned)

> **SOFTECH defect:** a set-based bulk update stamps only one row, so our stock delta read misses the
> rest until the full read. Stock-count posting (stage 4) must not rely on `modif_lastupdate` for
> change detection.

### STK-13b  The native POS keeps `nowqtyout` for pending orders

- Statement: the native POS adds the quantity to `stkbal.nowqtyout` when it saves a pending order and
  subtracts it on settle or delete. This is application SQL, not a trigger.
- Worked example (made-up): pending order of 3 units -> `nowqtyout` +3; settled -> -3.
- Tables and columns: `stkbal.nowqtyout`.
- Trigger, proc or screen: native POS screens.
- Evidence: `SQLHANDLE-MINED-POSTING.md:70-71` (embedded SQL `nowqtyout = nowqtyout +/- ?`);
  `audit:61` (POS-1).
- Confidence: I
- Parity test: `parity:stock-count:STK-13b` (planned)
