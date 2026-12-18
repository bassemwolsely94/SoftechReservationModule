# Shared rules: replication marks (`table_dumped`, `r3*`, node identity)

How a posted document is marked for, and copied toward, replication, and why the same insert behaves
differently at HQ and at a branch node. Marks and evidence roots are explained in
[../README.md](../README.md). Evidence paths are relative to `Softech-Copycat/`.

### REP-1  The node's identity is hard-coded in each trigger, and the recovered text is HQ's

- Statement: `tr_stktrans` and `tr_stktransm` start with `select @ver_branch = '100'`, a literal set
  when the trigger was installed in that database. In the recovered text it is `'100'` (HQ). On a
  branch node the same trigger carries that branch's code, and the paths that compare a document's
  `branchcode` with `@ver_branch` change meaning. In `tr_stktrans`, a node other than HQ ignores any
  line that is not its own branch (`return`). `tr_branchesales_insert` also hard-codes `'100'`, while
  the `tr_dm_*` triggers read the node from `lastdocnumbers` (row with `ver_branch = '1'`).
- Worked example (made-up): at HQ, a line for branch 130 takes the HQ-replica path (STK-9). At node
  130, the same trigger text with `@ver_branch = '130'` treats a branch 130 line as its own and a
  branch 100 line as foreign and ignores it.
- Tables and columns: `stktrans.branchcode`, `stktransm.branchcode`, `lastdocnumbers.ver_branch`.
- Trigger, proc or screen: `tr_stktrans`, `tr_stktransm`, `tr_branchesales_insert`, `tr_dm_stktrans`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:1` (`select @ver_branch = '100'`, first
  `if @ver_branch != '100'` test); `trigger_tr_stktransm.sql:1`; `trigger_tr_branchesales_insert.sql:1`
  (`select @ver_branchcode='100'`); `trigger_tr_dm_stktrans.sql:1`; `audit:35-38` (the decrypted text is
  the HQ copy). The branch-node versions were not recovered and must be read from the test server
  copy of a branch dump.
- Confidence: V
- Parity test: `parity:transfer-receive:REP-1` (planned), `parity:purchase:REP-1` (planned)

### REP-2  Non-HQ nodes copy their own documents into `r3stktransm` and `r3stktrans`

- Statement: on a node that is not HQ (`@ver_branch <> '100'`), after an own-branch header is
  inserted the trigger copies the whole header row into `r3stktransm`; after an own-branch line is
  finished (balance, lots, `newqty`) it copies the whole line into `r3stktrans`. For `itemtrans '0'`
  lines the copy is made right after the cost 0 update (STK-8). At HQ nothing is copied, and the
  HQ-replica path (STK-9) never copies.
- Worked example (made-up): node 130 posts purchase 4500 with 3 lines -> 1 row in `r3stktransm`,
  3 rows in `r3stktrans` with final `newqty` and `newcostprice`. The same document seen at HQ adds no
  `r3*` rows.
- Tables and columns: `r3stktransm`, `r3stktrans` (all columns of `stktransm`, `stktrans` in a
  fixed order).
- Trigger, proc or screen: `tr_stktransm` (block `begin rep`), `tr_stktrans` (end of trigger and
  block `/* 2.1.1 */`).
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:3` (`insert into r3stktransm`, `if
  @ver_branch <> '100'`); `recovered/decrypted/trigger_tr_stktrans.sql:3` and `:5`
  (`insert into r3stktrans`); `audit:220` (we never write `r3*`; the triggers do).
- Confidence: V
- Parity test: `parity:purchase:REP-2` (planned), `parity:transfer-send:REP-2` (planned)

### REP-3  The trigger sets `table_dumped` on the header only

- Statement: `tr_stktransm` sets `stktransm.table_dumped = getdate()` for a header of the node's own
  branch (before the optional `r3stktransm` copy), and also sets `stktransm.trans_time`, each from its own
  `getdate()` call, so the two values can differ by a few milliseconds. `tr_stktrans` does not set
  `stktrans.table_dumped`: it copies whatever the line holds into `r3stktrans`. The native application
  SQL does stamp `stktrans.table_dumped` (and `stktransm.table_dumped`) with an explicit time by
  update; which screen does it, and when, is not known (G, a native-capture case).
- Worked example (made-up): header inserted at 14:05:12 -> `trans_time` 14:05:12.100 and `table_dumped` 14:05:12.103;
  its lines have `trans_time` set by `tr_stktrans` (a moment later) and `table_dumped` null.
- Tables and columns: `stktransm.table_dumped`, `stktransm.trans_time`, `stktrans.table_dumped`,
  `stktrans.trans_time`.
