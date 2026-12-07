# Branch transfers S2 (direct doc-125 writer) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pressing «تم التجهيز» on a transfer approved for the direct vehicle writes its doc 125 on the
sending branch's SOFTECH server, guarded so it can never be written twice, and audited. There is a preview,
a retry, and a way out for a stuck transfer.

**Architecture:**
- `writer_125.py` (pure builder + batch) gains three things:
  - the `vf2` stamp;
  - an «already there?» guard after the counter holdlock;
  - a lock-wait limit.
- A new orchestration module, `apps/transfers/writer.py`, does the following:
  - decides whether direct is available;
  - builds the live plan from the saved lots;
  - re-checks stock;
  - looks for the stamp;
  - claims `writing` through the I9 helper;
  - runs the batch;
  - settles the outcome.
- Views wire it into approve / pack and add the preview, retry and resolve endpoints. React shows them.

**Tech Stack:** Django, DRF, PostgreSQL, Sybase ASE 12.5.2 via jConnect (`config/sybase.py`), React/Vite.

**Spec:** `docs/superpowers/specs/2026-12-05-transfer-s2-direct-writer-design.md` (owner approved 2026-12-05).
Evidence: `docs/architecture/42_SOFTECH_DOC125_ANATOMY.md`.

## Global Constraints

- **Gate:** every SOFTECH write goes through `writer_125.batch_sql(commit=True)`, which refuses unless
  `writer_allowed('TRANSFER_125_WRITER_ENABLED')` holds and `S2_GUARDS_BUILT` is True.
  `S2_GUARDS_BUILT` flips to True only in Task 3, together with the guards.
- **Batch shape:** the batch stays one unchained batch.
  - `select @dn = lastdocnumberout + 1 from lastdocnumbers holdlock …`;
  - never update the counter (`counter_mode='none'`);
  - never set `table_dumped`.
  - S2 changes only three things: the header's `vf2` stamp, the in-batch guard, and `set lock wait 30`.
- **Stamp:** `write_key = 'TR' + str(pk)`, always ≤ 15 characters, stored in the header's `stktransm.vf2`.
  Lines keep `vf1..vf4` NULL.
- **Timing:**
  - Sybase call deadline: `DEADLINE_SECONDS = 60`;
  - lock wait: `LOCK_WAIT_SECONDS = 30`;
  - a `writing` transfer counts as stale (retry / resolve allowed) when `updated_at` is older than 120 s.
- **Connection:** the sending branch's own server only: `Branch.db_host`, never `effective_db_host`'s
  fallback to server 100. HQ (`'100'`) is never a direct sender. `'110'` is never a sender or a receiver.
- **Stores:** receiving store = the receiving branch's `softech_branch_id`. Sending store = the sending
  branch's `softech_branch_id`. A packed lot in any other store refuses the write.
- **SOFTECH user:** `tr.reviewed_by.softech_user_id`, the approver's. Direct is not offered when it is
  empty.
- **Exact Arabic texts:**
  - «الإدخال المباشر غير مفعّل»
  - «الإدخال المباشر غير متاح من المركز الرئيسي — يُرسل بطلب ISR»
  - «الفرع المصدر ليس له خادم سوفتك خاص — استخدم الإدخال اليدوي»
  - «ليس لديك كود مستخدم في سوفتك — لا يمكن اختيار الإدخال المباشر»
  - «الفرع 110 مغلق — لا تحويل منه أو إليه»
  - «تشغيلة في مخزن غير المخزن الرئيسي للفرع — أعد التجهيز»
  - «الرصيد تغيّر: «{name}» — أعد التجهيز»
  - «وُجد أكثر من إذن بنفس المفتاح — راجع سوفتك»
  - «تم إدخال إذن الصرف رقم {n} في سوفتك»
  - «الإذن موجود بالفعل — رقم {n}»
  - «نتيجة الإدخال غير مؤكدة — تحقق وأعد المحاولة»
  - «تعذّر الإدخال: {reason}»
  - «جارٍ الإدخال — تحقق أولاً»
  - «تعذّر الاتصال بخادم الفرع المصدر — أعد المحاولة»
  - «جارٍ الإدخال بواسطة طلب آخر — انتظر لحظة»
  - «تم الإدخال بالفعل — رقم {n}»
