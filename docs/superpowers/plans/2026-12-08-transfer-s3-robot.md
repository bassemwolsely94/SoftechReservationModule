# Branch transfers S3 (the robot route for doc 125) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A transfer approved «بالروبوت» gets its doc 125 typed into the SOFTECH screen by the screen
robot on a branch PC, under the SOFTECH login of the person at the sending branch who pressed
«تشغيل الروبوت», read back from SOFTECH, and settled on the transfer — never twice, every stuck state
with an exit, real saving locked behind switches that stay OFF.

**Architecture:**
- `apps/rpa` learns two things: a device may belong to a **branch** (no person behind it), and a job may
  belong to a **transfer**. A branch device only receives a transfer document a named operator asked for
  in the last 10 minutes. Real saving gets its unlock path (save keys on drafts, key modifiers, a per-screen
  live switch with its preconditions).
- A new module `apps/transfers/robot.py` owns every transfer-side rule of the robot route: the gate
  (`robot_refusal`), creating the job at pack, the run request, the stock re-check before hand-out, the one
  function that copies a robot result onto the transfer (`settle`), and the exits.
- `apps/rpa/dispatch.py` calls `robot.py` (lazy imports) at the claim, the report and the lease sweep.
  `/rpa` shows transfer jobs but never resolves them. React adds one `RobotPanel` on the transfer page.

**Tech Stack:** Django, DRF, PostgreSQL, Sybase ASE 12.5.2 via jConnect (`config/sybase.py`, read only on
this route), React/Vite, the Windows agent `rpa_agent/` (pywinauto).

**Spec:** `docs/superpowers/specs/2026-12-08-transfer-s3-robot-design.md` (owner approved 2026-12-08).
Robot design: `docs/superpowers/specs/2026-11-16-softech-screen-rpa-design.md`.
S2 plan (conventions): `docs/superpowers/plans/2026-12-05-transfer-s2-direct-writer.md`.

## Global Constraints

- **No SQL write.** This route writes SOFTECH only through the screen (the agent's keystrokes). Our code
  only reads SOFTECH (`config/sybase.py`, live server, never a mirror). No new write site in
  `softech_write_manifest.py`; the robot's existing entry gets new text (Task 5).
- **Switches** (all existing, all OFF by default, writer instance only): `RPA_SOFTECH_ENTRY_ENABLED`
  (`writer_allowed`), `RpaScreen('issue_125').enabled`, `RpaScreen('issue_125').live`, the agent config
  `"allow_live": true`. Nothing in this plan turns any of them on.
- **Never two 125s** (spec §6.5): one non-cancelled job per transfer (DB constraint); one document per job;
  SOFTECH is looked up (reference, then fingerprint for every operator who ran it) before every hand-out
  and before every exit that could re-queue; a lease that runs out goes to a person, never to the queue;
  `writer.write_transfer` refuses a transfer whose vehicle is not `direct`; the robot refuses one whose
  vehicle is not `robot`; the vehicle changes only to `manual`.
- **Lock order:** the `RpaDocument` row first, then the `TransferRequest` row. No path holds the transfer
  lock and then asks for an existing document's lock. (Pack holds the transfer lock and only *inserts* the
  new job/document — allowed.)
- **Values:** `RUN_REQUEST_MINUTES = 10` (in `apps/rpa/dispatch.py`, imported by `robot.py`);
  screen key `'issue_125'`; job `source_kind='reshuffle'`, `source_ref='TR<pk>'`; reference = the
  document's existing `RPA-<id>`; `write_key` of the transfer = that reference from the first claim.
- **Statuses:** no new transfer status or field. Transfer states used: `packed`, `writing`,
  `write_failed`, `approved` (stock refusal), `sent_to_erp`, `cancelled`; vehicle `robot` / `manual`.
- **Exact Arabic texts** (new; existing texts are reused verbatim from the code):
  - gate: «إدخال الروبوت غير مفعّل» · «شاشة إذن الصرف غير مفعّلة للروبوت» ·
    «لا توجد وصفة معتمدة لإذن الصرف بمفاتيح الحفظ والمرجع» · «الروبوت غير متاح من المركز الرئيسي» ·
    «الفرع 110 مغلق — لا تحويل منه أو إليه» · «لا يوجد جهاز روبوت مسجّل لهذا الفرع» ·
    «أصناف بالشريط — غير متاحة بالروبوت بعد، استخدم الإدخال اليدوي»
  - run request: «ليس لديك كود مستخدم في سوفتك — لا يمكنك تشغيل الروبوت» ·
    «اختر جهاز الروبوت» · «الروبوت لا ينتظر تشغيلاً لهذا الطلب»
  - panel: «بانتظار الروبوت» · «طُلب التشغيل — افتح شاشة إذن الصرف في سوفتك على جهاز {label} وسجّل باسمك» ·
    «الروبوت يكتب الآن» · «تشغيل الروبوت» · «تحقق وأعد المحاولة» · «حوّل إلى إدخال يدوي» · «إلغاء» ·
    «تحقق مرة أخرى» · «اعتمد إذن سوفتك كما هو»
  - mismatch refusal: «يوجد إذن في سوفتك برقم {n} — صحّحه في سوفتك ثم تحقق، أو اعتمده كما هو»
  - checklist: «أنت مسجّل في سوفتك باسم: {name} (كود {usercode})» · «تحويل رقم {request_number}»
  - /rpa: «يُدار من شاشة التحويل»