- Trigger, proc or screen: `tr_stktransm` blocks `/* 500 */` and `begin rep`; `tr_stktrans`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 500 */`, `begin rep`,
  `table_dumped = getdate()`); `recovered/decrypted/trigger_tr_stktrans.sql:3` (only `trans_time` in
  the line updates); `recovered/sqlhandle_decrypted.sql:15029` (native SQL updates
  `stktrans.table_dumped`), `:14681` (same for `stktransm`). Note: `SQLHANDLE-MINED-POSTING.md:101`
  says `table_dumped` is set on `stktrans`/`stktransm`; that is true of the native SQL but not of the
  triggers, so do not read it as a trigger effect. `REBUILD-SPEC.md:97-98` only says `table_dumped`
  marks export and does not name `stktrans`.
- Confidence: V
- Parity test: `parity:purchase:REP-3` (planned)

### REP-4  Time stamps are written by the triggers, not by the writer

- Statement: the writer's `trans_time` is overwritten: the header's by `tr_stktransm` (own branch, or
  `@ver_branch = 'CDB'`) and each line's by `tr_stktrans` (own branch; at HQ for foreign lines the
  branch's value stays). The parity check must therefore allow time stamps to differ from the plan.
- Worked example (made-up): writer sends `trans_time` 2026-12-16 09:00:00; stored value is the
  database clock at insert, 2026-12-16 09:00:03.
- Tables and columns: `stktransm.trans_time`, `stktrans.trans_time`.
- Trigger, proc or screen: `tr_stktransm`, `tr_stktrans`.
- Evidence: `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 500 */`);
  `recovered/decrypted/trigger_tr_stktrans.sql:3`; `audit:218` (we leave `trans_time` to the trigger);
  `audit:163` and `audit:164` (RD-2 and RD-3: some native edits do not move the stamps).
- Confidence: V
- Parity test: `parity:purchase:REP-4` (planned)

### REP-5  A branch document has a second set of effects at HQ

- Statement: the posting of a branch's document runs twice, once at the branch (own path) and once at
  HQ (replica path) with different effects. At HQ: stock balance moves from HQ's own `stkbal`
  (STK-9), the party balance is written by the trigger itself (BAL-4), counters are not touched
  (NUM-7), lots are not touched (LOT-8) and no `r3*` rows are made (REP-2). Two cross-document effects
  still run before the replica return: a doccode 30 line adds to `docvaluereturn` of the 115 header
  (STK-11) and a doccode 25 line adds to `bonusqty` of the 125 line (STK-10). The nightly parity check
  has to read both the branch node and the HQ copy for each document of ours.
- Worked example (made-up): purchase 4500 of 10 units at branch 130. Branch: `stkbal` +10, party
  balance by the screen, counter 4500, lot +10, `r3*` rows. HQ: `stkbal` for store 101 +10 (HQ's own
  figure), supplier balance by the trigger, and no counter, lot or `r3*` change.
- Tables and columns: all of the above on both nodes.
- Trigger, proc or screen: `tr_stktrans` block `/* 4.3 */`, `tr_stktransm` block `/* 90 */`.
- Evidence: `recovered/decrypted/trigger_tr_stktrans.sql:3` (`/* 4.3 */`);
  `recovered/decrypted/trigger_tr_stktransm.sql:1` (`/* 90 */`, `/* 100 */`); `audit:35-38`;
  `audit:165` (RD-4: HQ `stkbal` for branch stores is HQ's own recalculation and lags).
- Confidence: V
- Parity test: `parity:transfer-receive:REP-5` (planned), `parity:purchase:REP-5` (planned)

### REP-6  Delivery-order staging copies to `r3dm_*` on non-HQ nodes

- Statement: inserts into `dm_stktrans` and `dm_stktransm` are copied into `r3dm_stktrans` and
  `r3dm_stktransm` only when the node's `lastdocnumbers.ver_branch='1'` row has a branch other than
  `'100'`. These tables are the delivery module's, not stock posting. They are listed so that nobody
  mistakes them for the `r3stktrans` copies.
- Worked example (made-up): at node 130 a `dm_stktransm` insert adds one `r3dm_stktransm` row; at HQ
  it adds none.
- Tables and columns: `dm_stktrans`, `dm_stktransm`, `r3dm_stktrans`, `r3dm_stktransm`.
- Trigger, proc or screen: `tr_dm_stktrans`, `tr_dm_stktransm`.
- Evidence: `recovered/decrypted/trigger_tr_dm_stktrans.sql:1` and `:3`;
  `recovered/decrypted/trigger_tr_dm_stktransm.sql:1` and `:3`.
- Confidence: V
- Parity test: `parity:customer-return:REP-6` (planned)

### REP-7  How the two replication layers fit together is not settled

- Statement: the database also has Sybase Replication Server support objects (`rs_lastcommit`,
  `rs_threads`, `rs_marker` and others) and an application-level branch-to-HQ protocol (`srep*`
  libraries, `branch_main30` staging, "main30" screens). Which layer moves `stktrans`, `stktransm`,
  `stkbal`, `stkbalexpiry` and `personsdata` between nodes, and in which order, was not recovered.
  The `r3*` tables (REP-2) are the staging side of the application layer; the receiving side that
  fills HQ's tables is not recovered.
- Worked example (made-up): none, behaviour is not captured.
- Tables and columns: `rs_lastcommit`, `rs_threads`, `r3stktrans`, `r3stktransm`, `branch_main30`.
- Trigger, proc or screen: `rs_*` procedures; `srep*` PowerScript libraries; screens
  `w_branch_to_main30`, `w_main_from_branch30`.
- Evidence: `REPLICATION-BACKUP-ANALYSIS.md:9-32` (two layers; relationship marked inferred at
  `:31-32`); `audit:122` (FIN-1, the receiver `srep4_10` deletes and re-inserts some rows).
- Confidence: G
- Parity test: `parity:transfer-receive:REP-7` (planned)