- **Audit:**
  - `AuditLog` for every state change, raising `RuntimeError` when `AuditLog.log` returns None inside an
    atomic block (I9 rule);
  - `core.softech_audit.audit_softech_write` for every batch sent, committed or not.
- **Permissions:** server-side only.
  - retry = the pack rule (`roles.TRANSFER_PACK_HQ_ROLES` or the sending branch);
  - resolve = `approval.approver_refusal(user, tr) is None`.
- **Chatter, alerts and notifications** only after the save succeeds.
- **Tests:**
  - one module at a time, `--keepdb --noinput`, never `--parallel`;
  - no test runs 01:45–03:00 Cairo;
  - SOFTECH is never contacted in tests: connections and `_run_sets` are patched.
- **Commits** end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Late commit.** The first call times out on our side and the transfer stays `writing`. On retry, the
   lookup sees nothing yet, but the batch guard finds the stamp. Expected: adopted, no second insert.
   Test: `test_retry_guard_adopts_late_commit` (Task 3).
2. **Two people press retry at once.** Expected: one batch only. The second gets «جارٍ الإدخال بواسطة طلب
   آخر — انتظر لحظة», or «تم الإدخال بالفعل — رقم N» if it arrives after the first finished.
   Tests: `test_concurrent_retry_one_batch`, `test_retry_after_done_refused` (Task 3).
3. **Stock dropped between packing and writing.** Expected: back to `approved`, nothing sent, the
   packer's lots kept. Test: `test_recheck_short_reverts_to_approved` (Task 3).
4. **The writer switch turned off between approve and pack.** Expected: pack succeeds, the transfer stays
   `packed` with no batch, and an approver can move it to manual after a lookup.
   Tests: `test_pack_direct_switch_off_stays_packed` (Task 4), `test_resolve_manual_after_lookup` (Task 5).
5. **Preview by a receiving-branch user without the cost permission.** Expected: rows shown with cost
   fields blank, and no write statement sent. Test: `test_preview_hides_cost_and_never_writes` (Task 5).

---

### Task 1: The batch: stamp, in-batch guard, lock wait; probe; doc 42

**Files:**
- Modify: `apps/transfers/writer_125.py`: `_check`, `build_rows`, `batch_sql`, `_run_sets`, `_write_tx`.
- Modify: `apps/transfers/management/commands/probe_transfer_125_write.py`: add `--stamp`.
- Modify: `docs/architecture/42_SOFTECH_DOC125_ANATOMY.md`:
  - §9 / §8.6: reference column = header `vf2`;
  - add the read-only check of 2026-12-05 (~3,700 native 125s in 90 days: `vf2` set on 0; receiving
    store = receiving branch code, HQ included; branches issue from `storecode = branchcode`; only HQ
    uses several stores).
- Modify: `apps/tests/security/softech_write_manifest.py` (the `writer_125.py::batch_sql` entry's
  `idempotency` text gains «in-batch vf2 guard after the counter holdlock»).
- Test: `apps/tests/test_transfer_125_builder.py`, `apps/tests/test_transfer_125_write_probe.py`.

**Interfaces:**
- Produces:
  - `writer_125.LOCK_WAIT_SECONDS = 30`.
  - `Doc125Plan.reference`: `''` or `^TR\d{1,13}$`; `_check` raises `ValueError` otherwise.
  - `build_rows(plan, docnumber=…)`: the header's `vf2` = `plan.reference or None`. Lines are unchanged.
  - `batch_sql(plan, *, commit, counter_mode=…, table_dumped_now=False, markers=False, guard_echo=False)`.
    - **Top of the batch:** `set lock wait 30`.
    - **Guard:** right after the holdlock select, and only when `plan.reference` is set:
      `select @exn = count(*), @ex = max(docnumber) from stktransm where branchcode = <bc> and doccode =
      '125' and vf2 = '<ref>'`.
    - **Inserts:** every insert is wrapped in `if @exn = 0 begin … end`. With no reference, `@exn = 0`.
    - **Commit condition:** `@exn = 0 and @hdr = 1 and @lines = n`.
    - **`guard_echo=True`** (probe only, requires `commit=False`): after the read-back, re-run the same
      count into `@again`.
    - **Final status row columns, in order:** `docnumber, hdr, lines, err, verified, existing,
      existing_count, guard_again`. `existing` = `isnull(@ex, 0)`. `guard_again` = `isnull(@again, -1)`.
  - `_run_sets(conn, sql, *, timeout: int | None = None)`: `timeout` overrides the batch budget through
    `config.sybase._apply_query_timeout`.
  - `_write_tx(conn, plan, *, commit, counter_mode=…, timeout=None, guard_echo=False) -> dict`. It adds
    the keys `existing: int`, `existing_count: int`, `guard_again: int` to today's dict.
  - `S2_GUARDS_BUILT` stays False in this task.

