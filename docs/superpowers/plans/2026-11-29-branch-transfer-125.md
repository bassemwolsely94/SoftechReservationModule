# Branch transfers into SOFTECH — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** branch-shipped transfers reach SOFTECH's «إذن صرف لفرع» (doc 125) without retyping: through a
two-person «تجهيز التحويل» screen, a direct doc-125 writer, the screen robot, or manual entry.

**Architecture:**
- Stage 1 (S0, detailed here) learns exactly how SOFTECH stores a native 125: a read-only anatomy probe,
  a findings doc, a row builder proven against a captured native document, and a rollback-only insert
  probe.
- Stages 2–5 (roadmap below) each get their own detailed plan once S0's findings fix the columns, the lot
  table, the triggers and the numbering rule.

**Tech Stack:** Django 5 / DRF, Sybase ASE through `config/sybase.py` (jConnect), PostgreSQL, React/Vite.

**Spec:** `docs/superpowers/specs/2026-11-29-branch-transfer-125-design.md` (owner-approved 2026-11-29).

## Global Constraints

- SOFTECH is read only through `config/sybase.py`. Every query in S0 Tasks 1–3 is SELECT (or `SET ROWCOUNT`).
- The only DML in S0 lives in `apps/transfers/writer_125.py::_write_tx`. Its probe caller passes
  `commit=False` and **always rolls back**, including on any exception.
- Probe runs need `SOFTECH_PROBES_ENABLED=True` (`core.softech_switches.command_require_probes`), switched
  on deliberately, run, and switched off. A live write also needs `TRANSFER_125_WRITER_ENABLED`, default
  **OFF** (`config/writers.py`), which is not used in S0.
- Write register: `apps/tests/security/softech_write_manifest.py` gets the
  `apps/transfers/writer_125.py::batch_sql` entry (the static scanner finds the write SQL in the function
  that builds the batch; `_write_tx` runs it). Editing `apps/tests/security` needs the owner's yes (given
  with this plan's approval).
- ASE: no `TOP n` (use `SET ROWCOUNT n` … `SET ROWCOUNT 0`); never call `getColumnTypeName`; docnumbers are
  per (branch, doctype), so never query a docnumber without its branch and doccode.
- Never touch store 110. Never write br100 rates. The root folder stays on main; work in worktree
  `wt-branch-transfer`. Run one test module at a time (PC memory); no tests 01:45–03:00. Merges go through
  the coordinator session.
- New NOT NULL columns get `db_default` (test_migration_rules). New switches appear in `deploy/*.env.example`
  (test_go_live).

## Review Focus

- A native 125 with lines from **several lots / expiries of one item**. The anatomy must show how SOFTECH
  stores that (one line per lot, or a side table), and the builder must reproduce it.
- A native 125 in **strips** (fractional `transqty`). The builder must reproduce the exact rounding
  (5 decimals, half-up).
- A branch server **unreachable or slow** during the probe. The command reports it and exits non-zero;
  it never falls back to server 100 for a write.
- **The insert fails half-way** (a trigger error on line 2). Rollback still runs, and the probe reports
  which statement failed with nothing left behind (read-back after rollback = 0 rows).
- **A docnumber collision** with a 125 typed natively at the same moment. Allocation happens under HOLDLOCK
  inside the transaction, as `isr_writer._write_isr` does.

---

## Stage 1 (S0) — learn the native 125, prove the insert, roll back

### Task 1: Read-only anatomy probe `probe_transfer_125`

**Files:**
- Create: `apps/transfers/softech_125.py` (read-only helpers, no Django models)
- Create: `apps/transfers/management/commands/probe_transfer_125.py`
- Test: `apps/tests/test_transfer_125_probe.py`

**Interfaces:**
- Produces (all take an open SOFTECH connection; none writes):
  - `select_rows(conn, sql: str, params: list | None = None) -> list[dict]`. Raises `ValueError` unless
    `sql`, stripped and upper-cased, starts with `SELECT` or `SET ROWCOUNT`. Lower-cases column names
    from `cursor.description`.
  - `table_columns(conn, table: str) -> list[tuple[str, str, int]]` — (name, type, length) via
    syscolumns/sysobjects/systypes, `o.type='U'`.
  - `find_tables(conn, like: str) -> list[str]` — user tables whose name matches the LIKE pattern.
  - `table_triggers(conn, table: str) -> list[dict]` — `{name, text}` from sysobjects (type 'TR',
    deltrig/instrig/updtrig of the table) + syscomments text.
  - `recent_docs(conn, branchcode: str, doccode: str = '125', limit: int = 5) -> list[dict]` — full
    stktransm rows, newest first.
  - `doc_lines(conn, branchcode: str, doccode: str, docnumber: int) -> list[dict]` — full stktrans rows.
  - `rows_by_doc(conn, table: str, branchcode: str, doccode: str, docnumber: int) -> list[dict]` — any
    table holding (branchcode, doccode, docnumber) columns; `[]` if it lacks them.
  - `receipt_for(conn, issuing_branch: str, docnumber: int) -> list[dict]` — doc-25 headers with
    `docnumber2 = docnumber` and the issuing branch on the counterpart column the anatomy identifies.
  - `to_jsonable(obj) -> obj` — Decimal → str, date/datetime → ISO, bytes → hex.
