# Branch transfers I9 (lock + audit the older transitions) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reject, revision, send to SOFTECH, complete, plain cancel and record dispatch each lock the transfer, re-check its status under the lock, save, and write an audit row. Submit gains its audit row too.

**Architecture:**
- A new helper module, `apps/transfers/transitions.py`, does lock → re-check → apply → audit in one transaction.
- Each view keeps its permission check and messages. It calls the helper, then sends the chatter line, alerts and notifications only after the helper succeeds.

**Tech Stack:** Django, DRF, PostgreSQL.

**Spec:** `docs/superpowers/specs/2026-12-04-transfer-i9-lock-audit-design.md`

## Global Constraints

- **Permissions and messages:** who may do each action is unchanged, and every existing 403 / 400 detail text is unchanged. Owner, 2026-12-04: reject and revision stay open to sending-branch staff and supervisors.
- **Out of scope:** approve, pack, save lots and cancel-packed are not touched, beyond what Task 1 shares with them.
- **Audit types:**
  - new: `transfer_revision_requested` «تحويل — طلب تعديل», `transfer_completed` «تحويل — استلام وإغلاق», `transfer_dispatched` «تحويل — تسجيل الإرسال»;
  - `transfer_cancelled` is relabelled «تحويل — إلغاء»;
  - existing and now written: `transfer_rejected`, `transfer_sent_to_erp`, `transfer_submitted`;
  - one choices-only migration, `apps/audit/migrations/0056_transfer_i9_actions.py`.
- **Refused or stale actions:** a refused (403) or stale (400) action changes no field and writes no `AuditLog`, no `TransferRequestMessage`, no phone alert and no notification.
- **After a successful save only:** chatter (`_system_log`), `phone_alert_hooks.on_transfer_status` and `_notify`.
- **Scope limits:** no SOFTECH access, and no screen or help change.
- **Test rules:** run tests one module at a time, never `--parallel`. No test runs 01:45–03:00 Cairo.
- **Commits** end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Stale view:** a transfer approved by someone else after the rejecting user's screen loaded. Expected: the reject is refused with today's 400 text, the status stays `approved`, and no audit is written. Test: `test_reject_stale_after_approve` (Task 2).
2. **Double click on record dispatch.** Expected: one dispatch and one audit row; the second call gets the existing 400. Test: `test_dispatch_twice_records_once` (Task 2).
3. **Receipt quantities with a failure in the middle.** Expected: no partial `received_quantity` and status not `completed`. Test: `test_complete_failure_leaves_nothing` (Task 2): patch the line save to raise on the 2nd line.
4. **Cancel on a packed transfer** still goes to the packed path (approver plus reason), not the plain helper. Test: `test_cancel_packed_still_needs_approver` (Task 2).
5. **Revision clears the two-person cycle** inside the lock. Expected: `preparer_ids == []` after revision, with the audit `before` holding the old ids. Test: `test_revision_clears_preparers_and_audits` (Task 2).

---

### Task 1: Transition helper + audit types

**Files:**
- Create: `apps/transfers/transitions.py`
- Modify: `apps/audit/models.py` (the action choices near line 35–44)
- Create: `apps/audit/migrations/0056_transfer_i9_actions.py`
- Test: `apps/tests/test_transfer_i9.py` (class `TransitionHelperTests`)

**Interfaces:**
- Produces:
  - `class TransitionRefused(Exception)`, with attributes `status_code: int` and `detail: str`.
  - `transition(tr, *, allowed: Callable[[TransferRequest], bool], refusal: str, action: str, profile, request, apply: Callable[[TransferRequest], tuple[list[str], dict, dict]], note: str = '') -> TransferRequest`.
    - Inside one `transaction.atomic()`: `select_for_update().get(pk=tr.pk)`.
    - If `not allowed(locked)`, raise `TransitionRefused(400, refusal)`.
    - Otherwise call `update_fields, before, after = apply(locked)`, then `locked.save(update_fields=update_fields + ['updated_at'])`, then `AuditLog.log(action, user=profile, obj=locked, old_data=before, new_data=after, note=note, request=request)`.
    - Return `locked`.
  - Anything `apply` raises propagates, and the transaction rolls back.