- [ ] **Step 1: Write the failing tests:**
  - `test_vf2_stamp_on_header_only`: a plan with `reference='TR42'`. `build_rows(...)['stktransm'][0]['vf2']
    == 'TR42'`, and every line has `vf2 is None`.
  - `test_reference_rejected`: `reference='X;drop'` and `reference='TR' + '1'*14` both raise `ValueError`.
  - The existing golden test against native #26122 stays green with `reference=''`.
  - `test_batch_guard_after_holdlock_before_insert`: in `batch_sql(plan_with_ref, commit=False)`:
    - the index of `holdlock` < the index of `vf2 = 'TR42'` < the index of `insert into stktransm`;
    - `'set lock wait 30'` appears before `begin tran`;
    - the text contains `if @exn = 0`;
    - the commit line contains `@exn = 0 and @hdr = 1`.
  - `test_batch_no_reference_no_guard_query`: with no reference, there is no `vf2 =` in the SQL.
  - `test_guard_echo_requires_rollback`: `batch_sql(plan, commit=True, guard_echo=True)` raises
    `ValueError`.
  - `test_write_tx_parses_existing`: patch `_run_sets` to return the capture sets plus a status row
    `['26200','0','0','0','0','26188','1','-1']`. The result has `existing == 26188`,
    `existing_count == 1`, `verified is False`, `committed is False`.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_125_builder apps.tests.test_transfer_125_write_probe --keepdb --noinput`.
  Expected: the new tests FAIL.
- [ ] **Step 3: Implement** the interfaces above.
  - Probe `--stamp TR<n>`: sets `plan.reference`, runs `_write_tx(commit=False, guard_echo=True)`, and
    prints `vf2 kept: <header vf2 from capture>` and `guard_again: <n>` (expected `TR<n>` and `1`).
  - Update doc 42 and the manifest text.
- [ ] **Step 4: Run** both modules, then `apps.tests.test_transfer_125_probe` and
  `apps.tests.security.test_softech_write_manifest` (or the module that loads the manifest; find it with a
  scoped Grep for `softech_write_manifest` under `apps/tests/security`). Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): 125 batch — vf2 stamp, in-batch guard, lock wait (S2)`.

### Task 2: Plan from saved lots, live re-check, lookup, direct availability

**Files:**
- Create: `apps/transfers/writer.py`
- Test: `apps/tests/test_transfer_s2_writer.py` (class `PlanAndChecksTests`, built on `wf.WorkflowBase`
  from `apps/tests/test_transfer_workflow.py`)

**Interfaces:**
- Consumes: `writer_125.Doc125Plan`, `Doc125Line`, `NEVER_STORES`, `WRITER_FLAG`;
  `config.writers.writer_allowed`; `apps.transfers.softech_125.select_rows`.
- Produces (all in `apps/transfers/writer.py`):
  - `HQ_CODE = '100'`, `DEADLINE_SECONDS = 60`, `STALE_SECONDS = 120`, `LOCK_NS = 125`.
  - `write_key(tr) -> str`, which returns `f'TR{tr.pk}'`.
  - `direct_refusal(tr, approver_profile) -> str`. It returns `''` when direct is available, else the
    first reason that applies, checked in this order:
    1. switch off;
    2. sender or receiver in `NEVER_STORES`;
    3. sender is HQ;
    4. the sending branch's `db_host` is blank;
    5. `approver_profile.softech_user_id` is blank.

    The texts are in Global Constraints.
  - `connect_sender(tr)`: `get_branch_connection(b.db_host, b.effective_db_port, b.db_name or
    'SOFTECHDB9')`. It raises `SenderUnreachable` (a new exception) on a blank host or a connect error.
  - `build_plan(conn, tr) -> Doc125Plan`.
    - **One `Doc125Line` per `TransferLot` with `packed_qty > 0`:** `unit='pack'`, `qty=packed_qty`,
      `expiry`, `batch`.
    - **From the sender's store:** `stock_before` and `cost` come from `stkbal` (`nowqty`,
      `nowcostprice`).
    - **From `items`:** `packqty`, `saleprice`, `saletax` and `listcost` come from `items` (`packqty`,
      `itemsaleprice`, `itemsalestax`, `itemcostprice`).
    - **Codes:** `storecode = branchcode = sender softech_branch_id`; `to_branchcode = to_storecode =
      receiver softech_branch_id`; `usercode = tr.reviewed_by.softech_user_id`;
      `reference = write_key(tr)`.
  - `recheck(conn, tr) -> str`. It returns `''` or the first refusal:
    - a lot whose `storecode` differs from the sender code;
    - `stkbalexpiry.itemqty` for (store, item, expiry, batch) below the summed packed packs of those lots;
    - `stkbal.nowqty` below the item total.
  - `lookup_stamp(conn, branchcode: str, key: str) -> list[int]`: docnumbers of
    `stktransm where branchcode=? and doccode='125' and vf2=?`.