- **Audit:** every state change is audited (`AuditLog.log`; inside an atomic block a `None` return raises,
  I9 rule). New actions: `transfer_robot_queued`, `transfer_robot_requested`, `transfer_robot_accepted`.
  Claim / success / failure reuse `transfer_write_claimed`, `transfer_125_written`,
  `transfer_125_write_failed` with a note containing «بالروبوت»; the stock refusal reuses
  `transfer_125_write_refused`. Audit rows of a branch device name the **operator**.
- **Permissions (server side):** run and retry = `approval.may_pack(profile, tr)`; manual, cancel and
  accept = `approval.approver_refusal(user, tr)` is empty. Each re-checked on the locked row.
  `run-robot/` gets the same access as `pack/` (default POST mapping in the view matrix and in
  `core/middleware/module_access.py` — no new map line), proven by an enforce-mode test.
- **Migrations:** `rpa 0007_s3_branch_devices_and_transfer_jobs`, `audit 0060_transfer_s3_robot_actions`
  (check the latest numbers on `origin/main` before generating; renumber if main moved). Every new NOT NULL
  column has a `db_default`. No change to a SOFTECH sync table.
- **Help:** AR + EN, `updated` bumped: `apps/help/content/transfers.py`, `apps/help/content/rpa.py`.
- **Tests:** one module at a time, `python manage.py test apps.tests.<module> --keepdb --noinput`, never
  `--parallel`; none 01:45–03:00 Cairo (the PC clock is Cairo time). SOFTECH is never contacted: patch
  `apps.rpa.verifier.find_issue_document` / `sybase.get_branch_connection` / `writer.connect_sender` /
  `writer.recheck`. Access changes are also tested under `@override_settings(RBAC_ENFORCEMENT='enforce')`
  (tests default RBAC off). Frontend: `npx vitest run <file>` and `npm run build` in `frontend/`.
- **Commits** end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Planner rulings (listed to the owner with the plan)

- **P1 Branch PC login.** A branch device signs in with its token alone; the request has no person
  (`request.user` anonymous, `request.auth` = the device), as the attendance agent does. The agent
  endpoints accept it because it can only ever receive documents a named operator asked for (the operator
  passed `may_pack` and has a SOFTECH code); it may touch only documents it claimed. The supplier-portal
  agent endpoints stay closed to it. Cost if wrong: a stolen branch token could take a requested document
  in its 10 minutes — the same exposure as a stolen personal token today.
- **P2 Which SOFTECH user is expected.** A document found by our reference must carry the SOFTECH user of
  the operator of the **latest** run (the run that typed it); one found by fingerprint was searched under a
  run operator's user, so it matches by construction. Anything else is the D11 mismatch.
- **P3 Operator re-checked at the claim.** At hand-out the operator must still be active, still pass
  `may_pack`, still have a SOFTECH code; otherwise the run request is dropped, nothing is handed out and
  the device's `last_claim_error` says why.
- **P4 `settle` start states.** The spec lists `writing` (and `write_failed` for a resolve). A document can
  also end before any claim (recipe gone, already in SOFTECH), while the transfer is still `packed`, so
  `settle` also moves from `packed`: posted → `sent_to_erp` from `packed`/`writing`/`write_failed`;
  needs_person → `write_failed` from `packed`/`writing`; approved again → `packed` from `write_failed`.
  Without this such a transfer would be stuck with no exit.
- **P5 «تحقق مرة أخرى» when the mismatching document was deleted in SOFTECH** → treated as «nothing in
  SOFTECH»: the document is queued again and the transfer waits for a new run request (one recheck rule).
- **P6 Robot exits reuse the S2 endpoints:** `retry-write/` (may_pack: check and re-queue),
  `resolve-write/` with `action` `manual` | `cancel` | `accept` (approver), `cancel-packed/` (waiting
  robot: cancels the job too). The only new endpoint is `run-robot/`.
- **P7 Turning a screen off turns `live` off** too; approving a new recipe version turns `live` off.

## Review Focus

1. **Shared PC, wrong login.** Person B presses «تشغيل الروبوت» while person A is still logged into
   SOFTECH on that PC; the robot saves under A. Expected: never «تم الإرسال» silently — the transfer shows
   the mismatch with the SOFTECH number and «مستخدم SOFTECH لا يطابق»; manual/cancel refused; accept needs
   an approver and a reason. Test: `test_saved_under_other_user_is_mismatch` (Task 4),
   `test_mismatch_refuses_manual_and_cancel` (Task 5).
2. **The robot program dies after saving, before it reports.** Expected: the lease sweep sends the
   document to a person (`write_failed`); «تحقق وأعد المحاولة» finds the saved 125 by reference and moves
   the transfer to `sent_to_erp` without typing again. Tests: `test_sweep_settles_transfer_failed`
   (Task 4), `test_retry_finds_saved_document_no_requeue` (Task 5).
3. **Saved under an earlier operator, reference never typed.** Run 1 by A saved without the reference and
   crashed; B requests run 2. Expected: the claim's fingerprint lookup under A finds it, nothing is handed
   out, the transfer is `sent_to_erp`. Test: `test_claim_fingerprint_finds_earlier_operator` (Task 4).