- Command: `manage.py probe_transfer_125 --branch 150 [--doc N] [--receiver-branch 130] [--limit 3] [--out PATH]`
  - Without `--doc`: the newest `--limit` native 125s of the branch.
  - Writes one JSON snapshot per document to `media/reports/softech_125/<branch>_<doc>.json`:
    header, lines, lot / expiry rows from every `find_tables('%expir%')` table having doc columns,
    triggers of stktransm / stktrans / every expiry table, columns of all of them, the matching 25,
    and `max(docnumber)` for (branch, '125').
  - Prints a summary.

- [ ] **Step 1: Write failing tests** in `apps/tests/test_transfer_125_probe.py` (SimpleTestCase, a fake
  connection whose cursor records SQL and returns canned rows + `description`):
  - `test_select_rows_refuses_dml`: `select_rows(conn, "INSERT INTO stktrans …")` raises `ValueError`; so do
    `UPDATE`, `DELETE` and `  insert` with leading spaces and lower case.
  - `test_select_rows_maps_description_to_lowercase_dict`: description `('DocNumber',…)` → key `'docnumber'`.
  - `test_recent_docs_scopes_branch_and_doccode`: the executed SQL has `branchcode = ?` and `doccode = ?`
    with params `['150', '125']`, and is wrapped in `SET ROWCOUNT 3` / `SET ROWCOUNT 0`.
  - `test_to_jsonable_handles_decimal_dates_bytes`: `Decimal('1.20000')` → `'1.20000'`,
    `date(2026, 11, 28)` → `'2026-11-28'`, `b'\x01'` → `'01'`.
  - `test_command_writes_snapshot_and_never_writes_softech`: patch `get_branch_connection` with the fake
    connection; run the command with `--branch 150 --doc 77 --out <tmp>`; the JSON file exists with keys
    `header, lines, lot_rows, triggers, columns, receipt, max_docnumber`; every SQL the fake saw passes
    `select_rows`' guard.
- [ ] **Step 2: Run, expect failures.**
  `TEST_DB_NAME=test_bt125 python manage.py test apps.tests.test_transfer_125_probe --noinput`
  → ImportError / FAIL.
- [ ] **Step 3: Implement** `apps/transfers/softech_125.py` and the command. The command opens the branch
  node through `config.sybase.get_branch_connection(branch.effective_db_host, branch.effective_db_port,
  branch.db_name or 'SOFTECHDB9')` and the receiver likewise. An unreachable node prints «غير متاح» and
  exits with code 2.
- [ ] **Step 4: Run tests, expect PASS** (same command).
- [ ] **Step 5: Commit** `feat(transfers): read-only doc-125 anatomy probe (S0 task 1)`.

### Task 2: Run the anatomy on the office and write doc 42

**Files:**
- Create: `docs/architecture/42_SOFTECH_DOC125_ANATOMY.md`
- Create: `apps/tests/fixtures/softech_125_native.json` — ONE captured native 125 with ≥ 2 lines (ideally
  one item over 2 lots, and one strip line if any exists), with user codes and names replaced by
  placeholders.

- [ ] **Step 1: Run on the office (read-only):** `python manage.py probe_transfer_125 --branch 150 --limit 5`.
  Also run it for a branch that issues 125s often (pick by the transits mirror count) and for one 125
  issued **to** a branch, with `--receiver-branch`. Expected: JSON snapshots written, exit 0.
- [ ] **Step 2: Write doc 42** with these sections, every claim citing the snapshot file it came from:
  1. stktransm columns for doc 125: for each column, its value source (constant / branch / allocated /
     user / time / item master / sum of lines / receiver).
  2. stktrans columns: the same.
  3. Lots and expiry: which table holds them, keyed how; one line per lot or not.
  4. Triggers on every table touched: what each does (stock decrement, expiry move, totals); whether the
     writer must avoid chained mode.
  5. Docnumber allocation rule for (branch, '125'), with the evidence.
  6. Link to the receiving 25 (`docnumber2`, counterpart branch / store columns).
  7. Strips: how a part pack appears.
  8. Open questions for the owner, if any.
