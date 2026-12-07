# Branch transfers S2: the direct doc-125 writer (design)

Status: draft for owner approval, 2026-12-05.
Parent: `docs/superpowers/specs/2026-11-29-branch-transfer-125-design.md` §6.5 (vehicle 1) and §8 (staging).
Evidence: `docs/architecture/42_SOFTECH_DOC125_ANATOMY.md`, the native 125 anatomy proven by the S0 rollback probe.
Builds on S1 (PR 299) and I9 (PR 312).

## 1. Intent

Branches send goods to each other many times a day. Today a person types every «إذن صرف لفرع» (doc 125) into
SOFTECH by hand, then types its number into our transfer screen. That is slow, it has typing mistakes, and
the paper and the system drift apart.

S1 added the record, the two-person rule and the packing step («تم التجهيز»). S0 proved that we can write
a 125 exactly like a native one. The steps are one unchained batch, with the trigger taking the stock off
`stkbal` and off the right lot. Read-back matched, and the probe rolled back.

S2 joins the two. When the sending branch confirms «تم التجهيز» on a transfer approved for the direct
vehicle, our server writes the 125 on the sending branch's own SOFTECH server. It then reads the document
back and shows its number. Nobody types the 125.

This is a SOFTECH write that moves stock, so it runs under these rules:
- **CLAUDE.md rules 1, 3 and 8:** integrity, never twice, auditable.
- **Security definition-of-done item 3:** flag default OFF, dry-run default, idempotency guard, audit, manifest.

## 2. Goals

- **Direct vehicle:** an approver can choose «إدخال مباشر في سوفتك» (direct) when the writer switch is on.
  When the switch is off, approval works as today (manual only).
- **One click:** «تم التجهيز» on a direct transfer saves the packed quantities, then writes the 125 in the
  same request. The person sees either the 125 number or a clear reason.
- **Preview:** «معاينة إذن الصرف» shows the exact header and lines that would be written. It uses live cost
  and lots, and works whether the switch is on or off. This is the dry run.
- **Never twice:** no click, retry, double click, race or server restart can produce two 125s for one
  transfer.
- **Unclear outcome:** if the connection drops after the batch was sent, the transfer stays «جارٍ الإدخال».
  A retry looks for our stamp in SOFTECH first and adopts the document if it is there. It writes only if
  the document is truly absent.
- **Audit:** every write, adoption and failure is audited, with who packed, who approved, the docnumber,
  stock before and after per line, and the reason.
- **One switch:** a single master switch for all branches at once. Owner, 2026-12-05.

## 3. Non-goals

- The receipt (doc 25) at the receiving branch. Today's «استلام وإغلاق» stays manual, and S2 does not
  write a 25.
- Cancelling a 125 in SOFTECH. A cancelled transfer whose 125 was written needs a person in SOFTECH. Our
  cancel is refused once the document exists (§6.7).
- The robot (S3) and the generators (S4).
- A per-branch allow-list. Owner, 2026-12-05: all branches at once.
- Changes to who may approve, pack or cancel (S1 and I9 rules stand).
- Pricing: the cost written is the same live `stkbal.nowcostprice` a native 125 carries (doc 42 §3).
  Nothing about discount or pricing calculation changes.

## 4. Anti-goals (a failure even if it "works")

- Two 125s for one transfer, or a 125 written when the screen says it failed.
- A 125 that differs from a native one in any column outside doc 42's allowed set (docnumber, docdate,
  trans_time, table_dumped) plus our stamp in the header's `vf2`.
- Stock taken from a lot other than the one the packer saw.
- A write while the switch is off, from a non-writer instance, or from a dev or test box.
- A spinning screen with no answer. Every outcome ends in one of: a number, a reason, or «جارٍ الإدخال —
  تحقق وأعد المحاولة».

## 5. Constraints