- [ ] **Step 1: Write the failing tests.** Use a fake connection whose `select_rows` answers come from a
  dict keyed by table.
  - `test_direct_refusal_order`: one case per reason, each giving its exact text; all clear gives `''`.
  - `test_build_plan_from_packed_lots`: two lots on one line, one with `packed_qty=0`, give one
    `Doc125Line`. A strip lot with `packed_qty=Decimal('0.33333')` gives `qty == Decimal('0.33333')` with
    `unit 'pack'`. The codes, usercode and reference are as specified.
  - `test_recheck_other_store_refused` / `test_recheck_lot_short_refused` (text names the item) /
    `test_recheck_ok_returns_empty`.
  - `test_lookup_stamp_queries_vf2`: the SQL that was run contains `vf2 = ?` and `doccode = '125'`, and the
    params are `[branch, 'TR7']`.
  - `test_connect_sender_never_falls_back`: a blank `db_host` raises `SenderUnreachable` without calling
    `get_branch_connection`.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_s2_writer --keepdb --noinput`.
  Expected: FAIL (module missing).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the module. Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): S2 plan from lots, live re-check, stamp lookup, direct gate`.

### Task 3: `write_transfer`: lock, claim, write, settle; audit types; guards built

**Files:**
- Modify: `apps/transfers/writer.py`: add `WriteOutcome`, `write_transfer` and `adopt_or_none`.
- Modify: `apps/transfers/writer_125.py`: `S2_GUARDS_BUILT = True`.
- Modify: `apps/transfers/models.py`: add `write_error = models.TextField(blank=True, db_default='',
  default='', verbose_name='سبب تعذّر الإدخال')`.
  - Migration: `apps/transfers/migrations/0017_transferrequest_write_error.py`.
- Modify: `apps/audit/models.py`: new action choices.
  - Migration: `apps/audit/migrations/0057_transfer_s2_actions.py` (choices only).
- Modify: `apps/tests/security/softech_write_manifest.py`: the trigger text becomes «view pack / retry-write
  / resolve-write (TRANSFER_125_WRITER_ENABLED, writer instance)».
- Test: `apps/tests/test_transfer_s2_writer.py` (class `WriteTransferTests`)

**Interfaces:**
- Consumes: Task 2's functions; `writer_125._write_tx(…, timeout=DEADLINE_SECONDS)`;
  `transitions.transition`; `core.softech_audit.audit_softech_write`.
- **New audit choices** (key, label):

  | Key | Label |
  |---|---|
  | `transfer_write_claimed` | «تحويل — بدء الإدخال في سوفتك» |
  | `transfer_125_written` | «تحويل — إدخال إذن صرف في سوفتك» |
  | `transfer_125_adopted` | «تحويل — اعتماد إذن صرف موجود» |
  | `transfer_125_write_failed` | «تحويل — تعذّر إدخال إذن الصرف» |
  | `transfer_125_write_unclear` | «تحويل — نتيجة الإدخال غير مؤكدة» |
  | `transfer_125_write_refused` | «تحويل — رُفض الإدخال (الرصيد تغيّر)» |
  | `transfer_write_to_manual` | «تحويل — تحويل إلى إدخال يدوي» |