- [ ] **Step 3: Save the fixture** (one document, anonymised). Commit
  `docs(architecture): doc 42 — native SOFTECH doc 125 anatomy (S0 task 2)`.

### Task 3: Row builder proven against the native document

**Files:**
- Create: `apps/transfers/writer_125.py` (builder part only)
- Test: `apps/tests/test_transfer_125_builder.py`

**Interfaces:**
- Consumes: doc 42 mapping; fixture `softech_125_native.json`.
- Produces:
  - `@dataclass Doc125Line: itemcode: str; qty: Decimal; unit: str ('pack'|'strip'); packqty: int;
    expiry: date; stock_before: Decimal; cost: Decimal; saleprice: Decimal; saletax: Decimal;
    listcost: Decimal; batch: str = ''`. Per doc 42 §2: cost = `stkbal.nowcostprice` now; stock_before =
    `stkbal.nowqty` now; saleprice / saletax / listcost = `items.itemsaleprice / itemsalestax / itemcostprice`.
  - `@dataclass Doc125Plan: branchcode: str; storecode: str; to_branchcode: str; to_storecode: str;
    usercode: str; lines: list[Doc125Line]; reference: str = ''`. `reference` is the write attempt key;
    its column is decided by the probe (doc 42 §8.6).
  - `transqty(line: Doc125Line) -> Decimal` — packs as is; strips → `round(strips / packqty, 5)` half-up.
  - `build_rows(plan: Doc125Plan, *, docnumber: int) -> dict[str, list[dict]]` — `{table_name: [row, …]}`
    for every table doc 42 says the client writes (header first). Pure; no connection.
  - `ALLOCATED_OR_TIME: frozenset[str]` — the columns excluded from the golden comparison (docnumber, trans
    times, …), as doc 42 lists them.

- [ ] **Step 1: Write failing tests:**
  - `test_build_rows_reproduces_native_document`: rebuild the fixture's plan from its own values; for every
    table and row, every column outside `ALLOCATED_OR_TIME` equals the fixture's value.
  - `test_transqty_strips_round_half_up`: 1 strip of a 3-strip pack → `Decimal('0.33333')`; 2 → `'0.66667'`.
  - `test_build_rows_refuses_store_110`: `storecode='110'` raises `ValueError`.
  - `test_build_rows_refuses_qty_zero_or_negative`.
  - `test_multi_lot_item_gives_one_line_per_lot` (or the side-table equivalent doc 42 shows).
