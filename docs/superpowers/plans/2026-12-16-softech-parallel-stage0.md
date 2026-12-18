# SOFTECH parallel operation — Stage 0 (foundation) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the shared foundation every SOFTECH writer in stages 1–5 relies on: per-branch writer
gates, SOFTECH user-code stamping, a test-server guard, the native-capture and golden-comparison
tools, the per-document parity framework, the admin tab, the rulebook skeleton and the test-server
runbook.

**Architecture:** One new Django app `apps/softech_parallel` holds everything new (it is also the
first piece of the "one SOFTECH connection layer" in spec §5.7). It sits **under** the existing
global switches (`config/writers.py` `writer_allowed()`, `SOFTECH_READ_ONLY`) and never replaces
them. Capture and golden tools run only against the test server; parity reads live nodes read-only
for our own documents. No SOFTECH write is added in this stage.

**Tech Stack:** Django 4.2 + DRF, PostgreSQL, Sybase ASE via `config/sybase.py` (jConnect/jpype),
APScheduler, React 18 (existing `/sync` page), Django `TestCase`/`SimpleTestCase`.

**Spec:** `docs/superpowers/specs/2026-12-16-softech-parallel-operation-design.md`

## Global Constraints

- **Prerequisite:** the logic-audit batch 1 (branch `claude/softech-logic-audit`, commit `4bf53394`:
  `config.sybase.node_identity_error`, `node_own_branch`) is merged to `main` before Task 3 starts.
  Branch this work from `main` after that merge.
- No new SOFTECH **write** in this stage. Every SOFTECH access goes through `config/sybase.py`.
- The global flag stays the master: `branch_writer_allowed(flag, branch)` is never true when
  `writer_allowed(flag)` is false.
- An automatic job may only switch a gate **off**. Switching **on** needs an admin, a non-empty reason,
  and for a branch's first time, `owner_signed_off=True`.
- Money and quantities are `Decimal` end to end; quantities compare at 5 dp, money at the stored scale.
  No floats.
- Parity notifications and logs carry counts and document keys only — no names, phones, PICs.
- Capture files contain real data: they are written to `settings.SOFTECH_CAPTURE_DIR` (outside the
  repo), never committed, never exported.
- Arabic-first UI copy; every new screen/tab updates `apps/help/content/sync.py` (Arabic + English)
  and bumps its `updated` date (CLAUDE.md 5b).
- Security definition of done (CLAUDE.md): prefix `softech-parallel` mapped in
  `core/middleware/module_access.py` to module `sync`; views use `MatrixPermission`; list endpoints
  get a row in `apps/tests/perf/budgets.py`.
- Tests: `python manage.py test apps.tests.<module> -v 2`.

## Review Focus

1. **Gate switched off while a write is in flight** → the writer must re-check the gate immediately
   before executing; `assert_gate_open()` raises after a switch-off. Test in Task 1.
2. **Staff with a blank/whitespace `softech_user_id`, or whose ERP user is inactive** → refused with
   an Arabic message, never stamped with an empty code. Test in Task 2.
3. **Capture tables without a key, with NULLs or duplicate rows** → multiset diff counts duplicates
   and NULL-safe; `Decimal('1.10') == Decimal('1.1')` treated as equal. Test in Task 4.
4. **Branch node unreachable during a parity check** → the case is `unchecked`, retried next morning,
   and the gate is **not** touched. Test in Task 6.
5. **Two admins changing the same gate at once / switch-on with no reason** → row lock, one wins,
   both audited; empty reason refused. Test in Task 1.

---

## File structure

