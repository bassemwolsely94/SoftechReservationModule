# Shared rules: document numbering (`lastdocnumbers`)

How SOFTECH numbers documents and payments. Marks and evidence roots are explained in
[../README.md](../README.md). Evidence paths are relative to `Softech-Copycat/`.

### NUM-1  Which counter a document uses is decided by its doccode

- Statement: after a header is inserted, `tr_stktransm` writes the document number into one counter
  column of the branch's `lastdocnumbers` row. doccode 10 uses `lastdocnumberin_supp`, 120 uses
  `lastdocnumberout_supp`, 30 uses `lastdocnumberin_cust`, 115 uses `lastdocnumberout_cust`. Every
  other doccode uses `lastdocnumberin` when the doccode is below 99, otherwise `lastdocnumberout`.
- Worked example (made-up): a purchase, doccode 10, number 4500, branch 120 -> `lastdocnumberin_supp`
  of branch 120 becomes 4500. A branch issue, doccode 125, number 812 -> `lastdocnumberout` becomes
  812. A branch receipt, doccode 25, number 77 -> `lastdocnumberin` becomes 77.
- Tables and columns: `lastdocnumbers` (`lastdocnumberin`, `lastdocnumberout`,
  `lastdocnumberin_cust`, `lastdocnumberout_cust`, `lastdocnumberin_supp`, `lastdocnumberout_supp`).
- Trigger, proc or screen: `tr_stktransm`, blocks `/* 150 */` to `/* 300 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (blocks `/* 150 */`, `/* 160 */`,
  `/* 170 */`, `/* 180 */`, `/* 200 */`, `/* 300 */`). Correction applied: `REBUILD-SPEC.md:33-34`
  say doccodes 110, 125, 140, 150, 160, 170, 190, 195 are IN and use `lastdocnumberin`; that is wrong
  (audit RD-11, `audit:206-208`). The trigger text is the authority.
- Confidence: V
- Parity test: `parity:purchase:NUM-1` (planned), `parity:transfer-send:NUM-1` (planned)

> **SOFTECH defect:** the counter threshold is `< 99` but the stock direction threshold is `< 100`
> (STK-1). A document with doccode 99 would add stock but advance the OUT counter. Whether doccode 99
> exists in real data is unknown (G). No writer of ours posts doccode 99, so we do nothing.

### NUM-2  The trigger writes the counter; a writer must not

- Statement: `lastdocnumbers` counters are set by `tr_stktransm` from the header being inserted, to
  the document's own number (not number plus one). A writer that bumps the counter itself before the
  header insert makes the trigger's own update fail the strict-increase guard (NUM-4) and the whole
  insert is rolled back. This error signal exists only for `lastdocnumberin` and `lastdocnumberout`
  on the `ver_branch='1'` row. A pre-bump of `lastdocnumberin_supp` or `lastdocnumberout_supp`, or of
  a branch-row `_cust` counter, passes silently, so the purchase writer gets no error signal.
- Worked example (made-up): counter `lastdocnumberout` is 811. Writer sets it to 812, then inserts the
  125 header number 812. The trigger tries to set 812 over 812 and the guard raises 21193.
  Correct: leave the counter at 811, insert the header with number 812, the trigger sets 812.
- Tables and columns: `lastdocnumbers`, `stktransm.docnumber`.
- Trigger, proc or screen: `tr_stktransm` (`/* 100 */` block), `tr_lastdocnumbers`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 100 */`);
  `recovered/decrypted/trigger_tr_lastdocnumbers.sql:1` (`raiserror 21193`);
  `audit:221` (125 writer `counter_mode='none'` confirmed correct: pre-bumping trips 21193).
  Correction applied: `REBUILD-SPEC.md:43-44` describes "assign docnumber -> write back" as if the
  client writes the counter. The write-back is the trigger's job.
- Confidence: V
- Parity test: `parity:transfer-send:NUM-2` (planned), `parity:purchase:NUM-2` (planned)

### NUM-3  The writer chooses the document number as the counter plus one

- Statement: the native screens read the relevant counter for the branch, add one, and use that as
  `docnumber`; nothing in the trigger assigns it. Counters are separate per direction and party
  type (IN, OUT, customer IN and OUT, supplier IN and OUT).
- Worked example (made-up): counter `lastdocnumberin_supp` is 4499, so the next purchase is 4500.
- Tables and columns: `lastdocnumbers` read columns, then `stktransm.docnumber`,
  `stktrans.docnumber`.