4. **Two presses / the approver acting while the robot is asked.** A run request is pending and the
   approver switches to manual at the same moment the device claims. Expected: exactly one wins (document
   lock first); if manual wins the device gets nothing; if the claim wins manual is refused (D9).
   Tests: `test_manual_while_waiting_cancels_job`, `test_manual_refused_while_running` (Task 5),
   `test_claim_refused_when_transfer_left_robot` (Task 4).
5. **Stock sold between pack and run.** Expected: nothing handed out, job + document cancelled, transfer
   back to «معتمد» with «الرصيد تغيّر: «…» — أعد التجهيز», re-pack creates a fresh job (the constraint
   allows it). Test: `test_claim_stock_short_reverts_and_repack_requeues` (Task 4).

---

### Task 1: Branch devices, transfer jobs (data model) and the branch PC's login

**Files:**
- Modify: `apps/rpa/models.py` (RpaDevice, RpaJob, RpaDocument, RpaRun)
- Create: `apps/rpa/migrations/0007_s3_branch_devices_and_transfer_jobs.py` (generated)
- Modify: `apps/audit/models.py` (3 action choices) + generated `apps/audit/migrations/0060_transfer_s3_robot_actions.py`
- Modify: `apps/rpa/auth.py`, `apps/rpa/agent_views.py`, `apps/rpa/views.py` (devices list/create/revoke), `apps/rpa/serializers.py` (device fields)
- Test: `apps/tests/test_rpa_branch_device.py` (new)

**Interfaces:**
- Produces:
  - `RpaDevice.staff` nullable; `RpaDevice.branch = FK('branches.Branch', null=True, blank=True, on_delete=PROTECT, related_name='rpa_devices')`; `CheckConstraint` name `rpa_device_staff_xor_branch` = exactly one of `staff` / `branch` set; property `RpaDevice.is_branch_device -> bool`.
  - `RpaJob.transfer = FK('transfers.TransferRequest', null=True, blank=True, on_delete=PROTECT, related_name='rpa_jobs')`; `UniqueConstraint(fields=['transfer'], condition=Q(transfer__isnull=False) & ~Q(status='cancelled'), name='rpa_job_one_live_per_transfer')`.
  - `RpaDocument.operator = FK(StaffProfile, null, PROTECT, related_name='rpa_operated_documents')`, `RpaDocument.run_device = FK(RpaDevice, null, PROTECT, related_name='requested_documents')`, `RpaDocument.run_requested_at = DateTimeField(null)`.
  - `RpaRun.operator = FK(StaffProfile, null, PROTECT, related_name='rpa_runs_operated')`.
  - Audit choices `transfer_robot_queued`, `transfer_robot_requested`, `transfer_robot_accepted`.
  - `auth.issue_branch_device(*, branch, label, created_by) -> (RpaDevice, secret)` — audit `rpa_device_issued` with `new_data={'label', 'branch_id'}`.
  - `auth.RpaDeviceAuthentication.authenticate`: personal device → `(staff.user, device)` as today; branch device → `(AnonymousUser(), device)` when the device's branch `is_active`, else `AuthenticationFailed`.
  - `auth.RpaAgentAccess(BasePermission)`: request.auth is an `RpaDevice`; personal device → the user is authenticated and holds rpa `create` (reuse `matrix_permission('rpa', post=('create',))`); branch device → allowed. `AgentView.permission_classes = [RpaAgentAccess]`.
  - `apps/rpa/dispatch.actor(doc, device) -> StaffProfile | None` = `device.staff` for a personal device, `doc.operator` for a branch device. Used for every `user=` in claim/heartbeat/report audits (replace each `device.staff`).

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_rpa_branch_device.py`:
  - `test_device_needs_exactly_one_owner` — creating an RpaDevice with both `staff` and `branch`, or neither, raises `IntegrityError`.
  - `test_one_live_job_per_transfer` — a second non-cancelled RpaJob for the same transfer raises `IntegrityError`; after cancelling the first, a second is accepted; jobs with `transfer=None` are unconstrained.
  - `test_branch_device_authenticates_without_person` — GET-less POST `/api/rpa/agent/claim/` with a branch device's header: `request.user` is anonymous, response 204 (nothing waiting), `last_seen_at` set.
  - `test_branch_device_of_inactive_branch_refused` — 401.
  - `test_branch_device_cannot_use_portal_agent` — POST to an `/api/rpa/agent/portal/...` endpoint with a branch device header → 401 or 403, never 2xx.
  - `test_branch_device_touches_only_its_documents` — heartbeat/report on a document claimed by another device → 404.
  - `test_personal_device_unchanged` — personal device without rpa `create` under `@override_settings(RBAC_ENFORCEMENT='enforce')` → 403 on claim; with it → 204.
  - `test_admin_issues_branch_device` — POST `/api/rpa/devices/` `{label, branch}` as admin → 201 with the secret once; as a non-admin → 403; the list shows `branch`, `branch_name`, `kind: 'branch'`; revoke of a branch device by a non-admin → 403.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_rpa_branch_device --keepdb --noinput`. Expected: FAIL (no `branch` field).