- **SOFTECH access:** only through `config/sybase.get_branch_connection` (the sending branch's node).
  - The batch is `writer_125.batch_sql`, proven by S0: one unchained batch; `lastdocnumberout + 1` read
    with holdlock; never update the counter (the trigger does); never set `table_dumped`.
  - S2 changes it in three small ways, and only these:
    - the header's `vf2` carries the stamp;
    - an «already there?» guard runs right after the counter holdlock (§6.4 step 5);
    - a lock-wait limit applies.

    Because the batch changes, it gets a new **rollback probe** before the switch is ever turned on
    (§6.10 step 2), the same way S0 proved the original.
  - It stays registered as `apps/transfers/writer_125.py::batch_sql` in
    `apps/tests/security/softech_write_manifest.py`.
- **Gate:** `config.writers.writer_allowed('TRANSFER_125_WRITER_ENABLED')`, which means the writer
  instance and the flag. Default OFF. `writer_125.S2_GUARDS_BUILT` becomes True only in the same change
  that adds the guards below.
- **Branch 110 (closed):** never sender or receiver (`NEVER_STORES`).
- **Help, permissions and tests:** help in AR and EN for the changed screen and the new statuses.
  Permissions are server-side. Tests one module at a time, never `--parallel`, none 01:45–03:00 Cairo.
- **Rollout:** the switch is flipped by the owner in `main-runtime/.env` for the first live write.

## 6. The design

### 6.1 Approve: choosing the vehicle

- `ApproveSerializer.vehicle` accepts `manual` or `direct`. `robot` stays refused with today's text,
  «غير متاح بعد — يأتي في المرحلة التالية».
- **When direct is refused,** each case with its own reason:
  - the switch is off: «الإدخال المباشر غير مفعّل»;
  - the sender is HQ (100): HQ keeps shipping by ISR (parent spec §6.7), and HQ issues from several
    stores;
  - the sending branch has no SOFTECH server of its own (`db_host`): the write must never fall back to
    another server;
  - the approver has no SOFTECH user code (§7, call 2).
- **The screen:** offers «مباشر» only when the server says direct is available for this transfer and this
  approver. The detail serializer gains `direct_available: bool` plus `direct_refusal: str`, computed on
  the server.
- **Unchanged:** approval audit, two-person rule, approve capped at requested, live stock check.

### 6.2 Preview («معاينة إذن الصرف»)

- **Endpoint:** a read-only `GET …/transfers/<pk>/preview-125/`. It is visible to anyone who may view the
  transfer, and works for approved, packed, writing and write_failed transfers.
- **What it does:** reads live `stkbal` / `stkbalexpiry` / `items` on the sending node, builds the
  `Doc125Plan` from the saved lots, and returns `build_rows(plan, docnumber=0)` as header plus lines (the
  docnumber shows «يُحدد عند الإدخال»). It also returns any refusal the write would hit (§6.4 check 3), in
  plain Arabic.
- **No write:** it never inserts anything, so the switch does not matter.
- **Cost:** cost columns (`transprice`, `docvalue`, cost totals) are blanked for anyone without
  `can_see_cost`. This is the existing money gate; quantities, lots and stores stay visible.
- **On the screen:** a collapsible panel on the pack screen and the transfer detail. There is no modal.

### 6.3 «تم التجهيز» on a direct transfer

1. **Pack** exactly as today, in its own transaction (lines only go down, lots scaled, `transfer_packed`
   audit). All zero still closes the transfer as «لم يُرسل شيء» and writes nothing.
2. **Write:** if the transfer is now `packed` and `vehicle == 'direct'`, the same request calls
   `writer.write_transfer(tr, profile, request)` (§6.4) after the pack commits. The pack stays saved
   whatever the write does.
3. **The response** carries the transfer with its new status. On success: `sent_to_erp`, the 125 number
   and «تم إدخال إذن الصرف رقم N في سوفتك». On a refusal or failure: the reason.
4. **Deadline:** a hard deadline on the Sybase call (connect plus batch), the same mechanism the ISR writer
   uses. Proposed: 60 s. The click therefore answers within a bounded time. A timeout counts as
   **unclear** (§6.5).

### 6.4 `write_transfer`: the guarded write

New module `apps/transfers/writer.py`, the orchestration. `writer_125.py` stays the pure builder plus the
batch.

1. **Gate:** `writer_allowed(TRANSFER_125_WRITER_ENABLED)`. If it is off, refuse without changing status.
   This can only happen if someone flipped the switch off between approve and pack: the transfer stays
   `packed` and can be sent manually.
2. **Claim:** take a Postgres advisory lock keyed on the transfer pk, held for the whole call. Inside one
   short transaction, `select_for_update` the transfer.
   - Allowed: `status == 'packed'` and `vehicle == 'direct'` (a first write), or `status in ('writing',
     'write_failed')` (a retry, §6.6).
   - Set `status = 'writing'` and `write_key = 'TR' + str(pk)`. The key always fits `vf2` varchar(15).
   - Audit the claim with the I9 transition helper (`transitions.transition`).
   - Commit. From here on, a crash leaves `writing`, which only the lookup-first retry can move.
3. **Live re-check** on the sending node, outside any Postgres transaction:
   - every packed lot still has its quantity in `stkbalexpiry` for that store, expiry and batch;
   - `stkbal.nowqty` covers each item;
   - all lots share one store (§7, my call 4).

   If any check fails, revert to `approved`, write nothing, and audit `transfer_125_write_refused` with
   the reason. The approved quantities and the lots stay, so the packer can re-pack lower. The packer sees
   «الرصيد تغيّر: «صنف» — أعد التجهيز».
4. **Lookup first:** search `stktransm` on the sending node with `branchcode = sender`, `doccode = '125'`,
   `vf2 = write_key`. Exactly one hit → adopt (step 6). More than one hit → `write_failed`, «وُجد أكثر
   من إذن بنفس المفتاح — راجع سوفتك» (should be impossible, but never guessed).
5. **Write:** run `_write_tx(conn, plan, commit=True)` with `plan.reference = write_key`.
   - **Stamp:** the batch puts `write_key` in the header's `vf2`. Lines keep vf columns NULL, as in
     native rows.
   - **Guard inside the batch:** right after `select @dn = lastdocnumberout + 1 … holdlock`, the batch
     checks `if exists (select 1 from stktransm where branchcode = <sender> and doccode = '125' and vf2 =
     <key>)`. If the stamp is there, it rolls back and returns that document's number as `existing`.
   - **Why the guard sits there:** step 4 alone leaves a gap. A first batch can time out on our side and
     still commit on the server a moment later. A later batch's guard (after the counter holdlock) sees
     that committed row and adopts it instead of writing again. Two batches running at the same moment are
     not serialised by «waiting, then seeing»: both hold the counter's shared holdlock, and the counter
     update (the hidden trigger's `lastdocnumberout` write on the header insert) makes them deadlock —
     SOFTECH rolls one back as the deadlock victim (unclear; its retry looks the stamp up first). (D3,
     2026-12-06.)
   - **Commit condition:** `@exn = 0 and @hdr = 1 and @lines = <n> and @err = 0` with the transaction still
     open (R17, 2026-12-06: an insert error never commits, even with matching counts).
   - **Lock-wait limit:** `set lock wait 30` at the top, so a batch never waits forever behind a counter
     lock. A lock timeout counts as unclear.
   - `_write_tx` reports `existing`, and the caller adopts it (step 6).
6. **Settle:** settle in one transaction under the lock.
   - **Verified, or adopted:** status `sent_to_erp`, `erp_reference = docnumber`, `sent_to_erp_at/by`.
     Also `erp_match_status = 'pending'`, exactly as the manual send does, so the existing ERP matcher
     and receipt (doc 25) flow carry the transfer to `completed`.
     Audit `transfer_125_written` or `transfer_125_adopted` through `audit_softech_write`, with stock
     before and after per line from the batch's capture sets. The chatter, phone alert and notification
     follow, after the save (as I9).
   - **Clean refusal** (§6.5): `write_failed` with a plain Arabic reason («تعذّر الإدخال في سوفتك — لم
     يُحفظ شيء…», M4); the batch's technical counts go to the audit detail only. Audit
     `transfer_125_write_failed`.
   - **Unclear:** stays `writing`, with the attempt time and the error. Audit `transfer_125_write_unclear`.

### 6.5 Clean refusal versus unclear

| Outcome | How we know | Status | Safe next step |
|---|---|---|---|
| Verified | batch returned `verified = 1`, `committed` | `sent_to_erp` | — |
| Clean refusal | the batch ran to its end and returned `verified = 0` or a SOFTECH error with the transaction rolled back (`@@trancount = 0` read on the same connection) | `write_failed` | retry (lookup first anyway) |
| Unclear | timeout, dropped connection, no final status row, or any exception after the batch was sent | stays `writing` | «تحقق وأعد المحاولة»: lookup first |

Rule: when in doubt, it is unclear. Unclear never becomes `write_failed` without a lookup that found
nothing.

### 6.6 «تحقق وأعد المحاولة» (retry)

- **Shown** on `writing` (older than the deadline) and `write_failed` transfers.
- **Who:** the same people who may pack this transfer (`TRANSFER_PACK_HQ_ROLES` or the sending branch).
- **What it does:** runs the same `write_transfer`. Step 4 always looks first, so a retry after an unclear
  outcome adopts the document if it landed and writes only if it did not.
- **Concurrent clicks:** two people pressing it at once are serialized by the advisory lock. The second
  finds the transfer already `sent_to_erp` and is refused with «تم الإدخال بالفعل — رقم N».
- **The way out when it keeps failing,** whether the switch is on or off: an approver of this transfer
  (`approval.py`, the same people who may cancel a packed transfer) can act on it with a required reason.
  - **Applies to:** `write_failed`, a `writing` transfer older than the deadline, and a `packed` direct
    transfer while the switch is off.
  - **Choices:** «حوّل إلى إدخال يدوي» (vehicle → manual, status → `packed`, then today's manual send)
    or «إلغاء».
  - **Lookup first:** both run a lookup on the sending node first.
    - If the stamp is found, the document is adopted instead (`sent_to_erp`), and the person sees «الإذن
      موجود بالفعل — رقم N».
    - If the node can't be reached, the action is refused. Nothing gets moved on a guess.
  - **Audit:** both are audited.

### 6.7 Cancel after a write

- Cancel stays as I9 left it, with one addition: a transfer that is `writing`, or whose 125 exists, cannot
  be cancelled through the normal cancel.
- `writing` is refused with «جارٍ الإدخال — تحقق أولاً».
- The approver's lookup-first «إلغاء» in §6.6 is the only cancel for `writing` / `write_failed`.
- `sent_to_erp` is already not cancellable today.

### 6.8 Statuses, audit, chatter

- **Statuses:** `writing` «جارٍ الإدخال في سوفتك» and `write_failed` «تعذّر الإدخال — يحتاج شخصاً»
  already exist (S1). This is their first use.
- **New AuditLog choices** (one choices-only migration):
  - `transfer_125_written` «تحويل — إدخال إذن صرف في سوفتك»
  - `transfer_125_adopted` «تحويل — اعتماد إذن صرف موجود»
  - `transfer_125_write_failed` «تحويل — تعذّر إدخال إذن الصرف»
  - `transfer_125_write_unclear` «تحويل — نتيجة الإدخال غير مؤكدة»
  - `transfer_125_write_refused` «تحويل — رُفض الإدخال (الرصيد تغيّر)»
  - `transfer_write_claimed` «تحويل — بدء الإدخال في سوفتك»
- **SOFTECH audit:** `audit_softech_write` is called for every batch sent, committed or not.
- **Chatter lines:**
  - «تم إدخال إذن الصرف رقم N في سوفتك»
  - «تعذّر الإدخال: …»
  - «نتيجة الإدخال غير مؤكدة — تحقق وأعد المحاولة»

### 6.9 Help

- `apps/help/content/transfers.py`, in AR and EN:
  - the direct vehicle;
  - the preview;
  - what happens at «تم التجهيز»;
  - the two statuses;
  - «تحقق وأعد المحاولة»;
  - why a cancel is refused after a write.
- Bump `updated`.

### 6.10 First live write (runbook, with the owner)

1. **Read-only check: DONE 2026-12-05.** HQ copy of `stktransm`, every native 125 of the last 90 days, about
   3,700 documents:
   - `vf2` was set on **0** of them, so our stamp can't clash.
   - The receiving store **always** equals the receiving branch's code, HQ included (`100` → `100`).
   - Every branch issues from its own main store (`storecode = branchcode`).
   - Only HQ issues from several stores (100/101/103/104/105).

   This is to be recorded in doc 42 in the build.
2. **Rollback probe of the S2 batch, with the owner, before the switch is turned on.** Run the extended
   `probe_transfer_125_write` on one small transfer at one branch: the real batch with the stamp, then
   read-back, then ROLLBACK. It must show:
   - 0 diffs against the builder, apart from the allowed columns;
   - `vf2 = TR<pk>` kept on the header after the triggers ran;
   - the in-batch guard finding the stamp when a second, identical batch runs inside the same
     transaction, and returning `existing` without inserting;
   - nothing left after the rollback (counter, stock and lot unchanged).

   It never writes for real: `commit=False`, as in S0.
3. **Merge.** Restart :8000 from main-runtime. The switch is still OFF.
4. **Preview:** open the preview on one small real transfer (1 item, 1 lot) and compare it with what a
   person would type.
5. **Switch on:** the owner sets `TRANSFER_125_WRITER_ENABLED=1` in `main-runtime/.env`. Restart :8000
   only, not the scheduler.
6. **Write:** approve the transfer as direct, then pack. Check the 125 in SOFTECH (lines, lot, stock, `vf2`) and that it reached the HQ copy,
   then let the receiving branch receive it as usual.
7. **Afterwards:** leave the switch on for all branches (owner's choice). Watch the first day's
   `write_failed` and `writing` list.

## 7. My calls (owner can override)

1. **Stamp column:** the header's `vf2` carries `TR<pk>`.
   - This follows the invoice writer's `INV<pk>` precedent.
   - It was never set on ~3,700 native 125s (read-only check, §6.10).
   - The S2 rollback probe proves that it survives the triggers.
2. **Who appears as the SOFTECH user:** the **approver's** own SOFTECH user code. This is the project rule
   in `config/settings.py`: module writes go under the approver's real user, and the service user is only
   for fully automated writes. Direct is not offered to an approver who has no SOFTECH code.
3. **Receiving store** = the receiving branch's code, HQ included (`100`). Every native 125 in 90 days
   does this.
4. **Sending store and HQ:**
   - A branch always issues from its own main store, so a direct write refuses a transfer whose packed
     lots are in another store (for example a quarantine store) and sends it back to the packer.
   - HQ as sender is refused for direct; HQ keeps the ISR.
   - A branch without its own SOFTECH server is refused for direct.
5. **Never twice:** the lookup before the write, plus a guard inside the batch, right after the counter
   lock. This closes the window where a timed-out first batch commits late.
6. **Probe before switch-on:** the changed batch gets a rollback probe with the owner before the switch is
   ever on.
7. **Stock moved since packing:** revert to `approved`, not `write_failed`. The cause is a business fact
   the packer can fix, not a fault.
8. **Timing:**
   - 60 s deadline for the Sybase call;
   - 30 s lock wait;
   - past either, the outcome is unclear.
9. **Who may act on a transfer:**
   - **Retry:** the people who may pack this transfer.
   - **Way out (manual or cancel, lookup first, reason required):** the approvers, the same people who may
     cancel a packed transfer (owner, 2026-11-29).
10. **Receipt:** a direct write sets `erp_match_status = 'pending'`, as the manual send does, so today's
    receipt flow closes it.
11. **Preview cost** is hidden without `can_see_cost`.
12. **No background job:** the write runs in the click (owner's pick). A stuck `writing` row appears in
    the transfer list's «يحتاج إجراء» filter instead of being retried automatically.

## 8. Approaches considered

Owner's picks, 2026-12-05:
- **Where the write runs:** inside the «تم التجهيز» click, chosen over a background job. The person sees
  the number at once, and there is no queue to monitor.
- **Rollout:** all branches at once, chosen over a per-branch list. One switch, one restart, and the
  preview plus the first live write on one transfer cover the risk.

## 9. Tests (what must be pinned)

- **Gate:** switch off → no batch sent, status unchanged. Non-writer instance → the same.
  `S2_GUARDS_BUILT` True only with the guards.
- **Double click:** two pack/retry calls racing → exactly one `_write_tx(commit=True)` call (patched
  connection) and one `transfer_125_written`.
- **Unclear, then retry:** the first call raises after sending; the transfer stays `writing`. The retry's
  lookup finds `TR<pk>`, adopts it, sends no second batch, and moves the transfer to `sent_to_erp`.
- **Lookup finds nothing** → the retry writes.
- **Late commit:** the lookup misses, but the batch guard finds the stamp → `existing` is adopted, nothing is
  inserted (batch SQL asserts the guard sits after the counter holdlock and before the header insert).
- **Direct refused** at approve: HQ sender, branch without its own server, approver without a SOFTECH code,
  switch off.
- **Way out:** an approver moves `write_failed` to manual / cancels only after a lookup; a found stamp is
  adopted; an unreachable node refuses.
- **Preview cost** blank without `can_see_cost`.
- **Two hits** → `write_failed`, no write.
- **Stock moved:** the re-check fails → back to `approved`, nothing written, refusal audited.
- **Clean refusal** (`verified = 0`) → `write_failed` with the reason.
- **Rows:** the plan built from saved lots equals the builder's golden test shape (packs, strips →
  `transqty`, lot, batch, store).
- **Cancel:** refused while `writing`.
- **Preview:** sends no write statements (only SELECTs), with the switch on or off.
- **Existing suites stay green:** transfer suites, I9, phone alerts, security sweeps (manifest, writer
  flags), help.

## 10. Left to the builder

- Exact names, the advisory-lock key scheme, and how the retry button and the preview panel sit on the
  existing pack screen (calm UI, no modal).
- Reading the packer's SOFTECH user code from the existing identity claims.
- How the deadline is enforced: reuse whatever the ISR or invoice writer does.
