# Shared rules: expiry lots (`stkbalexpiry`, `sp_expirytrans`)

How SOFTECH keeps the per-expiry-date balance of an item in a store. Marks and evidence roots are
explained in [../README.md](../README.md). Evidence paths are relative to `Softech-Copycat/`.
`sp_expirytrans` is one long line (line 1); rules name its block comments.

### LOT-1  Lots are touched only for expiry-tracked lines that carry an expiry date

- Statement: after `tr_stktrans` has updated `stkbal` and rewritten the `stktrans` row, it calls
  `sp_expirytrans` only when `items.itemexpiry = '1'` and the line's `itemexpirydate` is not null. The
  call passes `storecode`, `itemcode`, `itemexpirydate`, the working `transqty` (which STK-2 may have
  replaced by the old balance), `transtype` `'i'` for doccode below 100 and `'o'` otherwise, and
  `batchno = stktrans.item_partno`. Items that are not expiry-tracked, or lines without an expiry date,
  never create or change a lot row.
- Worked example (made-up): purchase line of 12 with expiry 2028-03-31 of an `itemexpiry '1'` item ->
  one call, type `i`. The same line for an item with `itemexpiry '0'` -> no call, no lot.
- Tables and columns: `items.itemexpiry`, `stktrans.itemexpirydate`, `stktrans.item_partno`,
  `stkbalexpiry`.
- Trigger, proc or screen: `tr_stktrans` (end of the trigger), `sp_expirytrans`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`if @itemexpiry='1' and @itemexpirydate
  is not null`, `execute @ret_value = sp_expirytrans`); `recovered/decrypted/proc_sp_expirytrans.sql:1`
  (parameter list). `audit:92` (T125-1: our writer wrongly requires a lot for non-expiry items).
- Confidence: V
- Parity test: `parity:purchase:LOT-1` (planned), `parity:transfer-send:LOT-1` (planned)

### LOT-2  A lot is identified by store, item and expiry date only

- Statement: the lot lookup is `storecode`, `itemcode`, `itemexpirydate`. `batchno` is written when a
  lot is created but is never part of the match, so two batch numbers with the same expiry date share
  one row (the second one adds to the first).
- Worked example (made-up): lot (store 101, item 5001, 2028-03-31) holds 6 under batch B1. A purchase
  line of 4 with batch B2 and the same date makes the quantity 10; `batchno` stays B1.
- Tables and columns: `stkbalexpiry.storecode`, `itemcode`, `itemexpirydate`, `itemqty`, `batchno`.
- Trigger, proc or screen: `sp_expirytrans`, all `where` clauses.
- Evidence: `recovered/decrypted/proc_sp_expirytrans.sql:1` (blocks `/* 100.10 */`, `/* 100.20 */`);
  `audit:94` (T125-3: SOFTECH keys lots by store, item and expiry only).
- Confidence: V
- Parity test: `parity:purchase:LOT-2` (planned), `parity:transfer-receive:LOT-2` (planned)

### LOT-3  An IN movement creates the lot when it does not exist

- Statement: for type `i`, when no row exists, the procedure inserts one with `branchcode '0'`,
  `suppliercode '0'`, `itemqty = transqty`, `doccode '0'`, `docnumber 0`, `docdate 1900/01/01` and
  `batchno` from the line. A failure returns 22100.
- Worked example (made-up): no lot for (101, 5001, 2028-03-31); purchase of 12 -> new row with
  `itemqty` 12.0000 and the batch number typed on the line.
- Tables and columns: `stkbalexpiry` (all of the columns above).
- Trigger, proc or screen: `sp_expirytrans`, block `/* 100.10.10 */`.
- Evidence: `recovered/decrypted/proc_sp_expirytrans.sql:1` (`/* 100.10.10 */`, `return 22100`).
- Confidence: V
- Parity test: `parity:purchase:LOT-3` (planned)

> **SOFTECH defect:** the lot row does not record which document created it (`doccode '0'`,
> `docnumber 0`, date 1900-01-01 are constants). A lot cannot be traced to a purchase from this table.
> Parity cannot match lots to documents, only to the (store, item, expiry) key and the quantity.

### LOT-4  An IN movement on an existing lot adds the quantity, with an upward snap

- Statement: for type `i`, with an existing row, the new quantity is `round(itemqty + transqty, 5)`.
  When `(int(new) + 1) - new` is within 0.0001 of zero, the new quantity becomes `int(new) + 1`.
  The row is updated (failure returns 22120).
- Worked example (made-up): lot 4.00000, IN 0.99995 -> 4.99995, snapped to 5.00000.
  Lot 6.00000, IN 4.00000 -> 10.00000.
- Tables and columns: `stkbalexpiry.itemqty`.
- Trigger, proc or screen: `sp_expirytrans`, block `/* 100.10.20 */`.
- Evidence: `recovered/decrypted/proc_sp_expirytrans.sql:1` (`/* 100.10.20 */`, `return 22120`).
- Confidence: V
- Parity test: `parity:purchase:LOT-4` (planned), `parity:transfer-receive:LOT-4` (planned)

### LOT-5  An OUT movement on a missing lot creates a negative row and succeeds

- Statement: for type `o`, when no row exists for the key, the procedure inserts a row with
  `itemqty = -transqty` (same constants as LOT-3) and returns 0, so the document posts. A failure to
  insert returns 22130.
- Worked example (made-up): no lot for (101, 5001, 2028-03-31); sale of 3 -> row with `itemqty`
  -3.0000. A later purchase of 5 for the same date makes it 2.0000 (LOT-4).