| File | Responsibility |
|---|---|
| `apps/softech_parallel/models.py` | `WriterBranchGate`, `ParityCase` |
| `apps/softech_parallel/gates.py` | gate checks and switching |
| `apps/softech_parallel/users.py` | staff → SOFTECH user code |
| `apps/softech_parallel/capture.py` | snapshot + diff of SOFTECH tables (test server only) |
| `apps/softech_parallel/golden.py` | compare our run's diff with a native capture |
| `apps/softech_parallel/parity.py` | per-document parity framework + registry |
| `apps/softech_parallel/contract.py` | shared batch wrapper + write-error classifier |
| `apps/softech_parallel/views.py`, `urls.py`, `serializers.py` | admin API |
| `apps/softech_parallel/management/commands/softech_capture.py` | capture CLI |
| `apps/softech_parallel/management/commands/softech_golden_check.py` | golden CLI |
| `apps/softech_parallel/management/commands/softech_parity_recheck.py` | next-morning recheck |
| `config/sybase.py` | add `test_server_error()` |
| `frontend/src/pages/sync/WriterGatesTab.jsx` | «بوابات الكتابة» tab on `/sync` |
| `docs/softech-rulebook/` | rulebook skeleton + shared rule files |
| `docs/softech-recovery/test-server-runbook.md` | owner/IT runbook for the test server |

---

### Task 1: Per-branch writer gates

**Files:**
- Create: `apps/softech_parallel/__init__.py`, `apps.py`, `models.py`, `gates.py`, `admin.py`, `migrations/0001_initial.py`
- Modify: `config/settings*.py` (`INSTALLED_APPS`), `apps/audit/models.py` (`ACTION_CHOICES`)
- Test: `apps/tests/test_softech_parallel_gates.py`

**Interfaces:**
- Produces:
  - `WriterBranchGate(flag: CharField(64), branch: FK branches.Branch, is_on: bool=False, signed_off_at: datetime|None, changed_by: FK StaffProfile|None, reason: TextField, changed_at: auto_now)`; unique `(flag, branch)`.
  - `class GateClosed(Exception)`
  - `branch_writer_allowed(flag: str, branch_code: str) -> bool`
  - `assert_gate_open(flag: str, branch_code: str) -> None` (raises `GateClosed` with Arabic text)
  - `switch_on(flag: str, branch_code: str, *, by: StaffProfile, reason: str, owner_signed_off: bool = False) -> WriterBranchGate`
  - `switch_off(flag: str, branch_code: str, *, reason: str, by: StaffProfile | None = None) -> WriterBranchGate`
  - AuditLog actions `writer_gate_on` («بوابة كتابة — تشغيل»), `writer_gate_off` («بوابة كتابة — إيقاف»).

- [ ] **Step 1: Write the failing tests**

```python
class GateTests(TestCase):
    # fixtures: branch '130', admin profile, supervisor profile
    def test_closed_by_default(self):
        with override_settings(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=True):
            self.assertFalse(branch_writer_allowed('INVOICE_WRITER_ENABLED', '130'))

    def test_global_flag_is_master(self):
        switch_on('INVOICE_WRITER_ENABLED', '130', by=self.admin, reason='stage 1 pilot', owner_signed_off=True)
        with override_settings(WRITER_INSTANCE=True, INVOICE_WRITER_ENABLED=False):
            self.assertFalse(branch_writer_allowed('INVOICE_WRITER_ENABLED', '130'))

    def test_first_switch_on_needs_owner_sign_off(self):
        with self.assertRaises(ValidationError):
            switch_on('INVOICE_WRITER_ENABLED', '130', by=self.admin, reason='x')

    def test_switch_on_needs_admin_and_reason(self):
        with self.assertRaises(PermissionDenied):
            switch_on('INVOICE_WRITER_ENABLED', '130', by=self.supervisor, reason='x', owner_signed_off=True)
        with self.assertRaises(ValidationError):
            switch_on('INVOICE_WRITER_ENABLED', '130', by=self.admin, reason='  ', owner_signed_off=True)

    def test_switch_off_without_user_is_allowed_and_audited(self):
        switch_on(...); switch_off('INVOICE_WRITER_ENABLED', '130', reason='parity difference DOC 10/130/55')
        self.assertTrue(AuditLog.objects.filter(action='writer_gate_off').exists())

    def test_assert_gate_open_raises_after_switch_off(self):  # Review Focus 1
        ...; switch_off(...)
        with self.assertRaises(GateClosed): assert_gate_open('INVOICE_WRITER_ENABLED', '130')

    def test_unknown_flag_refused(self):
        with self.assertRaises(KeyError): branch_writer_allowed('NOPE', '130')

    def test_concurrent_switch_rows_locked(self):  # Review Focus 5: select_for_update used
        with CaptureQueriesContext(connection) as q: switch_off('INVOICE_WRITER_ENABLED', '130', reason='r')
        self.assertTrue(any('FOR UPDATE' in x['sql'] for x in q.captured_queries))
```