- Trigger, proc or screen: PowerScript save routines (`w_purchase`, `w_purchase_ret`, `w_fs1`).
  Not in a trigger. The gap between the read and the insert (locking, retries) is not recovered.
- Evidence: `SQLHANDLE-MINED-POSTING.md:31-41` (decrypted embedded SQL: `select
  (lastdocnumberin_supp+1) ... from lastdocnumbers where branchcode = ?`).
- Confidence: I
- Parity test: `parity:purchase:NUM-3` (planned)

### NUM-4  IN and OUT counters may only increase

- Statement: an UPDATE of `lastdocnumberin` or `lastdocnumberout` is refused (rollback, raiserror
  21194 for IN, 21193 for OUT) when the old value is greater than or equal to the new value on the
  `ver_branch='1'` row. A number lower than, or equal to, the last used number therefore cannot be
  posted, and numbers cannot be reused or back-filled.
- Worked example (made-up): `lastdocnumberout` is 812. Posting a 125 numbered 800 or 812 fails with
  21193 and nothing of the document is saved. Number 813 passes.
- Tables and columns: `lastdocnumbers.lastdocnumberin`, `lastdocnumberout`, `ver_branch`.
- Trigger, proc or screen: `tr_lastdocnumbers` (FOR UPDATE), fired by the `tr_stktransm` counter update.
- Evidence: `recovered/decrypted/trigger_tr_lastdocnumbers.sql:1` (blocks "lastdocnumberout" and
  "lastdocnumberin", error text "Error On OUT S/No" and "Error On IN S/No").
- Confidence: V
- Parity test: `parity:transfer-send:NUM-4` (planned)

> **SOFTECH defect:** the guard reads `deleted` and `lastdocnumbers` filtered on `ver_branch='1'`, so
> it only protects the node's own row, and a multi-row UPDATE is checked for one row only. Writers
> must pre-check the number themselves (read the counter, require a greater number) and treat 21193
> and 21194 as definite failures, not as unknown outcomes.

### NUM-5  Customer-side counters and `paymentsno` are guarded only on row '000'

- Statement: the same strictly-increasing guard exists for `paymentsno` (error 21190),
  `lastdocnumberout_cust` (21191) and `lastdocnumberin_cust` (21192), but it reads and compares only
  the row with `branchcode='000'`. When an UPDATE touches an ordinary branch row (for example branch
  100), the guard finds no `'000'` row in `deleted` and lets the update through. The supplier counters
  (`lastdocnumberin_supp`, `lastdocnumberout_supp`) have no guard at all.
- Worked example (made-up): updating branch 130's `lastdocnumberout_cust` from 9000 to 8000 is not
  refused. Updating the `'000'` row's `paymentsno` from 5000 to 5000 is refused with 21190.
- Tables and columns: `lastdocnumbers` rows `'000'` and per branch.
- Trigger, proc or screen: `tr_lastdocnumbers`.
- Evidence: `recovered/decrypted/trigger_tr_lastdocnumbers.sql:1` (the three `branchcode='000'`
  blocks; no block for `_supp` columns).
- Confidence: V
- Parity test: `parity:purchase:NUM-5` (planned), `parity:customer-return:NUM-5` (planned)

> **SOFTECH defect:** the guard for the customer counters and `paymentsno` is effectively off for
> normal branches, and the supplier counters are unguarded. Duplicate or out-of-order purchase numbers
> (doccode 10 and 120) may not be refused by SOFTECH, because the counters do not refuse them. Whether
> a unique key on (`branchcode`, `doccode`, `docnumber`, `docdate`) refuses a duplicate is unknown (G,
> check on the test server). The purchase and purchase-return writers must check for a free, greater
> number before inserting.

### NUM-6  A header numbered 0 is refused

- Statement: inserting a `stktransm` header with `docnumber = 0` on the node's own branch is rolled
  back with raiserror 1981.
- Worked example (made-up): header doccode 10 with number 0 on branch 120 at node 120 fails; the same
  header for another branch arriving at HQ is not checked.
- Tables and columns: `stktransm.docnumber`, `stktransm.branchcode`.
- Trigger, proc or screen: `tr_stktransm`, block `/* no zero */`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`raiserror 1981`).
- Confidence: V
- Parity test: `parity:purchase:NUM-6` (planned)

### NUM-7  Counters move only on the node that owns the document

- Statement: the counter update in `tr_stktransm` runs only when the header's `branchcode` equals the
  node's own branch (`@ver_branch`, hard-coded per install). Writing a header for another branch into
  a node (the HQ-replica path) does not touch that node's counters for that branch.