- [ ] **Step 3: Implement** the model fields and constraints; generate `makemigrations rpa --name s3_branch_devices_and_transfer_jobs` and `makemigrations audit --name transfer_s3_robot_actions`; then auth, agent permission, `dispatch.actor`, device views/serializer (`kind` = `'branch'|'personal'`; non-admin list = own devices only, as today; `_devices_for` admin = all). Existing tests that build `RpaDevice(staff=...)` keep working.
- [ ] **Step 4: Run** the new module, then `apps.tests.test_rpa_agent_api`, `apps.tests.test_rpa_api`, `apps.tests.test_rpa_models`, `apps.tests.test_rpa_dispatch_fixes`, then `python manage.py makemigrations --check --dry-run` (expected "No changes detected"). Expected: PASS.
- [ ] **Step 5: Commit** `feat(rpa): branch robot devices and transfer jobs (S3 task 1)`.

### Task 2: Unlocking real saving — save keys on drafts, key modifiers, the live switch

**Files:**
- Modify: `apps/rpa/keyplan.py` (`to_send_keys`, `_tokens`), `apps/rpa/workflow.py` (`EDITABLE_RECIPE_FIELDS`, `_keys_problem`, new `set_screen_live`, `set_screen_enabled`, `approve_recipe`), `apps/rpa/views.py` (`screen_enable` accepts `live`)
- Check (change only if needed): `rpa_agent/driver.py` sends `^ % +` modifiers unchanged
- Test: `apps/tests/test_rpa_live_unlock.py` (new); `rpa_agent/tests/` if the agent changes

**Interfaces:**
- Produces:
  - `workflow.EDITABLE_RECIPE_FIELDS = ('cancel_keys', 'popups', 'header_checklist', 'ref_cells', 'save_keys')`.
  - Key cells accept `\{MOD+…+KEY}` with `MOD` in `CTRL`, `ALT`, `SHIFT` (case-insensitive), at least one modifier and a non-empty key. `keyplan.to_send_keys`: `\{CTRL+S}` → `^s`, `\{ALT+F4}` → `%{F4}`, `\{SHIFT+TAB}` → `+{TAB}`, `\{CTRL+SHIFT+X}` → `^+x` (single-character keys lower-case and bare; named keys braced).
  - `keyplan._tokens`: a run of modifier characters and the token after it is ONE canonical token (modifiers sorted), so `^+x` == `+^x` == `^+X`.
  - `workflow.set_screen_live(screen, profile, live: bool) -> RpaScreen` — admin only; turning on requires: `screen.enabled`; an approved recipe of the screen with non-empty `save_keys` and `ref_cells`; ≥1 `RpaRun(recipe=that recipe, mode='dry_run', outcome='dry_run_ok')` whose document is `dry_run_ok`; `profile != recipe.approved_by`. Turning off is always allowed. Audit `rpa_screen_changed` with `{live}`.
  - `set_screen_enabled(..., False)` also sets `live=False` (P7). `approve_recipe` sets `screen.live=False` when it was on (audited in the same note).
  - `screen_enable` view body: `{enabled?: bool, live?: bool}`; a refused precondition → 400 with the Arabic reason.

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_rpa_live_unlock.py`:
  - `test_save_keys_editable_on_draft_only` — `edit_recipe(draft, admin, {'save_keys': '\\{CTRL+S}'})` saves; on an approved recipe → refused as today.
  - `test_modifier_keys_convert` — the four conversions above, exactly.
  - `test_unknown_modifier_refused` — `\{WIN+R}`, `\{CTRL+}` and `\{CTRL+FOO+S}` give a `recipe_problems` entry.
  - `test_dry_run_guard_sees_modified_save_key` — save `\{CTRL+S}`, cancel keys containing `\{CTRL+S}` → `build_keyplan(mode='dry_run')` raises `ValueError`; cancel `\{CTRL+SHIFT+S}` → plan builds.
  - `test_live_switch_preconditions` — each missing precondition refuses with a reason (not enabled; no approved recipe; no save keys; no ref cells; no dry_run_ok on this version — a dry_run_ok on an older version does not count; admin == recipe approver); all met → `live=True`, audited.
  - `test_new_recipe_version_turns_live_off` and `test_disable_turns_live_off`.
  - `test_live_plan_needs_master_switch` — with `live=True` but `RPA_SOFTECH_ENTRY_ENABLED` off, `build_keyplan(mode='live')` raises `PermissionError` (existing rule, pinned).
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_rpa_live_unlock --keepdb --noinput`. Expected: FAIL.
- [ ] **Step 3: Implement.** Check `rpa_agent/driver.py`: it must pass `^`, `%`, `+` through to pywinauto as modifiers (not escape them); add a unit test in `rpa_agent/tests/` only if it needed a change.
- [ ] **Step 4: Run** the new module, `apps.tests.test_rpa_keyplan`, `apps.tests.test_rpa_workflow`, `apps.tests.test_rpa_api`, and `python -m pytest rpa_agent/tests -q` (or the agent's existing test command). Expected: PASS.
- [ ] **Step 5: Commit** `feat(rpa): save keys with modifiers and the per-screen live switch (S3 task 2)`.

### Task 3: The robot gate, the job at pack, and route separation

**Files:**
- Create: `apps/transfers/robot.py`
- Modify: `apps/transfers/views.py` (approve, pack), `apps/transfers/writer.py` (`write_transfer` refuses non-direct), `apps/transfers/serializers.py` (`robot_available`, `robot_refusal`; detail serializer only), `apps/transfers/views.py` `send_to_erp` (robot follows the direct rule)
- Test: `apps/tests/test_transfer_s3_gate.py` (new)

**Interfaces:**
- Consumes: Task 1 fields; `apps.rpa.verifier.branch_lookup_problem`, `apps.rpa.workflow.CLOSED_BRANCH_CODE`, `apps.branches.models.hq_code` / `HQNotConfigured`, `writer.write_key`.
- Produces (`apps/transfers/robot.py`):
  - `SCREEN_KEY = 'issue_125'`.
  - `robot_refusal(tr) -> str` — '' or the first reason, in spec §6.2 order (texts in Global Constraints). Strip check: any `TransferLot` of the transfer with `unit == 'strip'` and `packed_qty > 0` (before packing: any strip lot).
  - `branch_devices(branch_id) -> QuerySet[RpaDevice]` — active (`revoked_at` null) branch devices of that branch, ordered by label.
  - `live_job(tr) -> RpaJob | None` and `live_document(tr) -> RpaDocument | None` — the non-cancelled job / its document.
  - `queue_job(tr, profile, request=None) -> RpaJob | None` — called inside pack's atomic block with the transfer locked. Gate '' → create job (fields per spec §6.3; `approved_at` = pack time; `approved_by` = `tr.reviewed_by`; recipe = the screen's approved recipe), one `RpaDocument(status='approved', seq=1)`, `RpaLine`s = one per (item code, expiry) of lots with `packed_qty > 0`, quantities summed in packs; audit `transfer_robot_queued`; `tr.write_error = ''`. Gate refused → no job, `tr.write_error = reason`, returns None.
