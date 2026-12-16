# Shared rules: party balances and payments

How a document changes the supplier or customer balance and how payment rows are stamped. Marks and
evidence roots are explained in [../README.md](../README.md). Evidence paths are relative to
`Softech-Copycat/`. `tr_stktransm` is one long line (line 1); rules name its block comments.

### BAL-1  Only four doccodes touch a party balance, and two party codes are exempt

- Statement: `tr_stktransm` handles the party balance only for doccode 10 (purchase), 120 (purchase
  return), 115 (retail sale) and 30 (retail return), and only when the header's `cust_branch_code`
  (the party) is neither `'1500'` nor `'1510'`. All other doccodes (transfers, adjustments, receipts
  from HQ) never change a balance in the trigger. What `1500` and `1510` stand for is not recovered.
- Worked example (made-up): a 125 branch issue, or a 10 for party 1500: balance untouched.
  A 10 for supplier 8800: handled by BAL-2 to BAL-4.
- Tables and columns: `stktransm.doccode`, `stktransm.cust_branch_code`, `personsdata.personcode`.
- Trigger, proc or screen: `tr_stktransm`, block `/* 700 */` and block `/* 90 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 700 */`, `/* 90 */`: the
  `@personcode <> '1500' and @personcode <> '1510'` tests).
- Confidence: V
- Parity test: `parity:purchase:BAL-1` (planned), `parity:transfer-send:BAL-1` (planned)

### BAL-2  Balance is debit minus credit across three column pairs

- Statement: the old balance is `round(persondebit + persondebit1 + persondebit2 - personcredit -
  personcredit1 - personcredit2, 2)` from `personsdata` for the party. Positive means the party owes
  us, negative means we owe the party.
- Worked example (made-up): supplier 8800 has debit 1000.00 and credit 5000.00, the other columns 0
  -> balance -4000.00 (we owe 4000.00).
- Tables and columns: `personsdata.persondebit`, `persondebit1`, `persondebit2`, `personcredit`,
  `personcredit1`, `personcredit2`.
- Trigger, proc or screen: `tr_stktransm`, block `/* 700 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 700 */`).
- Confidence: V
- Parity test: `parity:purchase:BAL-2` (planned)

### BAL-3a  On the document's own node the trigger computes the new balance but stores nothing

- Statement: when the header's branch is the node's own, the trigger computes `personnewbal` (block
  `/* 710 */` for doccode 10 and 30: old balance minus `(docvalue - docvaluepay)`; block `/* 720 */`
  for doccode 120 and 115: old balance plus `(docvalue - docvaluepay)`) but never writes it: the
  update of `personsdata` and `stktransm.personnewbal` sits in the `/* 90 */` block, which only runs
  for other branches, and the old own-node variant (`/* 95 */`) is commented out.
- Worked example (made-up): supplier 8800, balance -4000.00, purchase 10 with `docvalue` 2000.00 and
  `docvaluepay` 500.00 -> the value the trigger computes is -5500.00, but the trigger does not store
  it at the own node.
- Tables and columns: `personsdata.persondebit`, `personcredit`, `personfdate`;
  `stktransm.docvalue`, `docvaluepay`, `personnewbal`.
- Trigger, proc or screen: `tr_stktransm` blocks `/* 710 */`, `/* 720 */`, `/* 90 */`, `/* 95 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 710 */`, `/* 720 */`, `/* 90 */`,
  commented `/* 95 */`).
- Confidence: V
- Parity test: `parity:purchase:BAL-3a` (planned), `parity:purchase-return:BAL-3a` (planned)

### BAL-3b  On the own node the screen writes the supplier balance and the header's `personnewbal`

- Statement: because the trigger stores nothing (BAL-3a), the native purchase and purchase-return
  screens update `personsdata.personcredit` themselves (purchase adds, return lowers) and supply the
  header's `personnewbal`. Which amount is added (full `docvalue` or only the unpaid part) and how
  `personnewbal` is filled were not recovered from the screen.