- Worked example (made-up): at HQ (node 100) a header for branch 130 arrives. The trigger posts the
  stock and party effects for it but leaves `lastdocnumbers` row 130 alone; branch 130's own node
  already advanced it.
- Tables and columns: `lastdocnumbers`, `stktransm.branchcode`.
- Trigger, proc or screen: `tr_stktransm`, block `/* 100 */` (`if @branch=@ver_branch`).
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 100 */`);
  `audit:35-38` (the recovered text is the HQ copy; other nodes differ in `@ver_branch`).
- Confidence: V
- Parity test: `parity:transfer-receive:NUM-7` (planned)

### NUM-8a  Payment serials are set by the `branchesales` insert trigger

- Statement: inserting a `branchesales` payment row sets `lastdocnumbers.paymentsno` to the row's
  `paymentsno` for that branch. For a doccode 30 row with `paymenttype '25'` it also sets
  `localpayment_sno`. The staging table `branchesales5` does the same for `paymentsno` on row
  `'000'`. As with NUM-2, the serial is set by the trigger from the row.
- Worked example (made-up): branch 130 `paymentsno` is 20450. A refund payment row inserted with
  `paymentsno` 20451 sets the counter to 20451.
- Tables and columns: `branchesales.paymentsno`, `localpayment_sno`, `paymenttype`, `doccode`;
  `branchesales5.paymentsno`; `lastdocnumbers.paymentsno`, `localpayment_sno`.
- Trigger, proc or screen: `tr_branchesales_insert`, `tr_branchesales5_insert`.
- Evidence: `recovered/decrypted/trigger_tr_branchesales_insert.sql:1` (`if @doccode = '30' and
  @paymenttype = '25'`); `recovered/decrypted/trigger_tr_branchesales5_insert.sql:1`
  (`where lastdocnumbers.branchcode = '000'`).
- Confidence: V
- Parity test: `parity:customer-return:NUM-8a` (planned)

### NUM-8b  The writer picks the payment serial as the counter plus one

- Statement: the native screens read `paymentsno + 1` (and `localpayment_sno + 1`) from
  `lastdocnumbers` and use it for the new payment row; nothing in the trigger assigns it.
- Worked example (made-up): `paymentsno` 20450 -> the next payment row carries 20451.
- Tables and columns: `lastdocnumbers.paymentsno`, `localpayment_sno`; `branchesales.paymentsno`.
- Trigger, proc or screen: PowerScript save routines (not a trigger).
- Evidence: `SQLHANDLE-MINED-POSTING.md:35-36` (decrypted embedded SQL read pattern).
- Confidence: I
- Parity test: `parity:customer-return:NUM-8b` (planned)

### NUM-9  Some auxiliary entities are numbered by scanning for the maximum plus one

- Statement: cheques, cost-centre lines, accounting line numbers, stock-count serials, item codes and
  similar entities have no counter row. The native screen runs `select max(col)+1` on the table and
  uses it, scoped by branch (and bank or cheque type for cheques).
- Worked example (made-up): highest `acctrans.acclineno` for the branch is 340, so the next line is 341.
- Tables and columns: `cheques.cheqsno`, `costcenterstrans.ccsno`, `acctrans.acclineno`,
  `stocktaking.stocktake_sno`, `stkbalexpiry.docnumber`, `items.itemcode`.
- Trigger, proc or screen: PowerScript save routines (no trigger).
- Evidence: `SQLHANDLE-MINED-POSTING.md:51-59` (decrypted embedded SQL, 54 statements).
- Confidence: I
- Parity test: `parity:stock-count:NUM-9` (planned)

### NUM-10  Counter reset and the daily snapshot

- Statement: the native application can set counters to 0 (repair path
  `f_fix_serial_numbers_lastdocnumbers`, and a reset update) and archives the counters daily into
  `lastdocnumbers_date`. How a reset to 0 passes the NUM-4 guard is not known; the guard would refuse
  it on the `ver_branch='1'` row unless the trigger is disabled or the update runs in another way.
- Worked example (made-up): none, behaviour is not captured.
- Tables and columns: `lastdocnumbers`, `lastdocnumbers_date`.
- Trigger, proc or screen: `f_fix_serial_numbers_lastdocnumbers` (PowerScript), `tr_lastdocnumbers`.
- Evidence: `SQLHANDLE-MINED-POSTING.md:44-49`; `REBUILD-SPEC.md:44-47`;
  `recovered/decrypted/trigger_tr_lastdocnumbers.sql:1`. Open question for a native capture.
- Confidence: G
- Parity test: `parity:purchase:NUM-10` (planned)