- Approve view: `vehicle == 'robot'` → refused with `robot_refusal(tr)` when non-empty; accepted otherwise (approver needs no SOFTECH code). The «غير متاح بعد» branch goes away.
- Pack view: in the atomic block, after `tr.status = 'packed'` and only when `tr.vehicle == 'robot'`, call `robot.queue_job` and add `'write_error'` to the saved fields.
- `writer.write_transfer(tr, …)`: a transfer whose vehicle is not `direct` → `WriteOutcome('blocked', None, MSG_NOT_WRITABLE, tr)` before any connection.

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_transfer_s3_gate.py`:
  - `test_gate_reasons_in_order` — one test per reason (switch off; screen disabled; not live; no approved recipe / no save keys / no ref cells; sender 110; sender HQ and `HQNotConfigured`; sender without SOFTECH code; no branch device; a strip lot) asserting the exact text; all met → ''.
  - `test_approve_robot_accepted_without_approver_code` — approver with empty `softech_user_id`, gate '' → 200, vehicle `robot`.
  - `test_approve_robot_refused_with_reason` — gate refuses → 400 with the reason, status unchanged.
  - `test_pack_robot_creates_job` — job: `transfer`, `source_kind='reshuffle'`, `source_ref='TR<pk>'`, `branch`/`target_branch`, `store_code` = sender's code, `dry_run=False`, `status='approved'`, `created_by` = packer, `approved_by` = approver, `approved_at` set; one document `approved`; lines merged per (item, expiry) across batches, zero-packed lots skipped; audit `transfer_robot_queued`; transfer stays `packed`.
  - `test_pack_robot_gate_refused_still_packs` — device revoked between approve and pack → 200, `packed`, no job, `write_error` = the reason.
  - `test_write_transfer_refuses_robot_vehicle` — `writer.write_transfer` on packed+robot → kind `blocked`, `connect_sender` never called.
  - `test_send_to_erp_refused_for_robot` — the manual «تم الإرسال» on packed+robot is refused the same way as on packed+direct (if packed+direct is not refused today, refuse both and say so in the report).
  - `test_detail_flags` — detail serializer `robot_available` / `robot_refusal`; the list serializer carries neither.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_s3_gate --keepdb --noinput`. Expected: FAIL.
