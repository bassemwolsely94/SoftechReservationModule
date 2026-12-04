# Branch transfers I9: lock and audit the older transitions (short design)

Status: draft for owner approval, 2026-12-04. Follows branch-transfer S1 (PR 299,
`docs/superpowers/specs/2026-11-29-branch-transfer-125-design.md`), whose PR listed I9 as the next batch.

## Intent

S1 made the new transfer actions safe (save lots, submit, approve, pack, cancel a packed transfer): each one
locks the row, re-checks the status under the lock and writes an audit record. The older actions still
read, check, then save, with no lock and no audit. Two clicks, or a reject racing an approve, can both
pass; and nobody can later see who rejected, closed or cancelled a transfer, except in the chatter text.
CLAUDE.md rule 8 asks for every cancellation and stock-related step to be auditable.

## Goals

- Reject, «طلب تعديل» (revision), send to SOFTECH (manual reference), confirm receipt / close, plain cancel,
  and record dispatch: each runs in one transaction, locks the transfer, re-checks that its status still
  allows the action, saves, and writes an `AuditLog` row (who, when, before → after, reason / reference /
  received quantities).
- A refused or stale action changes nothing and writes no audit row, chatter line, alert or notification.
- Chatter lines, phone alerts and notifications go out only after the save succeeded.

## Non-goals

- **Who may do what is unchanged.** Owner, 2026-12-04: reject and revision stay open to sending-branch
  staff and supervisors ("keep as today"). Messages unchanged.
- No change to approve, pack, save lots, cancel-packed (already locked and audited).
- No SOFTECH write. Send to SOFTECH only records the document number staff typed.
- No screen change.

## Approaches (owner picked «one shared helper», 2026-12-04)

1. **One shared helper (chosen).** `apps/transfers/transitions.py` does lock → re-check → change → audit for
   every older action. Each view keeps its permission check and passes its allowed statuses, the change and
   its audit type. The actions can't drift apart, and S2's writer can reuse it. Approve / pack stay as
   they are.
2. **Copy the approve/pack pattern into each action.** Matches today's code; five near-identical blocks.

## Design

- **Helper:** `transition(tr, *, allowed, action, profile, request, apply, note='')`:
  - in `transaction.atomic()`, `select_for_update()` the transfer;
  - if its status is not in `allowed` (or the action's own guard fails, e.g. dispatch already recorded),
    return the view's existing 400 message and change nothing;
  - `apply(locked)` sets the fields and returns `(update_fields, before, after)`; save;
  - `AuditLog.log(action, user=profile, obj=locked, old_data=before, new_data=after, note=..., request=...)`;
  - return the locked, saved transfer; the view then sends chatter / alerts / notifications.
- **Allowed statuses** = today's model guards (`can_reject`, `can_request_revision`, `can_send_to_erp`,
  `status == 'sent_to_erp'` for complete, `can_cancel` minus packed, `can_dispatch`), evaluated on the
  locked row.
- **Complete:** the per-line received quantities are saved in the same transaction; the audit holds them.
- **Revision** keeps clearing `preparer_ids` (two-person rule counts the new cycle only).
- **Audit types:**
  - existing, now written: `transfer_rejected`, `transfer_sent_to_erp`;
  - new: `transfer_revision_requested` «تحويل — طلب تعديل», `transfer_completed` «تحويل — استلام وإغلاق»,
    `transfer_dispatched` «تحويل — تسجيل الإرسال»;
  - `transfer_cancelled` relabelled «تحويل — إلغاء» (now used for every cancel; the packed cancel's note
    already says «إلغاء تحويل مجهّز»);
  - one choices-only audit migration (0056).
- **Submit** is already locked; it gains the unused `transfer_submitted` audit row inside its existing lock.

## Tests

- Per action: success writes one audit row with the right before → after; status changed.
- Stale: the transfer's status changes after the view loaded it (e.g. approved meanwhile) → 400, nothing
  changed, no audit, no chatter, no notification.
- Refused by permission → 403, no audit.
- Two record-dispatch calls → one dispatch, one audit row.
- Complete with quantities: lines and audit match; a failure in the middle leaves no partial quantities.
- Existing transfer tests stay green (`test_transfers`, workflow / approval / record modules, wave2 send,
  phone alerts).

## My calls (owner can override)

- Record dispatch is included: it has the same double-click gap.
- Submit gets its audit row (one line, inside its existing lock).
- No help change: no screen, tab or status changes.