- Worked example (made-up): supplier 8800, credit 5000.00; purchase `docvalue` 2000.00 -> the screen
  raises `personcredit` (the exact increment is the open question).
- Tables and columns: `personsdata.personcredit`; `stktransm.personnewbal`.
- Trigger, proc or screen: PowerScript save routines (`w_purchase`, `w_purchase_ret`).
- Evidence: `POWERSCRIPT-POSTING-DECOMPILED.md:103-104` (supplier `personcredit = personcredit + ?`),
  `:147` (purchase return lowers supplier credit); `audit:225-226` (party balance formula checked
  correct for our writers). A native capture settles the increment.
- Confidence: I
- Parity test: `parity:purchase:BAL-3b` (planned), `parity:purchase-return:BAL-3b` (planned)

### BAL-4  On the HQ-replica path the trigger writes the balance itself

- Statement: when the header's branch is not the node's own (HQ receiving a branch's header), for the
  four doccodes in BAL-1 the trigger writes `personsdata` and the header. For doccode 10 and 30:
  `personnewbal = old - (docvalue - patientpayment)`, debit gets `+ patientpayment`, credit gets
  `+ docvalue`. For doccode 120 and 115: `personnewbal = old + (docvalue - patientpayment)`, debit gets
  `+ docvalue`, credit gets `+ patientpayment`. It sets `personsdata.persondebit`, `personcredit` and
  `personfdate = now`, and `stktransm.personnewbal`. The paid amount is read from `patientpayment`,
  not from `docvaluepay`.
- Worked example (made-up): HQ receives a branch purchase 10, `docvalue` 2000.00, `patientpayment`
  500.00; supplier 8800 has debit 1000.00, credit 5000.00 (balance -4000.00). New debit 1500.00, new
  credit 7000.00, `personnewbal` -5500.00 (1500 - 7000).
- Tables and columns: `personsdata.persondebit`, `personcredit`, `personfdate`;
  `stktransm.patientpayment`, `docvalue`, `personnewbal`.
- Trigger, proc or screen: `tr_stktransm`, blocks `/* 90 */`, `/* 90.1 */`, `/* 90.2 */`,
  `/* 90.10 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (blocks above); `audit:35-38` (HQ
  copy and replica path "credit supplier balance itself").
- Confidence: V
- Parity test: `parity:purchase:BAL-4` (planned), `parity:customer-return:BAL-4` (planned)

> **SOFTECH defect:** the same field means two things. On the own node the paid amount is
> `docvaluepay`, at HQ it is `patientpayment` (a name from the patient/insurance side). If the two
> differ on one header, HQ's balance disagrees with the branch's. Writers must set both to the same
> amount, and the nightly parity must read the HQ copy as well as the branch copy.

### BAL-5  Where the retail customer balance lives is not settled

- Statement: the trigger moves `personsdata` for doccode 115 and 30 as for suppliers, but the native
  retail screens were found writing `localcustomers.picdebit = picdebit + ?` for customers. Whether
  the retail customer balance is `personsdata`, `localcustomers.picdebit`, or both (one per layer) is
  not known.
- Worked example (made-up): none, behaviour is not captured.
- Tables and columns: `personsdata`, `localcustomers.picdebit`.
- Trigger, proc or screen: `tr_stktransm`; PowerScript consumption and return screens (`w_fconsume`,
  `w_fr22`).
- Evidence: `POWERSCRIPT-POSTING-DECOMPILED.md:86` and `:111-112`;
  `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 700 */`). Needs a native capture of a retail
  return before the customer-return stage.
- Confidence: G
- Parity test: `parity:customer-return:BAL-5` (planned)

### BAL-6  The sale header's return total and the document payment status

- Statement: after a posting, `stktransm.fatcurrentstatus` moves through codes seen as `'15'`
  (`docvaluepay = 0`) and `'90'` (`docvaluepay = docvalue`), and `docvaluereturn` carries the total
  returned (STK-11). The trigger itself does not set these; the native screens do.
- Worked example (made-up): a sale of 120.00 paid in full -> `docvaluepay` 120.00 and status `'90'`.
- Tables and columns: `stktransm.fatcurrentstatus`, `docvaluepay`, `docvalue`, `docvaluereturn`.
- Trigger, proc or screen: PowerScript / embedded SQL.
- Evidence: `SQLHANDLE-MINED-POSTING.md:96-99` (lifecycle codes seen in decrypted embedded SQL).
- Confidence: I
- Parity test: `parity:customer-return:BAL-6` (planned)

### BAL-7  A payment row is stamped with its time interval by the insert trigger

- Statement: on insert of a `branchesales` row (own node only: `@ver_branchcode = @branch`), the
  trigger looks up `branchesintervals` for the current hour of the day and sets `trans_time`,
  `hour_of_day`, `samedayhours`, `intervalcode` and `intervaldocdate` on the row. `intervaldocdate`
  is the document date when `samedayhours = '1'`, otherwise the document date minus one day. When no
  `branchesintervals` row exists for the hour, `samedayhours` is NULL, so `intervaldocdate` is the
  document date minus one day and `intervalcode` is NULL. The
  staging table `branchesales5` is stamped the same way without a branch test.
- Worked example (made-up): a refund payment inserted at 01:30 for document date 2026-12-16 with
  `samedayhours '0'` for hour 1 -> `intervaldocdate` 2026-12-15.
- Tables and columns: `branchesales.trans_time`, `hour_of_day`, `samedayhours`, `intervalcode`,
  `intervaldocdate`; `branchesintervals.hour_of_day`, `samedayhours`, `intervalcode`.
- Trigger, proc or screen: `tr_branchesales_insert`, `tr_branchesales5_insert`.
- Evidence: `recovered/decrypted/trigger_tr_branchesales_insert.sql:1` (`/* 1100 */` block);
  `recovered/decrypted/trigger_tr_branchesales5_insert.sql:1`.
- Confidence: V
- Parity test: `parity:customer-return:BAL-7` (planned)

> **SOFTECH defect:** the stamp uses the database clock at insert time, so a payment written late
> (after midnight, or by a writer that backdates) gets its interval from the hour it was written. The
> parity check must allow `trans_time`, `hour_of_day`, `samedayhours`, `intervalcode`,
> `intervaldocdate` to differ from the plan and verify them only against the interval table.

### BAL-8  Store-credit payments reduce `localpayment_remain` of the voucher row

- Statement: inserting a payment row of doccode 115 with `paymenttype '25'` subtracts its
  `paymentvalue` from `localpayment_remain` of the `branchesales` row of doccode 30 on the same branch
  with the same `localpayment_sno`. A doccode 30 row with `paymenttype '25'` is the voucher issued
  by a return; its `localpayment_sno` is the number the trigger writes to `lastdocnumbers` (NUM-8a).
  There is no check that the remaining value stays at or above zero.
- Worked example (made-up): return voucher with `localpayment_sno` 7001 and `localpayment_remain`
  100.00. A sale paid 40.00 by type 25 against 7001 -> remain 60.00. Another 80.00 -> -20.00.
- Tables and columns: `branchesales.localpayment_remain`, `localpayment_sno`, `paymenttype`,
  `paymentvalue`, `doccode`.
- Trigger, proc or screen: `tr_branchesales_insert`, update `[1]` of the trigger.
- Evidence: `recovered/decrypted/trigger_tr_branchesales_insert.sql:1`
  (`if @doccode = '115' and @paymenttype = '25'`).
- Confidence: V
- Parity test: `parity:customer-return:BAL-8` (planned)

> **SOFTECH defect:** `localpayment_remain` can go negative. The customer-return design (stage 5,
> owner sign-off) decides whether we reproduce or only guard against it.