- [ ] **Step 3: Implement** `robot.py` (lazy imports of `apps.rpa` inside functions, as `writer.py` does), the view and writer changes.
- [ ] **Step 4: Run** the new module, `apps.tests.test_transfer_s2_views`, `apps.tests.test_transfer_s2_writer`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): robot gate and job at pack (S3 task 3)`.

### Task 4: Run request, the claim for a transfer document, and settle

**Files:**
- Modify: `apps/transfers/robot.py`, `apps/transfers/views.py` (new `run_robot` action), `apps/transfers/writer.py` (extract `mark_sent`)
- Modify: `apps/rpa/dispatch.py` (`_candidates`, `_claim_loop`, `report_run`, `sweep_expired_leases`, `_record_found` callers), `apps/rpa/agent_views.py` (`ClaimView` network rule), `apps/rpa/verifier.py` (operator usercodes), `apps/rpa/keyplan.py` (`_checklist`)
- Test: `apps/tests/test_transfer_s3_run.py` (new)

**Interfaces:**
- Consumes: Task 1 (`dispatch.actor`, fields), Task 3 (`robot.live_document`, `branch_devices`), `writer.recheck(conn, tr)`, `writer.connect_sender(tr)`, `writer.SenderUnreachable`, `writer.REFUSE_SHORT`, `transitions.transition`, `apps.access.network.request_network`.
- Produces:
  - `dispatch.RUN_REQUEST_MINUTES = 10`.
  - `verifier.expected_usercodes(document) -> list[str]` — non-transfer job: `[usercode(job.created_by)]` (unchanged behaviour); transfer job: `document.operator` then each earlier `RpaRun.operator` of the document, newest first, de-duplicated, empty codes dropped. `find_issue_document` runs the fingerprint search for each of them. `verify_issue_document`: found by `reference` → usercode must equal the usercode of the latest run's operator (P2; for a non-transfer job, the creator as today); found by `fingerprint` → must be in the list.
  - `writer.mark_sent(t, docnumber, profile, now) -> (fields, before, after)` — the `written` apply of `writer._settle`, extracted; `_settle` uses it.
  - `robot.request_run(tr, profile, request, device_id=None) -> RpaDocument` — raises `robot.RobotRefused(detail, status_code)`. Rules: spec §6.4 «Run request». Locks the document first, then the transfer; sets `operator`, `run_device`, `run_requested_at`; audit `transfer_robot_requested`; a second press replaces the first while the document is `approved`.
  - `POST /api/transfers/{id}/run-robot/ {device?}` → 200 with the detail serializer; refusals 400/403 with `detail`.
  - `robot.operator_problem(doc) -> str` (P3), `robot.stock_problem(doc) -> str` (uses `connect_sender` + `recheck`; raises `SenderUnreachable`), `robot.refuse_short(doc, reason)` (document + job cancelled, transfer `packed → approved`, `write_error` = reason, audit `transfer_125_write_refused`), `robot.claim_transfer(doc, operator) -> bool` (transition `packed → writing` for packed+robot only; `write_key` = `doc.reference`; `write_error=''`; audit `transfer_write_claimed`, note «بالروبوت»).
  - `robot.settle(document, *, profile=None, request=None) -> None` — the one copier (spec §6.4 «Report and settle», start states per P4). posted → `writer.mark_sent` + `writer._after_save(tr, 'written', …)` for chatter/alerts/notification; needs_person → `write_failed` with a plain Arabic reason (the document's `needs_person_reason`); approved → `packed`. Any other state: no change + `logger.warning`. A non-transfer document: no-op.
  - Dispatch changes:
    - `_candidates(device)`: personal → today's filter + `job__transfer__isnull=True`; branch → `job__transfer__isnull=False, run_device=device, run_requested_at__gte=now - RUN_REQUEST_MINUTES`.
    - In `_claim_loop`, for a transfer document, in this order: `operator_problem` (clear `run_requested_at`, set claim error, continue) → existing branch-lookup / `find_issue_document` (found → `_record_found` then `settle`) → recipe check (needs_person then `settle`) → `stock_problem` (unreachable → `_UNREACHABLE`; short → `refuse_short`, continue) → key plan (mode `live`; failures → needs_person then `settle`) → `claim_transfer` (False → document + job cancelled, continue) → claim as today with `RpaRun.operator = doc.operator`. All `user=` use `actor(doc, device)`.
    - `report_run` and `sweep_expired_leases` call `settle(doc)` after a transfer document's status changed (same transaction, document locked first).
  - `ClaimView`: for a branch device, when its branch has ≥1 active `TrustedNetwork(kind='branch_lan')`, the request's `request_network(request).site.branch_id` must equal the device's branch, else `_set_claim_error(device, 'هذا الجهاز يعمل فقط من شبكة فرعه')` and 204. No network on file → allowed + `logger.warning` (no phone/secret in the log).
  - `keyplan._checklist(job, recipe, document)` adds, for a transfer document, «تحويل رقم {request_number}» and «أنت مسجّل في سوفتك باسم: {operator.full_name} (كود {usercode})».

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_transfer_s3_run.py` (SOFTECH patched):
  - `test_run_request_rules` — may_pack with code → 200, fields set, audited; no SOFTECH code → 400 with the text; cannot pack → 403; two devices and none named → «اختر جهاز الروبوت»; a device of another branch → 400; document `in_progress` or `needs_person` → «الروبوت لا ينتظر تشغيلاً لهذا الطلب»; second press replaces the operator.
  - `test_run_robot_enforce_mode_like_pack` — under `RBAC_ENFORCEMENT='enforce'` a role that may POST `pack/` may POST `run-robot/`, a view-only role gets 403 from the middleware.
  - `test_branch_device_gets_only_requested_document` — no request / stale (11 min) request / request for another device → 204; fresh request → claim with `checklist` containing both new lines; a personal device never receives a transfer document; a branch device never receives an Excel job.
  - `test_claim_moves_transfer_to_writing` — transfer `writing`, `write_key == doc.reference`, run `operator` set, audits by the operator.
  - `test_claim_refused_when_transfer_left_robot` — transfer switched to manual after the request → nothing handed out, document cancelled.
  - `test_operator_lost_rights_at_claim` — operator deactivated → 204, request cleared, `last_claim_error` set.
  - `test_claim_stock_short_reverts_and_repack_requeues` — Review Focus 5.
  - `test_claim_softech_unreachable_hands_out_nothing` — `connect_sender` raises → 204, transfer still `packed`, claim error = `SOFTECH_DOWN`.
  - `test_claim_already_in_softech_settles_sent` — reference found and matching before typing → transfer `sent_to_erp` from `packed`, `erp_reference` = docnumber.
  - `test_claim_fingerprint_finds_earlier_operator` — Review Focus 3.
  - `test_report_saved_settles_sent` — report `saved` (live) + found matching → `sent_to_erp`, `erp_match_status='pending'`, chatter written.
  - `test_saved_under_other_user_is_mismatch` — Review Focus 1: found by reference with another usercode → document `needs_person`, `softech_docnumber` set, transfer `write_failed`.
  - `test_report_error_settles_failed` and `test_sweep_settles_transfer_failed` — `write_failed` with the reason.
  - `test_network_rule` — branch has a `branch_lan` network: claim from another site → 204 + claim error; from its own → claim; no network on file → claim + warning logged.
  - `test_excel_jobs_unchanged` — an Excel job on a personal device claims, reports and verifies exactly as before (expected usercode = creator).
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_s3_run --keepdb --noinput`. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep every transfer rule in `robot.py`; `dispatch.py` only calls it for documents whose `job.transfer_id` is set.
- [ ] **Step 4: Run** the new module, then each of `apps.tests.test_rpa_dispatch_fixes`, `test_rpa_agent_api`, `test_rpa_verifier`, `test_rpa_e2e`, `test_rpa_keyplan`, `test_transfer_s2_writer`, `test_transfer_s3_gate`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): robot run request, claim and settle (S3 task 4)`.

