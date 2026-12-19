# Capture cases: purchase (10) and purchase return (120)

Date: 2026-12-19. What to key in SOFTECH on the **test server**, and the exact capture command for
each case. The session routine and safety rules are in
[the test server runbook](../softech-recovery/test-server-runbook.md), Part E. Nothing here runs on a
live server: the command refuses unless it is connected to the named test server.

Status: prepared from the recovered SQL and table definitions. **Not yet run against any SOFTECH copy.**

## Capture files

| File | Use for | Parameters |
|---|---|---|
| `apps/softech_parallel/capture_specs/purchase.json` | P cases | `branch`, `store`, `supplier`, `item` (repeat per item), `since` |
| `apps/softech_parallel/capture_specs/purchase_return.json` | R cases | the same, plus `orig` (the original purchase number) |

- `since`: the session day as `YYYYMMDD`. Key every document with that day's date.
- `item`: every item on the document, once each. `supplier`: the SOFTECH person code.
- Every parameter is required. A missing one stops the command.
- Recorded in full: header, lines, branch replication copies (`r3*`), `temp_r_stk`, stock balance, expiry
  lots, item, supplier links, supplier balance, document counters and accounting rows.
- Every other table is counted. So are rows of the recorded tables that fall outside the parameters.
  A count that moves appears under `_unlisted_count_changes`: find out why before trusting the case.
- **Limit:** an *edit* that adds or removes no row, in a table or row that is not recorded in full,
  is not detected.

```
python manage.py softech_capture begin P01-native --spec apps/softech_parallel/capture_specs/purchase.json --param branch=<branch> --param store=<store> --param supplier=<supplier> --param item=<item1> --param item=<item2> --param since=<YYYYMMDD>
python manage.py softech_capture begin R01-native --spec apps/softech_parallel/capture_specs/purchase_return.json --param branch=<branch> --param store=<store> --param supplier=<supplier> --param item=<item1> --param since=<YYYYMMDD> --param orig=<purchase-number>
```

## Purchase cases

Restore the scratch copy before each case. Choose real items and suppliers from the copy and write the
codes in the session log, not in this file.

| Case | Key this in the SOFTECH purchase screen | What it settles |
|---|---|---|
| P01 | Two expiry items, one taxed and one untaxed, whole quantities | The normal case: STK-2, STK-4, LOT-3, LOT-4, BAL-3b, ACC-7, NUM-1 |
| P02 | One item that does not track expiry | LOT-1 |
| P03 | One item with a paid line and a free (bonus) line | Cost with free goods: STK-4 |
| P04 | The same item on two lines with two expiry dates | Line numbering and running balance: STK-2, LOT-3 |
| P05 | An item whose expiry date is already in stock, with a different batch number | LOT-2 |
| P06 | An item never bought from this supplier before | The new supplier link |
| P07 | An item whose supplier link exists but has empty prices | Does SOFTECH fill them? Decides `PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED` |
| P08 | An item with no balance row in this store | STK-3 |
| P09 | A fractional quantity and a discount that does not divide evenly | Rounding: decides `PURCHASE_FIXED_LITERALS_ENABLED` |
| P10 | An item that does not track stock (`itemtrans` 0) | STK-8 |

## Purchase return cases

Return against a purchase that is **already in the restored copy**, so both runs start from the same data.

| Case | Key this in the SOFTECH purchase return screen | What it settles |
|---|---|---|
| R01 | Return a whole purchase | Normal return: STK-6, LOT-6, BAL-3b, original's returned value |
| R02 | Return part of one line | Partial value and quantity on the original purchase (audit PUR-6) |
| R03 | Return more of a purchase that already has a return | The returned amounts add up |
| R04 | Return that empties one expiry lot | LOT-6: is the lot row deleted? |
| R05 | Return a free (bonus) line | Free goods on a return |
| R06 | Return more than the current stock, at a branch that does not allow negative stock | STK-7. Expect a refusal: write down the exact message and number |

For R06 the capture must show **no change at all**. The golden check then prints its "vacuous pass" warning,
which is expected for this case only.

Then repeat **P01, P02, R01 and R02 on the branch copy** with `--branch <branch>`: a branch server writes
the `r3*` copies and HQ does not (REP-2).

**Do first:** P01, P09, R01 and R02. They are the minimum before the three switched-off purchase switches
(`PURCHASE_FIXED_LITERALS_ENABLED`, `PURCHASE_STRICT_BATCH_ERROR_ENABLED`,
`PURCHASE_ITEMSSUPPLIERS_FILL_ENABLED`, which also needs P07) are put to the owner. Passing here does not
switch anything on.

## Golden check for these cases

Run the native case and ours on the **same day**, each from a fresh restore. Document numbers then match, so
no `--renumber` is needed; a different number is a real finding.

```
python manage.py softech_golden_check <capture-dir>/P01-native.json <capture-dir>/P01-ours.json --allowed stkbal.modif_lastupdate --allowed itemssuppliers.modif_lastupdate
```

Already expected to differ, to be explained and not hidden with `--allowed`:
- `temp_r_stk`: SOFTECH adds one row per document and our writer adds none (audit PUR-5).
- `stktransm.docvaluereturn` on a return: ours may differ in the third decimal (audit PUR-6).

## Session log

| Case | Server (HQ / branch) | Date | Keyed by | Document number | Native capture | Golden check |
|---|---|---|---|---|---|---|
| | | | | | | |