- Produces:
  - `@dataclass WriteOutcome`:
    - `kind`: `'written' | 'adopted' | 'refused' | 'failed' | 'unclear' | 'blocked'`;
    - `docnumber: int | None`;
    - `detail: str` (Arabic, shown to the user);
    - `transfer: TransferRequest` (re-read).
  - `write_transfer(tr, profile, request=None) -> WriteOutcome`, in this order:
    1. **Gate:** `writer_allowed` false → `blocked`, «الإدخال المباشر غير مفعّل», with no status change.
    2. **Lock:** `pg_try_advisory_lock(LOCK_NS, tr.pk)` on Django's default connection. Not acquired →
       `blocked`, «جارٍ الإدخال بواسطة طلب آخر — انتظر لحظة». The lock is released in `finally` with
       `pg_advisory_unlock`.
    3. **Claim:** `transition(...)` with:
       - `allowed`: `(status == 'packed' and vehicle == 'direct') or status == 'write_failed' or (status
         == 'writing' and updated_at <= now - STALE_SECONDS)`;
       - `apply`: sets `status='writing'`, `write_key`, `write_error=''`;
       - action `transfer_write_claimed`.

       `TransitionRefused` with status `sent_to_erp` → `blocked`, «تم الإدخال بالفعل — رقم {erp_reference}».
       Any other refusal → `blocked` with the refusal text.
    4. **Connect:** `connect_sender`; `SenderUnreachable` → `unclear`.
    5. **Look up:** `lookup_stamp`. One hit → settle as adopted. More than one → settle as failed with
       «وُجد أكثر من إذن بنفس المفتاح — راجع سوفتك».
    6. **Re-check:** `recheck`. If it refuses: in one atomic, under `select_for_update`, set status
       `approved` and `write_error = <reason>`, audit `transfer_125_write_refused` → `refused`.
    7. **Write:** `build_plan` + `_write_tx(conn, plan, commit=True, timeout=DEADLINE_SECONDS)`. Any
       exception → `unclear`. Then classify the result:
       - `committed` → written;
       - `existing_count == 1` → adopted with `existing`;
       - `existing_count > 1` → failed (duplicate text);
       - otherwise → failed with reason `f'err {err}, header {hdr}, lines {lines}'`.
       - `audit_softech_write('transfer_125_write', actor=profile, obj=tr, before=<capture stkbal_before
         + expiry_before>, after=<stkbal_after + expiry_after>, note=…, docnumber=…, write_key=…,
         outcome=kind)` runs for every batch sent.
    8. **Settle:** one atomic under `select_for_update`.
       - **written / adopted:**
         - status `sent_to_erp`;
         - `erp_reference = str(docnumber)`;
         - `sent_to_erp_at = now`;
         - `sent_to_erp_by = profile`;
         - `erp_match_status = 'pending'`;
         - `erp_check_attempts = 0`;
         - `write_error = ''`;
         - audit `transfer_125_written` / `_adopted`.
       - **failed:** status `write_failed`, `write_error = reason`, audit `transfer_125_write_failed`.
       - **unclear:** status stays `writing`, `write_error = «نتيجة الإدخال غير مؤكدة — …<short error>»`
         (through `core.errors.public_error`, with no host or credentials), audit
         `transfer_125_write_unclear`.
    9. **After the save:** chatter (`views._system_log` equivalent: import the helper, don't duplicate
       it) with the texts from Global Constraints. On written/adopted, also `phone_alert_hooks.on_transfer_status`
       and `_notify` to the requesting branch, as the manual send does.
  - `adopt_or_none(tr, profile, request=None) -> WriteOutcome | None`, used by Task 5's resolve:
    - connect, then `lookup_stamp(write_key(tr))`;
    - one hit → settle adopted and return the outcome;
    - none → return `None`;
    - unreachable → raise `SenderUnreachable`.

