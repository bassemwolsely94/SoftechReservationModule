# Shared rules: accounting rows (`acctrans`, `sacctrans`, `accdocnumbers`)

What the recovered triggers do on the accounting tables, and what is still unknown about the rows a
document writes there. Marks and evidence roots are explained in [../README.md](../README.md).
Evidence paths are relative to `Softech-Copycat/`. The branch-side triggers (`sacctrans*`) are in
`recovered/decrypted/`, the HQ-ledger triggers (`acctrans*`) are in `recovered/db_procs/`.

### ACC-1  A branch accounting serial is a two-character prefix plus the serial

- Statement: in `sacctrans`, `sacctrans2` and `sacctrans3` the inserted `accsno` is read as text and
  the serial is the number from the third character onward (`substring(accsno_str, 3, 10)`). The first
  two characters are a prefix that is not part of the serial.
- Worked example (made-up): `accsno` 1300004512 -> serial 4512 (prefix `13`, rest `00004512`
  converted to 4512).
- Tables and columns: `sacctrans.accsno`, `sacctrans2.accsno`, `sacctrans3.accsno`.
- Trigger, proc or screen: `tr_sacctrans`, `tr_sacctrans2`, `tr_sacctrans3`.
- Evidence: `recovered/decrypted/trigger_tr_sacctrans.sql:1`, `trigger_tr_sacctrans2.sql:1`,
  `trigger_tr_sacctrans3.sql:1` (`substring(@accsno_str, 3, 10)`). What the prefix encodes is not
  recovered.
- Confidence: V
- Parity test: `parity:stock-count:ACC-1` (planned)

### ACC-2  `tr_sacctrans` advances `accdocnumbers.accsno` only forward and only on the node's branch

- Statement: on insert into `sacctrans`, when `bybranchcode` equals the branch of the
  `lastdocnumbers` row with `ver_branch='1'`: if the serial is lower than `accdocnumbers.accsno` where
  `acckey = 1` the trigger stops; otherwise, unless `whogeneratedit = 3`, it sets
  `accdocnumbers.accsno` to the serial. Rows made by another branch, or with `whogeneratedit = 3`,
  leave the counter alone. What `whogeneratedit` 3 means is not recovered. G: with a NULL `whogeneratedit` the `<>` test is
  unknown and the outcome depends on the server's `ansinull` setting (native-capture case).
- Worked example (made-up): `accsno` counter 4512. A row with serial 4513 from this branch sets 4513.
  A row with serial 4000 changes nothing. A row with serial 4600 and `whogeneratedit` 3 changes nothing.
- Tables and columns: `sacctrans.accsno`, `bybranchcode`, `whogeneratedit`;
  `accdocnumbers.acckey`, `accdocnumbers.accsno`.
- Trigger, proc or screen: `tr_sacctrans`.
- Evidence: `recovered/decrypted/trigger_tr_sacctrans.sql:1`.
- Confidence: V
- Parity test: `parity:stock-count:ACC-2` (planned)

### ACC-3  `tr_sacctrans2` sets `accdocnumbers.accsno2` to the last inserted serial

- Statement: on insert into `sacctrans2` the trigger sets `accdocnumbers.accsno2` to the serial of the
  inserted row (`acckey = 1`). There is no branch test and no check against the current value, so the
  value can move backwards.
- Worked example (made-up): `accsno2` is 900. A `sacctrans2` row with serial 850 sets `accsno2` to 850.
- Tables and columns: `sacctrans2.accsno`; `accdocnumbers.accsno2`.
- Trigger, proc or screen: `tr_sacctrans2`.
- Evidence: `recovered/decrypted/trigger_tr_sacctrans2.sql:1`.
- Confidence: V
- Parity test: `parity:stock-count:ACC-3` (planned)

> **SOFTECH defect:** `accsno2` is "the last serial inserted", not "the highest serial". A writer
> must not read `accsno2` as a safe next number.

### ACC-4  `tr_sacctrans3` sets `lastdocnumbers.accsno3` for the row's branch

- Statement: on insert into `sacctrans3` the trigger sets `lastdocnumbers.accsno3` to the serial where
  `lastdocnumbers.branchcode = inserted.branchcode`. No ordering check.
- Worked example (made-up): branch 130 inserts a `sacctrans3` row with serial 77 -> branch 130's
  `accsno3` becomes 77.
- Tables and columns: `sacctrans3.accsno`, `sacctrans3.branchcode`; `lastdocnumbers.accsno3`.
- Trigger, proc or screen: `tr_sacctrans3`.
- Evidence: `recovered/decrypted/trigger_tr_sacctrans3.sql:1`.
- Confidence: V
- Parity test: `parity:stock-count:ACC-4` (planned)