- [ ] **Step 2: Run to verify they fail** — `python manage.py test apps.tests.test_softech_parallel_gates -v 2` → FAIL (module not found).
- [ ] **Step 3: Implement models, migration and `gates.py`.** `branch_writer_allowed` = `writer_allowed(flag)` (raises `KeyError` on unknown flag) **and** gate row `is_on`. Switching uses `transaction.atomic()` + `select_for_update()`; the first switch-on for a (flag, branch) sets `signed_off_at` and requires `owner_signed_off=True`; admin check via `apps/users/roles.py` (no literal role lists). Each change writes `AuditLog.log(action, user=by, obj=gate, changes={'is_on': [old, new]}, note=reason)`.
- [ ] **Step 4: Run to verify they pass** — same command → OK.
- [ ] **Step 5: Commit** — `feat(softech-parallel): per-branch writer gates under the global flag`

---

### Task 2: Staff → SOFTECH user code

**Files:**
- Create: `apps/softech_parallel/users.py`
- Test: `apps/tests/test_softech_parallel_users.py`

**Interfaces:**
- Consumes: `StaffProfile.softech_user_id`, `StaffProfile.erp_user` (`ERPUser.is_active`).
- Produces: `class NoSoftechUser(Exception)`; `softech_user_code(profile: StaffProfile) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
def test_returns_stripped_code(self):       # softech_user_id=' 57 ' → '57'
def test_blank_code_refused(self):          # '' and '   ' → NoSoftechUser, message contains 'كود مستخدم سوفتك'
def test_inactive_erp_user_refused(self):   # erp_user.is_active=False → NoSoftechUser
def test_no_erp_user_link_but_code_ok(self):# erp_user=None, code '57' → '57'
```

- [ ] **Step 2: Run to verify they fail** — `python manage.py test apps.tests.test_softech_parallel_users -v 2`.
- [ ] **Step 3: Implement `softech_user_code`.** Arabic message: «لا يوجد كود مستخدم سوفتك مربوط بحسابك — اطلب من المسؤول إنشاءه وربطه قبل الترحيل.»
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(softech-parallel): resolve the staff member's own SOFTECH user code`

---

### Task 3: Test-server guard

**Files:**
- Modify: `config/sybase.py` (add after `node_identity_error`), `config/settings*.py` (`SOFTECH_TEST_SERVER_NAME = config('SOFTECH_TEST_SERVER_NAME', default='')`), `deploy/staging.env.example` (document the key, empty)
- Test: `apps/tests/test_test_server_guard.py`

**Interfaces:**
- Produces: `test_server_error(conn) -> str` — `''` only when `settings.SOFTECH_TEST_SERVER_NAME` is non-empty **and** `select @@servername` on `conn` equals it (trimmed, case-insensitive); otherwise an Arabic refusal. Used by Tasks 4 and 5.

- [ ] **Step 1: Write the failing tests** (mock connection as in `test_node_identity.py`):

```python
def test_matching_server_passes(self):          # setting 'ELZ_TEST', @@servername 'elz_test ' → ''
def test_production_name_refused(self):         # @@servername 'SOFTECH_HQ' → message contains 'ليس خادم الاختبار'
def test_empty_setting_refuses_everything(self):# setting '' → refusal even if names "match"
def test_query_failure_refuses(self):           # cursor.execute raises → refusal, no exception escapes
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `test_server_error`.**
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(sybase): refuse capture/golden tooling unless connected to the named test server`

---

### Task 4: Native capture (snapshot + diff)

**Files:**
- Create: `apps/softech_parallel/capture.py`, `management/commands/softech_capture.py`, `apps/softech_parallel/capture_specs/` (one JSON per workflow; Stage 0 ships `generic.json`)
- Modify: settings (`SOFTECH_CAPTURE_DIR = config('SOFTECH_CAPTURE_DIR', default='')`)
- Test: `apps/tests/test_softech_parallel_capture.py`