- [ ] **Step 1: Write the failing tests.** Patch `connect_sender`, `lookup_stamp`, `recheck`, `build_plan`
  and `writer_125._run_sets`. Turn the switch on with `override_settings`, the same way the writer-flag
  tests do (scoped Grep `writer_allowed` under `apps/tests`).
  - `test_switch_off_blocked_no_claim`: status stays `packed`, no audit, `_run_sets` not called.
  - `test_write_success_settles`:
    - status `sent_to_erp`, `erp_reference '26200'`, `erp_match_status 'pending'`;
    - one `transfer_write_claimed` and one `transfer_125_written`;
    - `audit_softech_write` called once;
    - the batch SQL passed to `_run_sets` contains `vf2 = 'TR<pk>'`.
  - `test_lookup_hit_adopts_without_batch`: `lookup_stamp → [26188]` gives `adopted` and
    `erp_reference '26188'`, and `_run_sets` is not called.
  - `test_lookup_two_hits_failed`: status `write_failed` with the duplicate text, no batch.
  - `test_recheck_short_reverts_to_approved`: status `approved`, the lots unchanged (`packed_qty` kept),
    `write_error` holds the reason, no batch.
  - `test_exception_after_send_is_unclear`: `_run_sets` raises `TimeoutError` → status `writing`,
    `transfer_125_write_unclear`.
  - `test_retry_guard_adopts_late_commit`:
    - first call unclear;
    - set `updated_at` back 121 s;
    - second call: lookup `[]`, `_run_sets` status row with `existing 26201, existing_count 1`;
    - result `adopted`, `erp_reference '26201'`;
    - `_run_sets` called exactly twice in total, and no `transfer_125_written`.
  - `test_clean_refusal_failed`: status row `verified 0, existing_count 0, err 2601` → `write_failed`.
  - `test_concurrent_retry_one_batch`: hold the advisory lock from a second connection (`connections`
    with `alias='default'` copied, or a raw psycopg connection from the same settings), then call
    `write_transfer` → `blocked` with the lock text, and `_run_sets` not called.
  - `test_retry_after_done_refused`: a `sent_to_erp` transfer → `blocked`, «تم الإدخال بالفعل — رقم N».
  - `test_writing_not_stale_blocked`: `writing`, updated 10 s ago → `blocked`.
  - `test_guards_built_flag`: `writer_125.S2_GUARDS_BUILT is True`.
  - `test_new_audit_choices`: all seven keys with their exact labels.
- [ ] **Step 2: Run** the module. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.** Generate the migrations with `makemigrations transfers --name
  transferrequest_write_error` and `makemigrations audit --name transfer_s2_actions`.
- [ ] **Step 4: Run** the module, then `python manage.py makemigrations --check --dry-run` (expected "No
  changes detected"), then the security manifest module from Task 1 and
  `apps.tests.test_transfer_125_write_probe`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): S2 guarded write_transfer — lock, claim, lookup, settle, audit`.

### Task 4: Approve with direct, write on pack, cancel guard, detail fields

**Files:**
- Modify: `apps/transfers/views.py`: `approve` (~381), `pack` (~459), `cancel`.
- Modify: `apps/transfers/serializers.py`: the detail serializer.
- Test: `apps/tests/test_transfer_s2_views.py` (class `ApprovePackTests`, on `wf.WorkflowBase`)

**Interfaces:**
- Consumes: `writer.direct_refusal`, `writer.write_transfer`, `WriteOutcome`.
- Behaviour:
  - **approve:**
    - `vehicle in ('manual', 'direct')`. `robot` keeps «غير متاح بعد — يأتي في المرحلة التالية».
    - `direct` with a non-empty `direct_refusal(tr, profile)` → 400 with that text.
    - Otherwise `tr.vehicle` = the chosen vehicle. The audit note is «اعتماد تحويل بين الفروع (مباشر)»
      when direct.
  - **pack:**
    - Unchanged up to its existing response.
    - Then, if `tr.status == 'packed' and tr.vehicle == 'direct'`, call `write_transfer(tr, profile,
      request)`.
    - The response is the detail serializer of the re-read transfer plus `write: {kind, docnumber,
      detail}` (`write` is `null` when no write ran). HTTP is 200 whenever the pack itself succeeded.
  - **cancel:** a `writing` transfer → 400 «جارٍ الإدخال — تحقق أولاً». `write_failed` keeps today's 400
    (not cancellable here).
  - **Detail serializer adds:**
    - `direct_available: bool` and `direct_refusal: str`, computed for the requesting user's profile;
    - `write_error: str`;
    - `can_retry_write: bool`: pack rule and (`write_failed` or stale `writing`);
    - `can_resolve_write: bool`: approver rule and (`write_failed`, stale `writing`, or `packed` + direct
      + switch off).

- [ ] **Step 1: Write the failing tests:**
  - `test_approve_direct_when_available` sets `vehicle 'direct'`.
  - `test_approve_direct_refused_switch_off` gives 400 with «الإدخال المباشر غير مفعّل».
  - `test_approve_direct_refused_no_usercode`.
  - `test_approve_direct_refused_hq_sender`.
  - `test_approve_robot_still_refused`.
  - `test_pack_direct_writes`: patch `write_transfer` to return written. The response `write.kind ==
    'written'`, and `write_transfer` was called once, after `transfer_packed` was saved.
  - `test_pack_manual_no_write`: `write` is null and `write_transfer` is not called.
  - `test_pack_direct_switch_off_stays_packed`: the real `write_transfer`, switch off → 200, status
    `packed`, `write.kind 'blocked'`.
  - `test_pack_all_zero_direct_no_write`: status `cancelled`, `write_transfer` not called.
  - `test_cancel_writing_refused` gives 400 with the exact text.
  - `test_detail_flags` checks `can_retry_write` / `can_resolve_write` for a `write_failed` transfer:
    - a packer sees `can_retry_write` True;
    - a non-approver packer sees `can_resolve_write` False;
    - an approver sees `can_resolve_write` True.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_s2_views --keepdb --noinput`.
  Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** this module, then serially `apps.tests.test_transfer_i9`, `test_transfers`,
  `test_transfer_workflow`, `test_transfer_approval`, `test_transfer_record`, `test_transfer_final_fixes`,
  `test_wave2_transfer_send`. Expected: PASS. An existing test that asserted the old «manual only»
  approve message for `direct` may be updated to the new rule; say so in the report.