- Tables and columns: `stkbalexpiry.itemqty` (negative values allowed).
- Trigger, proc or screen: `sp_expirytrans`, block `/* 100.20.10 */`.
- Evidence: `recovered/decrypted/proc_sp_expirytrans.sql:1` (`/* 100.20.10 */`, `return 22130`);
  `audit:166` (RD-5: signed rows, minus quantity for unknown-expiry outs).
- Confidence: V
- Parity test: `parity:purchase-return:LOT-5` (planned), `parity:transfer-send:LOT-5` (planned)

> **SOFTECH defect:** an OUT of a lot that does not exist is not refused, it records a negative lot.
> Reads of `stkbalexpiry` that take only `itemqty > 0` miss these rows. Our own writers must still
> choose real lots (first expired, first out) and must not rely on SOFTECH to refuse a wrong date.

### LOT-6  An OUT movement on an existing lot subtracts, deletes at zero, and may go negative

- Statement: for type `o`, with an existing row, the new quantity is `round(itemqty - transqty, 5)`.
  If the new quantity is within 0.0001 of zero it becomes 0 and `transqty` is treated as the whole
  old quantity; otherwise if its fractional part is within 0.0001 of zero it becomes the whole number.
  Then: old quantity greater than `transqty` -> update (22140); equal -> the row is deleted (22150);
  smaller -> the row is updated to the negative result (22160), it is not deleted.
- Worked example (made-up): lot 10, OUT 4 -> row 6. Lot 4, OUT 4 -> row deleted. Lot 3, OUT 5 -> row
  -2. Lot 3.00000, OUT 2.99996 -> 0.00004 snaps to 0, `transqty` becomes 3, equal -> row deleted.
- Tables and columns: `stkbalexpiry.itemqty`.
- Trigger, proc or screen: `sp_expirytrans`, block `/* 100.20 */` (including the commented-out older
  snap and the active `/* 100.20.20 */` snaps).
- Evidence: `recovered/decrypted/proc_sp_expirytrans.sql:1` (`return 22140`, `22150`, `22160`).
- Confidence: V
- Parity test: `parity:purchase-return:LOT-6` (planned), `parity:stock-count:LOT-6` (planned)

### LOT-7  Any lot failure rolls back the whole document

- Statement: `tr_stktrans` takes the procedure's return value. A non-zero value rolls back the
  transaction and raises that number as the error, so a failed lot update undoes the stock line and,
  in a single batch, the whole document. Codes: 22100, 22120, 22130, 22140, 22150, 22160. They are
  definite refusals, not unknown outcomes.
- Worked example (made-up): the lot update returns 22160 -> the line, its `stkbal` change and the
  document are rolled back; nothing remains.
- Tables and columns: `stktrans`, `stkbal`, `stkbalexpiry`.
- Trigger, proc or screen: `tr_stktrans` (`if @ret_value != 0 ... raiserror @ret_value`).
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`raiserror @ret_value`);
  `audit:82` (PUR-4) and spec section 5.3 point 5 (22100-22160 are definite failures).
- Confidence: V
- Parity test: `parity:purchase:LOT-7` (planned)

### LOT-8  The HQ-replica path does not run the lot procedure

- Statement: when the line's branch is not the node's own (HQ receiving a branch's line), `tr_stktrans`
  returns before the lot call (STK-9). How the matching lots reach HQ's `stkbalexpiry` is not visible
  in any recovered text.
- Worked example (made-up): branch 130 posts a purchase with lot 2028-03-31. Branch 130's
  `stkbalexpiry` changes at once. HQ's copy changes only if some other mechanism copies it.
- Tables and columns: `stkbalexpiry` on HQ and on branch nodes.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.3 */`; the HQ copy mechanism is unknown.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.3 */` returns before
  `sp_expirytrans`); `REPLICATION-BACKUP-ANALYSIS.md:31-32` (replication layers not resolved).
- Confidence: G
- Parity test: `parity:transfer-receive:LOT-8` (planned)

### LOT-9  Placeholder lots and balance top-up: `sp_stkbalexpiry_from_stkbal`

- Statement: the procedure takes a date, deletes every `stkbalexpiry` row with that expiry date
  (all items, all stores), then for each expiry-tracked item in the node's own branch compares
  `stkbal.nowqty` with the sum of the item's lots in that store. If the balance exceeds the lots it
  inserts one row for the difference with `itemexpirydate = @date`, `suppliercode = storecode`,
  `doccode '50'`, `docnumber 0` and today's date. Lots may therefore sum to less than `nowqty`;
  nothing in the triggers forces them equal. The meaning of the fixed placeholder expiry dates used
  for "unknown expiry" (our writer uses 2012-12-12, another module 2012-12-11) is not recovered.
- Worked example (made-up): item 5001 in store 101 has `nowqty` 40 and lots summing to 34 -> a new row
  of 6.0000 on the chosen date with `doccode '50'`.
- Tables and columns: `stkbalexpiry`, `stkbal.nowqty`, `items.itemexpiry`.
- Trigger, proc or screen: `sp_stkbalexpiry_from_stkbal` (native utility; what calls it was not recovered).
- Evidence: `recovered/decrypted/proc_sp_stkbalexpiry_from_stkbal.sql:21` (delete), `:56-57`
  (insert, `doccode '50'`); `audit:166` (RD-5, placeholder rows), `audit:70` (POS-10, the two
  placeholder dates in our code; the native choice is a gap).
- Confidence: V
- Parity test: `parity:stock-count:LOT-9` (planned)

> **SOFTECH defect:** the first statement deletes all rows with that expiry date, including real lots
> of other items that happen to expire on the same date, before rebuilding only the shortfall rows.
> Our writers never call it. Stock-count posting must not rely on it to repair lots.