### Task 5: Exits, the robot block on the transfer, /rpa guards, access and manifest

**Files:**
- Modify: `apps/transfers/robot.py` (exits, `retry_case`, `resolve_case`, `state`), `apps/transfers/writer.py` (`resolve_case` / `retry_case` delegate first), `apps/transfers/views.py` (`retry_write`, `resolve_write`, `cancel_packed` branch to robot), `apps/transfers/serializers.py` (`can_run_robot`, `robot`; flags delegate)
- Modify: `apps/rpa/dispatch.py` `resolve_document`, `apps/rpa/workflow.py` `approve_job` / `cancel_job` (refuse transfer jobs: «يُدار من شاشة التحويل»), `apps/rpa/serializers.py` (job/document: `transfer_id`, `transfer_number`)
- Modify: `apps/tests/security/softech_write_manifest.py` (robot entry text: trigger «POST /api/transfers/{id}/run-robot/ then the branch agent's claim», idempotency = spec §6.5); `apps/tests/security/baselines/*` only with written reasons
- Test: `apps/tests/test_transfer_s3_exits.py` (new); perf `apps/tests/perf/test_budget_transfers.py` (unchanged, must pass)

**Interfaces:**
- Consumes: Task 4 (`settle`, `expected_usercodes`, `refuse`/cancel helpers), S2 view helpers `_detail_with_write`, `_system_log`, `transition`.
- Produces:
  - `robot.CASE_WAITING = 'robot_waiting'`, `CASE_NO_JOB = 'robot_no_job'`, `CASE_FAILED = 'robot_failed'`, `CASE_MISMATCH = 'robot_mismatch'`; `robot.resolve_case(t) -> str` (one of them or ''; `robot_running` gives '' — D9); `robot.retry_case(t) -> bool` (failed or mismatch); `writer.resolve_case` / `writer.retry_case` return `robot.*` first when `t.vehicle == 'robot'`.
  - `robot.recheck(tr, profile, request) -> dict` (retry / «تحقق مرة أخرى»): SOFTECH lookup → found+ok → document posted + `settle` → `sent_to_erp`; found+not ok → `_record_found` (mismatch, stays `write_failed`); not found → document `approved` again (`claimed_by`, `lease_until`, `run_requested_at` cleared, `needs_person_reason=''`, `softech_docnumber`/`verify_result` cleared) + `settle` → `packed` (P5). Unreachable → raises `writer.SenderUnreachable` → view 503.
  - `robot.leave(tr, profile, request, act, reason) -> dict` (`act` in `manual`/`cancel`): waiting / no-job → no lookup; failed → lookup first (found → handled as `recheck`, the action is not taken, the response says what was found); mismatch → refused with the mismatch text. Otherwise document + job cancelled (document lock first) and the transfer → `packed` + `manual` (`write_error=''`) or `cancelled`; audits `transfer_write_to_manual` / `transfer_cancelled`; `rpa_job_cancelled`.
  - `robot.accept(tr, profile, request, reason) -> dict` — approver, reason ≥ 5 chars, mismatch case only; SOFTECH read again, the document must still be found **by reference**; document `posted` (docnumber, verify_result kept), `settle` → `sent_to_erp`; audit `transfer_robot_accepted` with the problems.
  - `resolve-write/` `action` ∈ `manual|cancel|accept` (`accept` only for robot transfers); `cancel-packed/` on packed+robot → `robot.leave(..., 'cancel', ...)`; `retry-write/` on a robot transfer → `robot.recheck`.
  - `robot.state(tr) -> dict` = `{state, operator_name, device_label, requested_until, softech_docnumber, problems, devices}` (spec §6.6; `devices` only when the viewer `may_pack`); detail serializer field `robot` (None when vehicle ≠ robot) and `can_run_robot` (may_pack + waiting + operator code on file). Two queries at most for the block; the list serializer does not carry it.

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_transfer_s3_exits.py` (SOFTECH patched):
  - `test_manual_while_waiting_cancels_job` and `test_cancel_packed_while_waiting_cancels_job` — no lookup, job + document cancelled, transfer `packed`+`manual` / `cancelled`; a later claim gets nothing; re-pack on manual creates no job.
  - `test_manual_refused_while_running` — document `in_progress` → `resolve-write` and `cancel-packed` refused (D9); `can_resolve_write` false.
  - `test_retry_finds_saved_document_no_requeue` — Review Focus 2.
  - `test_retry_nothing_found_requeues` — transfer `packed`, document `approved`, run request cleared; state `waiting`.
  - `test_failed_manual_looks_up_first` — found → not switched, settled sent; not found → manual.
  - `test_mismatch_refuses_manual_and_cancel` — the exact mismatch text with the number.
  - `test_mismatch_recheck_after_fix` — corrected in SOFTECH → `sent_to_erp`; deleted in SOFTECH → back to waiting (P5).
  - `test_accept_mismatch` — non-approver → 403; short reason → 400; not found any more → 400; ok → `sent_to_erp`, audit `transfer_robot_accepted` with problems.
  - `test_no_job_exits` — packed+robot without job: manual / cancel allowed without lookup; retry and run refused.
  - `test_unreachable_is_503_nothing_changes` — for recheck and failed-case manual.
  - `test_rpa_screen_cannot_resolve_transfer_document` — `/api/rpa/documents/{id}/resolve/`, job approve and job cancel on a transfer job → 400 «يُدار من شاشة التحويل»; job list shows `transfer_number`.
  - `test_robot_block_states` — each row of spec §6.6's table maps to the right `state`, and `can_run_robot` / `can_retry_write` / `can_resolve_write` agree with the endpoints.
  - `test_exits_enforce_mode` — under `RBAC_ENFORCEMENT='enforce'`: `resolve-write` (accept) reachable by the approver roles exactly as S2's resolve-write.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_s3_exits --keepdb --noinput`. Expected: FAIL.
- [ ] **Step 3: Implement**, then update the manifest entry text and its test if it pins the text.
- [ ] **Step 4: Run** the new module; `apps.tests.test_transfer_s2_views`, `test_transfer_s2_writer`, `test_transfer_s3_run`, `test_rpa_workflow`, `test_rpa_api`, `apps.tests.perf.test_budget_transfers`, `apps.tests.security.test_softech_write_manifest` (or the manifest's test module); then, serially and alone, `apps.tests.security.test_role_sweep` and `apps.tests.security.test_role_sweep_log`. New baseline lines only for `run-robot` with a written reason each. Expected: PASS.
- [ ] **Step 5: Commit** `feat(transfers): robot exits, transfer robot block, /rpa guards (S3 task 5)`.

### Task 6: Screens and help

**Files:**
- Create: `frontend/src/components/transfers/RobotPanel.jsx`
- Modify: `frontend/src/components/transfers/PreparePanel.jsx` (approval route choice: robot enabled when `robot_available`, else disabled with `robot_refusal`), `frontend/src/pages/TransferDetailPage.jsx` (RobotPanel for vehicle robot; `WriteStuckPanel` / `WriteResult` stay direct-only), `frontend/src/pages/mobile/MobileTransferDetailPage.jsx` (state + reason + «الإجراءات من شاشة الكمبيوتر»), `frontend/src/pages/RpaPage.jsx` (devices: issue a branch device as admin, branch column, last claim problem; screen live switch with its refusal; save keys editable on drafts; transfer jobs link to `/transfers/<id>` with no resolve buttons), the transfers API module the existing panels use
- Modify: `apps/help/content/transfers.py`, `apps/help/content/rpa.py` (AR + EN, `updated: '2026-12-08'` or the build day)
- Test: `frontend/src/components/transfers/panels.test.jsx` (extend), `apps/tests/test_help.py`

**Interfaces:**
- Consumes: detail serializer `robot`, `robot_available`, `robot_refusal`, `can_run_robot`, `can_retry_write`, `can_resolve_write`; endpoints `run-robot/`, `retry-write/`, `resolve-write/` (`manual|cancel|accept`), `cancel-packed/`; `/api/rpa/devices/` (`branch`), `/api/rpa/screens/<key>/` (`live`).
- Produces: `RobotPanel({transfer, onChange})` — one calm panel, no modal; reason inputs inline (≥ 5 chars, as WriteStuckPanel). Texts exactly as Global Constraints; buttons shown only when the matching `can_*` flag is true (the server stays the gate).

- [ ] **Step 1: Write the failing tests** in `panels.test.jsx`: `RobotPanel` renders each `state` (`waiting` with the run button and a device select when `devices.length > 1`; `requested` with the device label and time; `running` with no buttons; `failed` with retry/manual/cancel; `mismatch` with the number, the problems, recheck/accept and no manual/cancel; `done` nothing); pressing «تشغيل الروبوت» posts `{device}`; the prepare choice shows the robot option disabled with the reason.
- [ ] **Step 2: Run** `npx vitest run src/components/transfers/panels.test.jsx` in `frontend/`. Expected: FAIL.
- [ ] **Step 3: Implement** the components and help (transfers: the robot choice, «بانتظار الروبوت», the run button, who may press it, the mismatch exit; rpa: branch devices, the live switch and its conditions, save keys with modifiers `\{CTRL+S}`).
- [ ] **Step 4: Run** the vitest file, `npx vitest run src/pages` if RpaPage has tests, `npm run build`, and `python manage.py test apps.tests.test_help --keepdb --noinput`. Expected: PASS, build clean.
- [ ] **Step 5: Commit** `feat(transfers): robot panel, /rpa branch devices and live switch, help (S3 task 6)`.