- [ ] **Step 5: Commit** `feat(transfers): approve direct + write on pack + cancel guard (S2)`.

### Task 5: Preview, retry and resolve endpoints

**Files:**
- Modify: `apps/transfers/views.py` (three new actions).
- Modify: `apps/transfers/writer.py`: add `preview(tr, user) -> dict`.
- Test: `apps/tests/test_transfer_s2_views.py` (class `PreviewRetryResolveTests`)

**Interfaces:**
- **`GET /api/transfers/<pk>/preview-125/`** (the viewset is registered at the transfers prefix root):
  - **Who:** anyone who may view the transfer, the viewset's existing queryset scope.
  - **Statuses:** approved, packed, writing, write_failed. Other statuses → 400 «لا توجد معاينة لهذه
    الحالة».
  - **Returns** `{header, lines, refusal, docnumber_note: 'يُحدد عند الإدخال'}` from
    `preview(tr, user)`:
    - `connect_sender`;
    - `build_plan`;
    - `writer_125.build_rows(plan, docnumber=0)`;
    - `refusal = recheck(...)`.
  - **Values:** dates, Decimals and markers become strings.
  - **Cost:** without `profile.can_see_cost`, the keys `transprice`, `itemsaleprice_tax` and every header
    key starting with `docvalue` are `None`.
  - **Unreachable:** `SenderUnreachable` → 503 «تعذّر الاتصال بخادم الفرع المصدر — أعد المحاولة».
  - **Reads only:** it never calls `_run_sets` or `batch_sql`.
- **`POST …/retry-write/`:**
  - **Permission:** the pack rule, else 403 «التجهيز للفرع المصدر أو الإدارة فقط».
  - Calls `write_transfer`.
  - **Returns** the detail serializer plus `write: {kind, docnumber, detail}`. `blocked` → 400 with
    `detail`; any other kind → 200.
- **`POST …/resolve-write/`**, body `{action: 'manual' | 'cancel', reason: str}`:
  - **Validation:** `reason` is at least 5 characters after strip.
  - **Permission:** `approval.approver_refusal(request.user, tr)` non-None → 403 with that text.
  - **Allowed when:** `write_failed`, or stale `writing`, or (`packed`, `vehicle == 'direct'` and the
    switch off). Otherwise → 400 «لا يمكن تنفيذ هذا الإجراء في حالته الحالية».
  - **Lookup first:** `writer.adopt_or_none(tr, profile, request)`.
    - An outcome → 200 with «الإذن موجود بالفعل — رقم {n}» and `write.kind 'adopted'`.
    - `SenderUnreachable` → 503 with the unreachable text, nothing changed.
    - `None` → `transitions.transition`:
      - **manual:** `vehicle='manual'`, `status='packed'`, `write_error=''`, audit
        `transfer_write_to_manual`, note = reason.
      - **cancel:** `status='cancelled'`, audit `transfer_cancelled`, note = reason.
    - Chatter after the save.