**Interfaces:**
- Consumes: `test_server_error` (Task 3), `config.sybase.get_sybase_connection` / `get_branch_connection` under profile `test`.
- Produces:
  - `CaptureSpec = {"tables": [{"name": str, "key": [str] | null, "where": str | null}], "count_all_tables": bool}`
  - `snapshot(conn, spec: dict, params: dict) -> Snapshot` — `Snapshot = {"tables": {name: [row dict]}, "counts": {table: int}}`
  - `diff_snapshots(before: Snapshot, after: Snapshot, spec: dict) -> CaptureDiff` — `CaptureDiff = {table: {"inserted": [row], "deleted": [row], "updated": [{"key": dict, "before": row, "after": row}]}, "_unlisted_count_changes": {table: [before, after]}}`
  - `normalise_value(v) -> str | None` (Decimal normalised: `Decimal('1.10')`→`'1.1'`; strings right-stripped; dates ISO).
  - CLI: `softech_capture begin <name> --spec <file> [--branch 130] [--param k=v]` and `softech_capture end <name>` → writes `<SOFTECH_CAPTURE_DIR>/<name>.json` (`{"spec":…, "before":…, "after":…, "diff":…}`).

- [ ] **Step 1: Write the failing tests** (pure functions; no database):

```python
def test_insert_update_delete_by_key(self):
    spec = {"tables": [{"name": "stkbal", "key": ["storecode", "itemcode"]}]}
    before = {"tables": {"stkbal": [{"storecode": "1", "itemcode": "9", "nowqty": Decimal("5")}]}, "counts": {}}
    after  = {"tables": {"stkbal": [{"storecode": "1", "itemcode": "9", "nowqty": Decimal("3.00000")}]}, "counts": {}}
    d = diff_snapshots(before, after, spec)
    self.assertEqual(d["stkbal"]["updated"][0]["after"]["nowqty"], "3")

def test_keyless_multiset_counts_duplicates_and_nulls(self):   # Review Focus 3
    # before: 1×row A; after: 2×row A + row with NULL column → inserted == [A, B-with-None]

def test_decimal_scale_is_equal(self):          # normalise_value(Decimal('1.10')) == normalise_value(Decimal('1.1'))

def test_unlisted_count_change_reported(self):  # counts {'acctrans': 10} → {'acctrans': 12} with acctrans not in spec
                                                # → d["_unlisted_count_changes"] == {"acctrans": [10, 12]}

def test_cli_refuses_off_test_server(self):     # patch test_server_error → 'refused'; call_command raises CommandError, no file written
def test_cli_refuses_without_capture_dir(self): # SOFTECH_CAPTURE_DIR='' → CommandError
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `capture.py` and the command.** `where` clauses take named params only via `?` binding (never string-formatted values). `count_all_tables` runs `select count(*)` per user table from `sysobjects where type='U'`. `begin` stores the before snapshot to `<dir>/<name>.before.json`; `end` loads it, snapshots again, diffs, writes `<name>.json`.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(softech-parallel): native capture snapshot and diff for the test server`

---

### Task 5: Golden comparison

**Files:**
- Create: `apps/softech_parallel/golden.py`, `management/commands/softech_golden_check.py`
- Test: `apps/tests/test_softech_parallel_golden.py`