### ACC-5  The HQ ledger copies: `tr_acctrans2` and `tr_acctrans3`

- Statement: on insert into `acctrans2` the trigger sets `accdocnumbers.accsno2` to the inserted
  `accsno` (the whole number, no prefix cut), `acckey = 1`. On insert into `acctrans3` it sets
  `lastdocnumbers.accsno3` to the inserted `accsno` for the branch whose `branches.acciteml1` equals
  the row's `ver_branch_l1`. Neither has an ordering check. This is the HQ-side counterpart of ACC-3
  and ACC-4; the copycat note naming `tr_acctrans2` as the accounting serial tracker is right for the
  HQ table, while the branch-side triggers are the `tr_sacctrans*` ones above.
- Worked example (made-up): HQ inserts an `acctrans2` row with `accsno` 4513 -> `accsno2` 4513.
- Tables and columns: `acctrans2.accsno`; `acctrans3.accsno`, `ver_branch_l1`;
  `accdocnumbers.accsno2`; `lastdocnumbers.accsno3`; `branches.acciteml1`, `branchcode`.
- Trigger, proc or screen: `tr_acctrans2`, `tr_acctrans3`.
- Evidence: `recovered/db_procs/trigger_tr_acctrans2.sql:15-18`,
  `recovered/db_procs/trigger_tr_acctrans3.sql:3`; `POSTING-NUMBERING-ANALYSIS.md:87-89`.
- Confidence: V
- Parity test: `parity:purchase:ACC-5` (planned)

### ACC-6  The main ledger trigger `tr_acctrans` is not recovered

- Statement: `tr_acctrans` on the HQ ledger table `acctrans` is encrypted and its text is empty in the
  recovered system tables. Its effects on `accdocnumbers`, balances or other tables are unknown.
- Worked example (made-up): none.
- Tables and columns: `acctrans` (columns seen in embedded SQL: `ver_branch_l1`, `accsno`, `acclineno`,
  `accitemcode`, `acctransdebit`, `acctranscredit`, `acctransdate`).
- Trigger, proc or screen: `tr_acctrans`.
- Evidence: `recovered/db_procs/trigger_tr_acctrans.sql:1` ("ENCRYPTED/empty in syscomments");
  `POWERSCRIPT-POSTING-DECOMPILED.md:87-88` (columns); `ENCRYPTED-TRIGGERS-RECOVERY.md`. A native
  capture of an insert into `acctrans` shows its side effects.
- Confidence: G
- Parity test: `parity:purchase:ACC-6` (planned)

### ACC-7  Which accounting rows a purchase, return, transfer or count writes is not settled

- Statement: the native save screens write a double entry (`acctrans` with `accsno`, `acclineno`,
  `accitemcode`, debit and credit, date; plus branch-side `sacctrans` legs) after the party balance
  step. The legs and accounts per document type were not recovered from the screens. Our audit found
  that our purchase writer writes no accounting rows and is still correct against its checks, which
  conflicts with the screen flow described above. Neither view is verified.
- Worked example (made-up): none; the accounts and amounts per leg need a native capture.
- Tables and columns: `acctrans`, `sacctrans`, `acctransnotes`, `costcenterstrans`, `dailyexpenses`.
- Trigger, proc or screen: PowerScript save routines (`w_purchase`, `w_purchase_ret`, `w_fs1`,
  `w_stocktaking_fix`).
- Evidence: `REBUILD-SPEC.md:78-79` and `:81-82` (flow), `POWERSCRIPT-POSTING-DECOMPILED.md:87-88`,
  `:106-107`, `:148`; `audit:220` ("no accounting rows needed" for the purchase writer);
  `audit:194` (FRD-13: the branch accounting is not read by us).
- Confidence: G
- Parity test: `parity:purchase:ACC-7` (planned), `parity:stock-count:ACC-7` (planned)

### ACC-8  Accounting line numbers come from a maximum-plus-one scan

- Statement: `acctrans.acclineno` is not a counter; the screen takes `max(acclineno)+1` per
  `ver_branch_l1`. The serial (`accsno`) of the document is separate (ACC-1 to ACC-5).
- Worked example (made-up): highest `acclineno` for `ver_branch_l1` 13 is 340 -> the next line is 341.
- Tables and columns: `acctrans.acclineno`, `acctrans.ver_branch_l1`.
- Trigger, proc or screen: PowerScript save routines.
- Evidence: `SQLHANDLE-MINED-POSTING.md:56` (decrypted embedded SQL). See also NUM-9.
- Confidence: I
- Parity test: `parity:stock-count:ACC-8` (planned)