- [ ] **Step 1: Write the failing tests:**
  - `test_preview_returns_rows`: the header has `vf2 == 'TR<pk>'` and the lines count equals the packed
    lots.
  - `test_preview_hides_cost_and_never_writes`:
    - a receiving-branch user with `can_see_cost=False`;
    - `transprice` is None and the header `docvalue*` keys are None;
    - `writer_125._run_sets` is patched to raise if called.
  - `test_preview_unreachable_503`.
  - `test_preview_wrong_status_400`.
  - `test_retry_write_permission_403`.
  - `test_retry_write_runs`: patched `write_transfer` → 200.
  - `test_resolve_manual_after_lookup`: `adopt_or_none → None`. The transfer ends with `vehicle 'manual'`,
    status `packed`, `can_send_to_erp True`, and audit `transfer_write_to_manual` whose note is the
    reason.
  - `test_resolve_found_adopts`: `adopt_or_none` returns adopted 26188 → status `sent_to_erp`.
  - `test_resolve_unreachable_changes_nothing`: 503, status unchanged, no audit.
  - `test_resolve_cancel`: status `cancelled`, `transfer_cancelled` audit with the reason.
  - `test_resolve_non_approver_403`.
  - `test_resolve_short_reason_400`.
- [ ] **Step 2: Run** the module. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the module, then the security sweeps that walk routes, serially and never
  `--parallel`. Find them with a scoped Grep for `MODULE_BY_PREFIX` / `role_overblocks` under
  `apps/tests/security`. Expected: PASS. The new routes sit under the existing transfers prefix. If the
  role sweep lists them, add expected lines with a written reason.
- [ ] **Step 5: Commit** `feat(transfers): 125 preview, retry-write, resolve-write endpoints (S2)`.

### Task 6: Screens and help

**Files:**
- Modify: `frontend/src/api/client.js` (`transfersApi.preview125`, `retryWrite`, `resolveWrite`).
- Modify: `frontend/src/components/transfers/PreparePanel.jsx`: approve offers «يدوي» / «مباشر في سوفتك».
  «مباشر» is shown only when `tr.direct_available`; otherwise a small grey note shows `tr.direct_refusal`.
- Modify: `frontend/src/components/transfers/PackPanel.jsx`:
  - a collapsible «معاينة إذن الصرف» panel (fetched on open; cost cells show «—» when null);
  - after pack, show `write.detail`, in green for written/adopted, amber for unclear, red for failed or
    refused.
- Modify: `frontend/src/pages/TransfersPage.jsx`: the existing status filter lists «جارٍ الإدخال في سوفتك» and
  «تعذّر الإدخال — يحتاج شخصاً», so stuck transfers can be found. Ruling: no «يحتاج إجراء» filter exists, so
  the status filter stands in for the spec's §7 call 12.
- Modify: `frontend/src/pages/TransferDetailPage.jsx`:
  - for `writing` / `write_failed`: show `write_error`;
  - «تحقق وأعد المحاولة» when `can_retry_write`;
  - «حوّل إلى إدخال يدوي» / «إلغاء» with an inline reason field (no modal) when `can_resolve_write`;
  - the preview panel too.
- Modify: `apps/help/content/transfers.py`, in AR and EN:
  - in the summary, replace «هذا النظام لا يحرّك المخزون بنفسه — الحركة الفعلية تتم في SOFTECH.» with
    text saying the direct vehicle writes the 125 in SOFTECH itself, and the manual vehicle is typed by a
    person;
  - add the direct vehicle, the preview, what «تم التجهيز» does for direct, the `writing` /
    `write_failed` descriptions, retry, «حوّل إلى إدخال يدوي», and why cancel is refused while
    `writing`;
  - bump `updated` to `'2026-12-05'`.
- Test: `apps.tests.test_help` (existing).

- [ ] **Step 1: Implement** the screens. Keep them calm: no modal, no new page, at most one extra click
  (the preview toggle).
- [ ] **Step 2: Run** `npm --prefix frontend run lint` and `npm --prefix frontend run build`. Expected: no
  new errors, build OK.
- [ ] **Step 3: Run** `python manage.py test apps.tests.test_help --keepdb --noinput`. Expected: PASS.
- [ ] **Step 4: Commit** `feat(transfers): S2 screens — direct choice, 125 preview, retry/resolve + help`.