**Interfaces:**
- Consumes: `CaptureDiff` (Task 4).
- Produces:
  - `Mismatch = {"table": str, "kind": "missing"|"extra"|"value", "key": dict, "column": str|None, "native": str|None, "ours": str|None}`
  - `compare(native: CaptureDiff, ours: CaptureDiff, *, allowed_columns: set[tuple[str, str]], renumber: dict[str, list[str]]) -> list[Mismatch]`
    - `allowed_columns`: `(table, column)` pairs ignored (default per spec: `trans_time`, `table_dumped` on every table, plus the writer's stamp column). **User code columns are never allowed.**
    - `renumber`: `{table: [columns]}` holding document numbers; each run's values are replaced by their rank in that run (`1st new number`, `2nd`…) so two runs from the same restored start compare equal.
  - CLI: `softech_golden_check <native_capture> <our_capture> --allowed table.col ... --renumber table.col ...` → prints mismatches, exit code 1 if any.

- [ ] **Step 1: Write the failing tests**

```python
def test_identical_diffs_match(self): self.assertEqual(compare(d, d, allowed_columns=set(), renumber={}), [])
def test_value_difference_reported(self):   # stkbal.nowqty '3' vs '4' → one Mismatch kind 'value', column 'nowqty'
def test_missing_row_reported(self):        # native inserted acctrans row, ours none → kind 'missing'
def test_allowed_column_ignored(self):      # trans_time differs, allowed → []
def test_user_code_never_allowed(self):     # allowed_columns containing ('stktransm','usercode') → ValueError
def test_renumber_makes_docnumbers_comparable(self):  # native docnumber 55, ours 56, both first new number → []
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `compare` and the command.** The set of user-code columns comes from a module constant `USER_CODE_COLUMNS = {'usercode', 'user_code', 'userid'}`; the builder extends it from the recovered DDL for the Stage 1 tables.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(softech-parallel): golden comparison of our run against the native capture`

---

### Task 6: Per-document parity framework

**Files:**
- Modify: `apps/softech_parallel/models.py` (+ migration `0002`)
- Create: `apps/softech_parallel/parity.py`, `management/commands/softech_parity_recheck.py`
- Modify: scheduler registration (where `run_scheduler` registers jobs): add `softech_parity_recheck` daily 07:30 Cairo, registered only when setting `SOFTECH_PARITY_RECHECK_ENABLED` is True (default False). It only reads, so it is **not** added to `WRITER_JOBS`.
- Test: `apps/tests/test_softech_parallel_parity.py`

**Interfaces:**
- Consumes: `switch_off` (Task 1), `config.sybase.get_branch_connection`, notifications service used by existing admin alerts (`apps/notifications`).
- Produces:
  - `ParityCase(workflow: str, flag: str, branch: FK Branch, doc_key: JSON {"branchcode","doccode","docnumber","docdate"}, stamp: str, status: 'ok'|'different'|'unchecked', differences: JSON list, checks: int, first_checked_at, last_checked_at)`; unique `(workflow, branch, stamp)`.
  - `@dataclass ExpectedEffect: rows: dict[str, list[dict]]` (table → expected rows, keyed as in a capture spec)
  - `register(workflow: str, *, flag: str, expected: Callable[[conn, dict], ExpectedEffect], read: Callable[[conn, dict], dict[str, list[dict]]])`
  - `check_document(workflow: str, branch_code: str, doc_key: dict, stamp: str) -> ParityCase`
    - node unreachable / `SoftechNodeUnavailable` → status `unchecked`, **gate untouched** (Review Focus 4)
    - any difference (compared with `golden.compare` semantics on rows) → status `different`, `switch_off(flag, branch, reason=f'parity {workflow} {doc_key}')`, admin notification with counts and doc key only
  - Built-in workflow `'generic_doc'` (Stage 0 self-test): expected = exactly one `stktransm` header with our stamp and `docvalue` equal to the sum of its `stktrans.transprice_total` lines.

- [ ] **Step 1: Write the failing tests** (register a fake workflow with in-memory `expected`/`read`):

```python
def test_match_records_ok(self):               # status 'ok', gate still on
def test_difference_switches_gate_off(self):   # status 'different'; branch_writer_allowed → False; AuditLog writer_gate_off
def test_unreachable_node_is_unchecked(self):  # read raises SoftechNodeUnavailable → 'unchecked', gate still on, no notification
def test_recheck_command_revisits_unchecked_and_yesterday(self):  # unchecked + ok-from-yesterday rechecked; checks incremented
def test_notification_has_no_personal_data(self):  # body contains doc key and counts; no 'phone', no PIC digits from fixture
def test_generic_doc_mismatch_on_docvalue(self):   # header docvalue 100 vs lines 90 → 'different'
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement.** Reads are plain `SELECT … WHERE branchcode=? AND doccode=? AND docnumber=? AND docdate=?` on the document's own node, one connection per document, closed in `finally`.
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(softech-parallel): per-document parity with automatic gate switch-off`

---

### Task 7: Admin API + «بوابات الكتابة» tab on `/sync`

**Files:**
- Create: `apps/softech_parallel/serializers.py`, `views.py`, `urls.py`; `frontend/src/pages/sync/WriterGatesTab.jsx`
- Modify: `config/urls.py` (`path('api/softech-parallel/', include(...))`), `core/middleware/module_access.py` (`'softech-parallel': 'sync'`), the `/sync` page (add tab, `useHelpTab('writer-gates')`), `apps/help/content/sync.py` (tab text AR+EN, bump `updated`), `apps/tests/perf/budgets.py` (two list rows)
- Test: `apps/tests/test_softech_parallel_api.py`

**Interfaces:**
- Consumes: Tasks 1 and 6.
- Produces:
  - `GET  /api/softech-parallel/gates/` → `[{flag, protects, branch_code, branch_name, is_on, global_on, signed_off_at, changed_by, reason, changed_at}]` for every `(WRITER_FLAGS × live branches)` that has a row (cursor-paginated).
  - `POST /api/softech-parallel/gates/switch/` body `{flag, branch_code, on: bool, reason, owner_signed_off?}` → admin only for `on=true`; `sync`/`edit` for `on=false`.
  - `GET  /api/softech-parallel/parity-cases/?status=&workflow=&branch=` (cursor-paginated, newest first).

- [ ] **Step 1: Write the failing tests**

```python
def test_list_requires_sync_view(self):            # salesperson → 403; admin → 200
def test_switch_on_admin_only(self):               # supervisor on=true → 403; admin with reason + sign-off → 200, gate on
def test_switch_off_by_supervisor_with_edit(self): # supervisor with sync/edit, on=false → 200
def test_parity_cases_filter_and_order(self):      # ?status=different returns only those, newest first
def test_gates_list_budget(self):                  # assert_budget('softech_parallel_gates', ...) flat as rows grow
def test_parity_list_budget(self):
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement API with `MatrixPermission('sync', ...)`, the tab (table of gates with on/off switch; switch-on opens an inline reason field and a sign-off checkbox — no modal), and the help text.**
- [ ] **Step 4: Run** `python manage.py test apps.tests.test_softech_parallel_api apps.tests.test_help -v 2` and `npm --prefix frontend run build` → both pass.
- [ ] **Step 5: Commit** — `feat(softech-parallel): writer gates and parity cases on /sync`

---

### Task 8: Rulebook skeleton and shared rule files

**Files:**
- Create: `docs/softech-rulebook/README.md` (purpose, confidence marks V/T/I/G, rule entry template, "SOFTECH defect" note format, link to spec), `docs/softech-rulebook/shared/numbering.md`, `stock-ledger-and-cost.md`, `expiry-lots.md`, `party-balances.md`, `accounting-rows.md`, `replication-marks.md`, and empty workflow stubs `purchase.md`, `purchase-return.md`, `transfer-send.md`, `transfer-request.md`, `transfer-receive.md`, `customer-return.md`, `stock-count.md` (heading + "to be filled in stage N").
- Modify: `docs/architecture/11_ERP_INDEX.md` (row pointing to the spec, this plan and the rulebook)

- [ ] **Step 1: Fill each shared file from recovered evidence** — `Softech-Copycat/REBUILD-SPEC.md` §2–§5, `POSTING-NUMBERING-ANALYSIS.md`, `recovered/decrypted/*.sql` (`tr_stktrans`, `tr_stktransm`, `tr_lastdocnumbers`, `sp_expirytrans`, `tr_branchesales*`, `tr_acctrans2`). Every rule uses the template: ID, statement, worked example with numbers, tables/columns, trigger/proc, evidence path + line, confidence, parity test name. Corrections the logic audit §4 lists are applied, not copied.
- [ ] **Step 2: Check** every rule has an evidence path and a confidence mark: `grep -c "Confidence:" docs/softech-rulebook/shared/*.md` equals the number of `### ` rule headings in each file.
- [ ] **Step 3: Commit** — `docs(rulebook): skeleton and shared SOFTECH rules (numbering, stock, lots, balances, accounts, replication)`

---

### Task 9: Test-server runbook

**Files:**
- Create: `docs/softech-recovery/test-server-runbook.md`

- [ ] **Step 1: Write the runbook** covering, in order: owner purchases (paid ASE licence — confirm it loads a 12.5.2 dump; dedicated server ≥ 250 GB SSD / 32 GB RAM, office LAN); finding the real backup job, schedule, file and size (`softech_backup` / `cpharma_backup`, `e:\backup\`); restoring HQ to a **reference** database and a **scratch** database on port ≠ 5000 with server name = `SOFTECH_TEST_SERVER_NAME`; restoring one branch node dump; trying the SOFTECH client against the copy (copied `SOFTECH9.INI`) and recording the result; the capture session routine (restore scratch → `softech_capture begin` → key the case in SOFTECH → `end` → restore scratch → run our writer → capture → `softech_golden_check`); the `.env` keys (`SOFTECH_PROFILE=test`, `SOFTECH_TEST_HOST/PORT`, `SOFTECH_TEST_SERVER_NAME`, `SOFTECH_CAPTURE_DIR`, `SOFTECH_READ_ONLY` stays True outside the scratch session).
- [ ] **Step 2: Commit** — `docs(softech): test server runbook for capture and golden sessions`

---

### Task 10: Shared writer-contract helpers (spec §5.3 steps 1 and 5)

**Files:**
- Create: `apps/softech_parallel/contract.py`
- Test: `apps/tests/test_softech_parallel_contract.py`

**Interfaces:**
- Produces:
  - `wrap_batch(statements: list[str]) -> str` — one T-SQL batch: `declare @err int select @err = 0`, `begin tran`, each statement followed by `select @err = @err + abs(@@error)`, then `if @err = 0 and @@trancount > 0 commit tran else rollback tran`, then `select @err`. Statements are already parameter-bound by the caller; this function adds no values.
  - `TRIGGER_REFUSAL_RANGES = ((21100, 21240), (22100, 22160))`
  - `classify_write_error(exc) -> Literal['definite', 'unknown']` — `'definite'` when the SQL error number (walk `config.sybase.sql_reason_chain(exc)`) is in a refusal range or is a duplicate-key error (2601/2627); `'unknown'` only for timeouts / lost connection (`config.sybase.is_timeout_error`). Anything else → `'definite'`.

- [ ] **Step 1: Write the failing tests**

```python
def test_batch_accumulates_every_error(self):
    sql = wrap_batch(["insert into a values (?)", "insert into b values (?)"])
    self.assertEqual(sql.count("select @err = @err + abs(@@error)"), 2)
    self.assertIn("if @err = 0 and @@trancount > 0 commit tran else rollback tran", sql)
def test_trigger_refusal_is_definite(self):   # fake SQLException error code 21225 → 'definite'
def test_duplicate_key_is_definite(self):     # 2601 → 'definite'
def test_timeout_is_unknown(self):            # is_timeout_error → True → 'unknown'
def test_other_error_is_definite(self):       # 207 (invalid column) → 'definite'
```

- [ ] **Step 2: Run to verify they fail.**
- [ ] **Step 3: Implement `contract.py`.**
- [ ] **Step 4: Run to verify they pass.**
- [ ] **Step 5: Commit** — `feat(softech-parallel): shared batch wrapper and write-error classifier`

---

## Stages 1–5 (each gets its own plan when its captures exist)

| Stage | Plan to write | Starts when |
|---|---|---|
| 1 Purchase + purchase return | audit fixes PUR-2…8 in `apps/invoices/writer.py` (using `wrap_batch` / `classify_write_error`); rulebook `purchase*.md`; capture spec; golden cases; wire `assert_gate_open` + `softech_user_code`; parity `register('purchase', …)` | Stage 0 merged, test server live, captures recorded |
| 2 Transfer send + ISR | T125-1…5, ISR-1/2, RPA stamp cross-check | Stage 1 live on one branch |
| 3 Transfer receive (25) | new writer from `apps/transits` | Stage 2 captures |
| 4 Stock count posting | new writer from `apps/stockcount`; supervisor/admin approval, no self-approval | Stage 3 captures |
| 5 Customer return (30) | detailed design back to the owner first (refunds) | owner approval |