- [ ] **Step 2: Run, expect FAIL.** `python manage.py test apps.tests.test_transfer_125_builder --noinput`
- [ ] **Step 3: Implement** `build_rows`, `transqty` and the dataclasses per doc 42.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(transfers): doc-125 row builder matching a native document (S0 task 3)`.

### Task 4: Rollback-only insert probe

**Files:**
- Modify: `apps/transfers/writer_125.py` (add `_write_tx`)
- Create: `apps/transfers/management/commands/probe_transfer_125_write.py`
- Modify: `config/writers.py` (declare `TRANSFER_125_WRITER_ENABLED`, default False)
- Modify: `deploy/*.env.example` (the switch line, commented, OFF)
- Modify: `apps/tests/security/softech_write_manifest.py` (register `_write_tx`)
- Test: `apps/tests/test_transfer_125_write_probe.py`

**Interfaces:**
- Consumes: `build_rows`, `Doc125Plan`, `softech_125.select_rows`.
- Produces: `_write_tx(conn, plan: Doc125Plan, *, commit: bool) -> dict` →
  `{'docnumber', 'rows_written': {table: n}, 'readback': {table: [rows]}, 'stock_before': {...},
  'stock_after': {...}, 'committed': bool}`.
  - **Doc 42 §4–§5 decided this:** ONE unchained batch (`set chained off … begin tran … commit/rollback
    tran`), never `setAutoCommit(False)`, because chained mode breaks `sp_expirytrans` with err 2732.
    Reuse `apps/invoices/writer.py::_insert_sql / _sql_literal / _run_batch_sets` and
    `config.sybase.apply_write_batch_timeout`.
  - Docnumber = `lastdocnumberout + 1` from `lastdocnumbers holdlock` at the issuing branch; the counter
    is updated in the same batch.
  - Read back the inserted rows, `stkbal` and the `stkbalexpiry` lots of the touched items before and
    after the inserts, inside the batch.
  - The batch ends `commit tran` only when `commit=True` **and** header = 1 and lines = n; else
    `rollback tran`.
- Command: `manage.py probe_transfer_125_write --branch 150 --like-doc N --lines 2 --confirm`.
  - Calls `command_require_probes('probe_transfer_125_write')` first.
  - Builds a plan copying native doc N's first `--lines` lines with qty 1.
  - Calls `_write_tx(conn, plan, commit=False)`.
  - Prints the read-back diff against native doc N (columns outside `ALLOCATED_OR_TIME`) and the stock
    delta the triggers made inside the transaction.
  - Re-reads after the rollback: expected 0 rows and an unchanged stock.
  - Saves JSON to `media/reports/softech_125/probe_<branch>_<ts>.json`.

- [ ] **Step 1: Write failing tests** (fake connection recording `commit` / `rollback` / SQL):
  - `test_probe_never_commits`: `_write_tx(fake, plan, commit=False)` → `fake.commits == 0`,
    `fake.rollbacks == 1`, `result['committed'] is False`.
  - `test_rollback_on_exception`: the fake raises on the 2nd INSERT → the exception propagates,
    `fake.rollbacks == 1`, autocommit restored.
  - `test_commit_true_with_count_mismatch_rolls_back`: the read-back count is lower → `committed False`.
  - `test_docnumber_allocated_under_holdlock_in_same_tran`: the first statement after begin contains
    `HOLDLOCK` and filters branch + doccode.
  - `test_command_refuses_without_probe_switch`: `SOFTECH_PROBES_ENABLED=False` → CommandError, no
    connection opened.
  - `test_manifest_registers_the_write_site`: `'apps/transfers/writer_125.py::batch_sql' in WRITE_SITES` with
    `flag == 'TRANSFER_125_WRITER_ENABLED'` and `dry_run_default is True`.
- [ ] **Step 2: Run, expect FAIL.** `python manage.py test apps.tests.test_transfer_125_write_probe --noinput`
- [ ] **Step 3: Implement** `_write_tx`, the command, the switch, the env line and the manifest entry:
  - tables = doc 42's list;
  - idempotency = «S0: probe always rolls back; S2 adds the reference-key read-back + pg lock + status claim»;
  - audit = «probe: JSON report; S2: audit_softech_write»;
  - trigger = «cmd probe_transfer_125_write (SOFTECH_PROBES_ENABLED, rollback only)».
- [ ] **Step 4: Run, expect PASS.** Also run `apps.tests.security.test_softech_write_manifest` (or the
  module the manifest's own test lives in) and `apps.tests.test_go_live`.
- [ ] **Step 5: Commit** `feat(transfers): rollback-only doc-125 insert probe (S0 task 4)`.
- [ ] **Step 6: Live rollback probe with the owner:** switch `SOFTECH_PROBES_ENABLED` on, run on branch 150
  against a fresh native 125, switch it off. Expected: diff empty outside `ALLOCATED_OR_TIME`, stock back to
  its before value, 0 rows after rollback. Record the result in doc 42 §9 «Probe result». **Stop here: S0 done.**

---

## Roadmap — stages 2–5 (each gets its own detailed plan after S0)

- **S1 — record, rules, screen** (plan: `2026-xx-xx-branch-transfer-s1.md`):
  - TransferRequest gains: lot lines with unit; prepared_by; vehicle; source link; statuses `packed`,
    `writing`, `write_failed`; write attempt key.
  - Approver / preparer rules D4–D7: group 11 via the `TRANSFER_APPROVER_ERP_GROUPS` setting; home branch
    == SOFTECH branch. Today's `_can_supply_side` approve narrows.
  - Route table model + admin / purchasing editing.
  - «تجهيز التحويل» screen: live stock, nearest-expiry lots from `batches.StockExpiryBalance`, strips,
    packing step (D10, down only), manual vehicle.
  - Help AR/EN, perf budgets, branch-scope + canary, view / permission / business-rule tests.
- **S2 — direct writer:**
  - `writer_125.write(transfer)` from `packed`: pg advisory lock; status claim `packed → writing`; live
    stock / lot re-check on the branch node; reference-key read-back before any retry; `_write_tx(commit=True)`.
  - `audit_softech_write`, verify → `sent_to_erp`.
  - Switch OFF; first live write on one small transfer with the owner.
- **S3 — robot Stage 2 for screen 125:**
  - «تم التجهيز» with vehicle robot → `RpaJob(source_kind='reshuffle', source_ref=TR)`.
  - Finish the robot spec's open items (save keys, reference field, device zone, recipe key cells,
    strips, expiry split); verify → `sent_to_erp`.
  - Writer and robot honour each other's claims.
- **S4 — generators:**
  - التوزيعة / WhatsApp / shortage / engine pairs create TransferRequests per the route table.
  - `via_hq` → TR to HQ + an HQ ISR released by the receipt (the existing `isr_guards.receipt_status`,
    adapted to a TR feeder). Branch → HQ ISR generation removed.
  - Receipt (25) → `completed`; a cancelled 125 → source back to planned.