- [ ] **Step 1: Write the failing tests** (`TestCase`, reuse a transfer factory from `apps/tests/test_transfer_workflow.py` or `test_transfers.py`):
  - `test_transition_applies_and_audits`: a pending transfer; `apply` sets the status to `rejected` and returns `(['status'], {'status': 'pending'}, {'status': 'rejected'})`. Asserts the DB status is `rejected` and there is one `AuditLog(action='transfer_rejected')` with `old_data == {'status': 'pending'}` and `new_data == {'status': 'rejected'}`.
  - `test_transition_stale_refuses_and_writes_nothing`: the in-memory `tr.status = 'pending'`, but the DB row is updated to `approved` first, and `allowed=lambda t: t.can_reject`. Asserts `TransitionRefused` with `status_code == 400` and `detail == refusal`, the DB status stays `approved`, and there are 0 AuditLog rows.
  - `test_transition_apply_error_rolls_back`: `apply` sets the status, then raises `RuntimeError`. Asserts it propagates, the DB status is unchanged, and there are 0 AuditLog rows.
  - `test_new_audit_choices`: the action choices contain the three new keys with their exact labels, and `transfer_cancelled` has the label «تحويل — إلغاء».
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_transfer_i9 -v 2 --keepdb --noinput`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the helper and the choices. Write the migration with `makemigrations audit --name transfer_i9_actions`; it must alter choices only.
- [ ] **Step 4: Run** the module, then `python manage.py makemigrations --check --dry-run`. Expected: PASS / "No changes detected".
- [ ] **Step 5: Commit** `feat(transfers): locked transition helper + I9 audit types`.

### Task 2: Older transitions use the helper; submit audits

**Files:**
- Modify: `apps/transfers/views.py`:
  - `reject` (~518), `request_revision` (~559), `send_to_erp` (~602), `record_dispatch` (~719), `complete` (~754) and `cancel` (~798, the non-packed path only);
  - `_prepare_and_submit` (~250): add `AuditLog.log('transfer_submitted', …, old_data={'status': <old>}, new_data={'status': 'pending'})` inside its existing lock.
- Test: `apps/tests/test_transfer_i9.py` (class `OlderTransitionTests`)

**Interfaces:** Consumes `transition` and `TransitionRefused` from Task 1. A view catches `TransitionRefused` and returns `Response({'detail': e.detail}, status=e.status_code)`.

Per action: the `allowed` guard, the audit action, and the before/after keys.

| View | `allowed` | `action` | before / after keys |
|---|---|---|---|
| reject | `t.can_reject` | `transfer_rejected` | status; after also has rejection_reason |
| request_revision | `t.can_request_revision` | `transfer_revision_requested` | status, preparer_ids; after also has revision_notes |
| send_to_erp | `t.can_send_to_erp` | `transfer_sent_to_erp` | status, erp_reference |
| record_dispatch | `t.can_dispatch` | `transfer_dispatched` | dispatched_at (None → iso), delivery_person_name |
| complete | `t.status == 'sent_to_erp'` | `transfer_completed` | status; after also has `received: {item_id: qty}` |
| cancel (not packed) | `t.can_cancel and t.status != 'packed'` | `transfer_cancelled` | status |

- **Inputs and refusals:** keep each view's permission check and serializer validation before calling the helper. `refusal` = that view's existing 400 text.
- **complete:** saves the per-line `received_quantity` inside `apply`, so it runs in the same transaction.
- **request_revision:** `apply` sets `preparer_ids = []`.
- **Chatter, alerts, notifications:** the existing `_system_log` / `phone_alert_hooks.on_transfer_status` / `_notify` calls move after the helper returns. Their texts are unchanged.

- [ ] **Step 1: Write the failing tests:**
  - One success test per action: the response code is today's, the DB fields are updated, and there is exactly one AuditLog of that action with the table's keys.
    - Names: `test_reject_audits`, `test_revision_clears_preparers_and_audits`, `test_send_to_erp_audits`, `test_dispatch_audits`, `test_complete_audits_received`, `test_cancel_audits`, `test_submit_audits`.
  - `test_reject_stale_after_approve`: patch `TransferRequestViewSet.get_object` to return an instance loaded while the transfer was pending, after the DB row became `approved`. Asserts 400 with today's text «هذا الطلب لا يمكن رفضه في حالته الحالية», status `approved`, and no `transfer_rejected` AuditLog. Also no new `TransferRequestMessage`, and `_notify` was not called (patch `apps.transfers.views._notify`).
  - `test_dispatch_twice_records_once`
  - `test_complete_failure_leaves_nothing`
  - `test_cancel_packed_still_needs_approver`: a non-approver gets 403 on a packed transfer, as today.
  - `test_reject_forbidden_writes_nothing`: a user outside the supplying branch gets 403, and there is no AuditLog.
- [ ] **Step 2: Run** the module. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** this module, then serially: `apps.tests.test_transfers`, `test_transfer_workflow`, `test_transfer_approval`, `test_transfer_record`, `test_transfer_final_fixes`, `test_wave2_transfer_send`, `test_shortage_transfers`, and the phone-alerts test module (Grep `on_transfer_status` under `apps/tests`). Expected: PASS. An existing test that asserted "no audit" or a query count on these actions may be updated only to the new count; say why in the report.
- [ ] **Step 5: Commit** `feat(transfers): lock + audit reject/revision/send/dispatch/complete/cancel (I9)`.
