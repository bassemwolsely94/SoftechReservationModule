# Branch transfers S3: the robot route (screen robot Stage 2 for doc 125)

Date: 2026-12-08. Owner decisions in §4 were taken in the session of 2026-12-08.
Parent design: `2026-11-29-branch-transfer-125-design.md` (§6.6, stage S3).
Robot design: `2026-11-16-softech-screen-rpa-design.md`.
Builds on S1 (PR 299), I9 (PR 312), S2 (PR 315) and the S2 follow-ups (PR 318).

## 1. Why

A branch-shipped transfer needs a «إذن صرف لفرع» (doc 125) in SOFTECH. S1 gave the manual route; S2
gave the direct write. The owner's decision D3 says the robot route must be fully usable too. The
direct write is refused in some cases (the approver has no SOFTECH user code, the switch is off), and
the robot enters the document the way a person does: through the SOFTECH screen, under a person's own
SOFTECH login. Nothing is written to SOFTECH's database by our code on this route.

## 2. What it does

1. At approval the approver may pick «بالروبوت». The choice is disabled, with its reason, when the
   robot cannot be used for this transfer (§6.2).
2. «تم التجهيز» on such a transfer creates the robot job from the packed lot lines. The transfer stays
   «تم التجهيز» and shows «بانتظار الروبوت».
3. A person at the sending branch presses «تشغيل الروبوت». That names them as the operator, for 10
   minutes, on one branch robot PC.
4. The robot program on that PC takes the document, shows a checklist (it names the operator and
   their SOFTECH user), types the lines and the reference, and saves.
5. The server reads SOFTECH back. A document that matches moves the transfer to «تم الإرسال للـ ERP»
   with its number. Anything else leaves the transfer in «تعذّر الإدخال — يحتاج شخصاً» with the reason
   and the exits in §6.7.

## 3. Goals, non-goals, anti-goals

**Goals**
- The robot route works end to end for a TransferRequest, with real saving, behind switches that are
  OFF by default.
- Never two 125s for one transfer; never «تم الإرسال» without a document read back from SOFTECH.
- A branch robot PC shared by several people; every run names one operator.
- Every stuck state has an exit a person can take from the transfer screen.

**Non-goals**
- Strips on the robot route (refused for now, §4 D5).
- Other robot screens (stock count, purchase, return) and their live saving.
- An unattended robot or a dedicated SOFTECH robot user.
- Changing a transfer from the direct route to the robot route or back (only «manual» is a way out).
- The S4 generators.

**Anti-goals** (a failure even if it works)
- A second record beside TransferRequest that staff must also watch. `/rpa` shows the job; the
  transfer screen is where the work happens.
- A document typed under one person's SOFTECH login and recorded as another's without anyone being
  told.
- Real saving reachable before a rehearsal has been watched.

## 4. Owner decisions (2026-12-08)

| # | Decision |
|---|---|
| D1 | Staff at the **sending branch** run the robot, on a branch PC. Not one office operator. |
| D2 | Branch PCs are **shared**; SOFTECH logins are **personal**. |
| D3 | Approach 1 (§5): the robot PC is paired to the branch; the operator is named at each run. |
| D4 | Order: S3, then S4. Execution: subagent-driven. |

Calls made by the designer, for the owner to correct (also listed when the document is handed over):

| # | Call |
|---|---|
| D5 | Transfers with strip lines are refused on the robot route until the strip keystrokes are recorded at a SOFTECH screen. |
| D6 | Real saving stays locked until the save keys and the notes field are recorded with the owner and a rehearsal has passed (§6.8). Everything merges with the switches off. |
| D7 | Anyone who may pack the transfer may start the robot, if their SOFTECH user code is on file. The approver needs no SOFTECH code on this route. |
| D8 | A branch robot PC receives work only from that branch's network, once that network is on file (§6.4). No branch network is on file today, so this is a runbook step. |
| D9 | While the robot holds a document, the transfer cannot be switched to manual or cancelled. |
| D10 | An HQ sender and the closed branch 110 are refused on the robot route, as on the direct route. |
| D11 | A document found in SOFTECH that does not match (wrong user, wrong line) is never accepted silently: the approver either accepts it as it is, with a reason, or it is corrected in SOFTECH and checked again (§6.7). |
| D12 | Before the robot is handed a document, the server re-checks the sender's live stock lot by lot, as the direct route does. A shortage types nothing and sends the transfer back to «معتمد» with the reason. |
| D13 | The 125 carries the **operator's** SOFTECH user on this route (the approver's on the direct route). Nothing after «تم الإرسال» depends on which user it is: the ERP matcher only displays it. |

## 5. Approaches

1. **Extend the existing robot: branch PC + named operator (chosen).** A device may belong to a
   branch. A transfer's document is handed to that device only after a person at the sending branch
   presses «تشغيل الروبوت»; that press names the operator. The read-back check expects the
   operator's SOFTECH user. The transfer is the one record; robot states are copied onto it in one
   function.
   *Trade-off:* changes pairing and the hand-out rule; needs the unlock path for real saving.
2. **Keep the robot tied to one person; every pharmacist pairs the shared PC.** Less server change,
   but each person must switch the robot program to their own pairing before a run. On a shared PC
   that is forgotten: the document goes out under the wrong name or is not handed out. Many personal
   pairing keys on one PC. *Rejected.*
3. **Produce a DataLoad file for the old tool.** Cheapest. Our system would neither type a reference
   nor check SOFTECH before typing, so it cannot prevent a double entry; the robot exists to replace
   DataLoad. *Rejected.*

## 6. Design

### 6.1 What exists and is reused

- `apps/rpa`: `RpaScreen` (`enabled`, `live`), `RpaRecipe` (versioned, four-eyes approval, immutable
  once approved), `RpaJob` / `RpaDocument` / `RpaLine` / `RpaRun`, `RpaDevice` (pairing token),
  `dispatch.claim_next` (pre-typing SOFTECH lookup, 10-minute lease, `report_run`, lease sweep,
  `resolve_document`), `keyplan.build_keyplan` (mode `live` needs `screen.live`, the switch
  `RPA_SOFTECH_ENTRY_ENABLED` and `save_keys`; a dry-run plan can never contain the save keys),
  `verifier.find_issue_document` / `verify_issue_document` (reference `RPA-<document id>` in the
  header `comments`, then a fingerprint; compares lines, receiving branch and SOFTECH user).
- `rpa_agent`: polls `agent/claim/`, shows the checklist, types, reports. `allow_live` in its config
  is already required before it types a live plan.
- `apps/transfers`: `transitions.transition` (locked, audited state change), `approval.may_pack`,
  `approval.approver_refusal`, `writer.resolve_case` / `writer.retry_case`, statuses `packed`,
  `writing`, `write_failed`, `sent_to_erp`, field `write_error`, `write_key`, vehicle choice
  `robot` (already in the model, refused at approval today).
- `apps/access/network.request_network`: names the site (and branch) a request came from.

### 6.2 The robot gate: `robot_refusal(tr)`

One function (new module `apps/transfers/robot.py`) returns '' or the Arabic reason. It is used by
the approve view, the serializer (`robot_available`, `robot_refusal`), the pack step and the run
request. Reasons, in order:

1. the switch `RPA_SOFTECH_ENTRY_ENABLED` is off or this is not the writer instance;
2. screen `issue_125` is not enabled, or not `live`;
3. the screen has no approved recipe with save keys and reference cells;
4. the sender is branch 110, or HQ (`hq_code()`; `HQNotConfigured` → refused);
5. the sender has no SOFTECH branch code (`verifier.branch_lookup_problem`);
6. the sending branch has no active branch robot PC;
7. a lot line of the transfer is in strips.

Approval with vehicle `robot` is accepted only when the reason is ''. The approver's own SOFTECH
code is not needed.

### 6.3 Data model

- `RpaDevice`: `staff` becomes nullable; new `branch` (FK `branches.Branch`, null). A check
  constraint: exactly one of the two is set. A branch device is issued and revoked by an admin
  only. Audit rows for a branch device name the operator, not the device's staff.
- `RpaJob`: new `transfer` (FK `transfers.TransferRequest`, null, PROTECT). A partial unique
  constraint: at most one job per transfer whose status is not `cancelled`. For a transfer job:
  `source_kind='reshuffle'`, `source_ref='TR<pk>'`, `branch` = sender, `target_branch` = receiver,
  `store_code` = the sender's branch code, `dry_run=False`, `created_by` = the packer,
  `approved_by` = the transfer's approver (`reviewed_by`), `status='approved'`, `recipe` = the
  screen's approved recipe, one `RpaDocument` (status `approved`).
- `RpaDocument`: new `operator` (FK StaffProfile, null), `run_device` (FK RpaDevice, null),
  `run_requested_at` (datetime, null). `operator` is the person of the current run request.
- `RpaRun`: new `operator` (FK StaffProfile, null), copied from the document at the claim. The runs
  of a document are therefore the history of who typed it.
- A branch device has no `staff`. It only ever receives transfer documents, and those always have
  an operator at the claim. Every place that uses `device.staff` today (audit user, lease, report,
  screenshot upload) uses the document's operator for a branch device; the agent endpoints
  authorise a branch device by `document.claimed_by == device`. Jobs, runs and audit rows of
  personal devices are unchanged.
- `RpaJob.approved_at` of a transfer job = the pack time (the fingerprint search starts there).
- `RpaLine` (unchanged): one line per (item, expiry) of the packed lots with `packed_qty > 0`,
  quantities summed, in packs. Lots of one item and expiry in different batches become one line: the
  screen takes item, expiry and quantity.
- `TransferRequest`: no new status and no new field. `write_key` holds the document's reference
  (`RPA-<id>`) from the first claim.
- New audit choices: `transfer_robot_queued`, `transfer_robot_requested`, `transfer_robot_accepted`
  (a mismatching SOFTECH document accepted by the approver). The claim, the success and the failure
  reuse `transfer_write_claimed`, `transfer_125_written`, `transfer_125_write_failed` with a note
  that says «بالروبوت».
- All new NOT NULL columns carry a `db_default` (migration rule). No change to SOFTECH sync tables.

### 6.4 The flow

**Pack.** In the pack transaction, when `vehicle == 'robot'`:
- `robot_refusal(tr)` is '' → create the job, the document and the lines; audit
  `transfer_robot_queued`.
- otherwise → the pack still succeeds, no job is created, `write_error` holds the reason. The
  transfer is `packed` + robot with the way out of §6.7 (the same idea as S2's R12).

**Run request.** `POST /api/transfers/{id}/run-robot/` with an optional `device` id.
- Allowed for: `approval.may_pack(profile, tr)`, with a SOFTECH user code on file
  (`rpa.identity.expected_softech_usercode`).
- State: transfer `packed` + robot, with a job whose document is `approved`. A document that is
  `in_progress` or `needs_person` refuses a run request: it must be resolved first (§6.7).
- Device: an active branch device of the sending branch. One device → it is used. Several → the
  request must name one. None → refused with the reason.
- Sets `operator`, `run_device`, `run_requested_at = now` on the document; audit
  `transfer_robot_requested`. A second press by anyone replaces the first while the document is
  still `approved`.
- The request is valid for `RUN_REQUEST_MINUTES = 10`. After that the document is simply waiting
  again.

**Claim** (`dispatch._candidates` and `_claim_loop`).
- A personal device keeps today's rule, plus `job__transfer__isnull=True`: it never receives a
  transfer document.
- A branch device receives only documents with `run_device` = itself and a fresh
  `run_requested_at`. Jobs without a transfer are never handed to a branch device.
- Network (D8): when the device's branch has at least one active branch network on file
  (`access.TrustedNetwork`, kind `branch_lan`), the agent's claim must come from one of them
  (`request_network(request).site.branch` = the device's branch); otherwise it is refused and the
  reason is stored in `last_claim_error`. When the branch has no network on file, the claim is
  allowed and a warning is logged. Read-only check 2026-12-08: the office database has **no**
  trusted network rows, so the rule starts in the «not on file» case; entering the branch's network
  is a runbook step (§6.11).
- The pre-typing lookup, the recipe check and the key plan are today's, with two changes for a
  transfer document:
  - the checklist names the **operator**, not `job.created_by`;
  - the fingerprint lookup is run for the current operator **and for every operator of an earlier
    run of this document** (`RpaRun.operator`). A document saved under an earlier operator whose
    reference was never typed is therefore still found. As today, a fingerprint candidate counts
    only when its lines match ours exactly, with that user and the receiving branch; so the
    «does not match» state can only come from a document that carries our reference.
- **Stock re-check (D12).** After the lookup found nothing and before the key plan is built, the
  server re-checks the sender's live stock for the packed lots with the direct route's rule
  (`writer.recheck`), on the same server the lookup reads. A shortage: nothing is handed out, the
  document and its job are cancelled, and the transfer goes back to «معتمد» with the reason in
  `write_error` (audit `transfer_125_write_refused`), exactly as a refused direct write (S2 R15:
  re-pack lower, or switch to manual). SOFTECH unreachable → nothing is handed out, as today.
- On a successful claim, in the same transaction: the transfer goes `packed → writing` through
  `transitions.transition` (audit `transfer_write_claimed`), `write_key` = the reference,
  `write_error` = ''. If the transfer is no longer `packed` + robot, the document is cancelled and
  nothing is handed out.
- The checklist gains one line for a transfer document:
  «أنت مسجّل في سوفتك باسم: <operator name> (كود <usercode>)» and «تحويل رقم <request_number>».

**Report and settle.** One function, `robot.settle(document)`, is the only place that copies a
robot result onto the transfer. It is called after every change of a transfer document's status
(`report_run`, the lease sweep, the pre-typing «already in SOFTECH» branch, `resolve_document`):
- document `posted` → transfer `sent_to_erp`: `erp_reference` = the SOFTECH docnumber,
  `sent_to_erp` time, `erp_match_status='pending'`, `erp_check_attempts=0`, `write_error=''`; audit
  `transfer_125_written`; chatter, alerts and notification as the direct writer does after a write.
- document `needs_person` → transfer `write_failed`, `write_error` = the plain Arabic reason (the
  technical detail stays in the robot run and the audit).
- document back to `approved` (a retry) → transfer `packed`, waiting for a new run request.
- document `cancelled` → no change here (the caller is moving the transfer itself).
It moves the transfer only from the state the robot left it in (`writing`, or `write_failed` for a
resolve); any other state is left alone and logged.

**Lock order.** Every path locks the document row first, then the transfer row. No path holds the
transfer lock while asking for the document lock.

### 6.5 Never two 125s

- One job per transfer (constraint), one document per job.
- A document is typed only after the server looked SOFTECH up for its reference and its fingerprint.
- A claim is one atomic `approved → in_progress` change; a lease that runs out goes to a person,
  never back to the queue.
- After a stop, the only way back to the queue is a person's «تحقق وأعد المحاولة», which looks
  SOFTECH up first.
- The robot route and the direct route never share a transfer: `writer.write_transfer` refuses a
  transfer whose vehicle is not `direct`; the robot refuses one whose vehicle is not `robot`; the
  vehicle changes only to `manual`.

### 6.6 What the transfer shows

Serializer additions: `robot_available`, `robot_refusal`, `can_run_robot`, and `robot` =
`{state, operator_name, device_label, requested_until, softech_docnumber, problems, devices}` where
`state` is one of `none`, `waiting`, `requested`, `running`, `failed`, `mismatch`, `done`.
`devices` lists the sending branch's active branch devices (id, label) for whoever may run.

| Transfer | Robot document | Screen |
|---|---|---|
| `packed` + robot | `approved`, no fresh request | «بانتظار الروبوت» + «تشغيل الروبوت» |
| `packed` + robot | `approved`, fresh request | «طُلب التشغيل — افتح شاشة إذن الصرف في سوفتك على جهاز <label> وسجّل باسمك» + valid until |
| `writing` | `in_progress` | «الروبوت يكتب الآن» — no buttons |
| `write_failed` | `needs_person`, nothing in SOFTECH | reason + «تحقق وأعد المحاولة» / «حوّل إلى إدخال يدوي» / «إلغاء» |
| `write_failed` | `needs_person`, a SOFTECH document that does not match | the differences and the SOFTECH number + «تحقق مرة أخرى» / «اعتمد إذن سوفتك كما هو» |
| `packed` + robot | no job (gate refused at pack) | reason + «حوّل إلى إدخال يدوي» / «إلغاء» |

One panel (`RobotPanel.jsx`) on the transfer page; the phone page shows the state and the reason
and says the actions are on the desktop. No modal. The «يدوي / مباشر / بالروبوت» choice in the
prepare panel shows the robot option with its reason when it is not available.

### 6.7 Exits

`writer.resolve_case` and `writer.retry_case` stay the single state rules for the direct route.
For a robot transfer they delegate to `robot.py`, so the serializer flags and the views keep one
rule per route. The shared `dispatch.resolve_document` (used by the Excel jobs on `/rpa`) is **not**
changed: the transfer exits below live in `robot.py` and call the verifier themselves. A found
document's number and differences are already stored on the document (`softech_docnumber`,
`verify_result.problems`); that is how the screen tells «nothing in SOFTECH» from «a document that
does not match». A transfer's document cannot be resolved from `/rpa`: that screen links to the
transfer.

- **Waiting (`packed` + robot, document `approved`).** The approver may switch to manual or cancel
  (existing `resolve-write` and `cancel-packed`). Nothing was typed, so there is no SOFTECH lookup.
  The document and its job are cancelled in the same transaction (document lock first).
- **Running (`writing`, document `in_progress`).** No exit (D9). The robot reports, or the lease
  sweep (every 5 minutes, existing job) sends it to a person.
- **Failed, nothing in SOFTECH.** «تحقق وأعد المحاولة»: SOFTECH is looked up first (reference,
  then the fingerprint for every operator who ran it); found and matching → `sent_to_erp`; found
  and not matching → the mismatch case below; not found → the document is `approved` again and the
  transfer waits for a new run request. «حوّل إلى إدخال يدوي» and «إلغاء» look SOFTECH up
  first as well; not found → the document and job are cancelled and the transfer becomes
  `packed` + manual, or `cancelled`.
- **Failed, a mismatching document exists in SOFTECH (D11).** Manual and cancel are refused:
  «يوجد إذن في سوفتك برقم N — صحّحه في سوفتك ثم تحقق، أو اعتمده كما هو». «تحقق مرة أخرى» re-reads;
  a match → `sent_to_erp`. «اعتمد إذن سوفتك كما هو» (approver, written reason): SOFTECH is read
  again, the document must still exist under our reference, then the document is `posted` and the
  transfer `sent_to_erp`; audit `transfer_robot_accepted` with the differences.
- **Gate refused at pack (no job).** The approver switches to manual or cancels; no lookup.
- SOFTECH unreachable during any lookup → 503, nothing changes.

Permissions: run and retry = `may_pack`; manual, cancel and accept = `approver_refusal`. Each is
checked again on the locked row. `run-robot` is mapped in the view's matrix actions **and** in
`core/middleware/module_access.py` with the same gate as `pack`; the accept action goes through
`resolve-write` (already mapped to `view` in both places, PR 315).

### 6.8 Unlocking real saving (robot Stage 2)

- **Recipe.** `save_keys` joins the fields an admin may edit on a draft recipe. Approval stays
  four-eyes (the approver is not the importer nor any past editor).
- **Key form.** Key cells may carry modifiers: `\{CTRL+S}`, `\{ALT+F4}`, `\{SHIFT+TAB}`,
  `\{CTRL+SHIFT+X}`. `keyplan.to_send_keys` turns them into the pywinauto form; the validator
  accepts only known modifier names; the dry-run guard treats a modified key as one token, so a
  save key with a modifier is still caught.
- **Live switch per screen.** A new admin action sets `RpaScreen.live`. Turning it on needs: the
  screen enabled; an approved recipe with save keys and reference cells; at least one document that
  finished `dry_run_ok` on **that recipe version**; and the admin is not the one who approved that
  recipe. Approving a new recipe version turns `live` off again. Audited (`rpa_screen_changed`).
- **Per PC.** The robot program types a live plan only when its config has `"allow_live": true`
  (exists).
- **Master switch.** `RPA_SOFTECH_ENTRY_ENABLED`, default OFF, writer instance only (exists).

### 6.9 Pairing a branch PC

`/rpa` «الأجهزة»: an admin issues a device for a branch (label + branch) and copies the token once;
the list shows branch devices with their branch, last seen time and last claim problem; revoke as
today. «أجهزتي» (a person's own device) is unchanged.

### 6.10 Manifest, help, security

- `softech_write_manifest.py`: the robot's entry (`apps/rpa/dispatch.py::claim_next`) gains the
  transfer trigger and the idempotency text of §6.5. No new SQL write site.
- Help (Arabic + English, `updated` bumped): `apps/help/content/transfers.py` (the robot choice,
  «بانتظار الروبوت», the run button, the mismatch exit) and the `/rpa` help (branch devices, the
  live switch, save keys with modifiers).
- Role sweep baselines for `run-robot` with written reasons; no new `noqa` / `nosec` without one.
- Phone numbers and secrets: none handled. The device token is shown once and stored hashed, as
  today.
- Speed: no new list endpoint. The transfer detail's robot block must not add a query per row on
  the transfers list (the list serializer does not carry it).

### 6.11 Runbook after merge (with the owner)

Read-only check 2026-12-08: the office database has no robot recipe, no paired device and no
rehearsal run, so the robot has never been set up there. The steps start from zero.

1. Migrate; restart :8000. Switches stay OFF.
2. Enter the first branch's network in the trusted networks (D8), then pair one PC there as a
   branch device and install the robot program on it.
3. Import the owner's «اذن الصرف» DataLoad template as recipe version 1 of `issue_125`. At a SOFTECH
   screen, record: the cancel keys, the save keys of «إذن صرف للفروع», and the keys that reach the
   notes field. An admin puts them in the draft recipe; a second admin approves it. Enable the
   screen.
4. Rehearsal: a small Excel job on that recipe in dry run (types, then cancels). Check in SOFTECH
   that nothing was saved, and that the reference search works on the live server (the `[^0-9]`
   pattern).
5. Turn the screen live (the admin who did not approve the recipe), set `"allow_live": true` on
   that PC, turn `RPA_SOFTECH_ENTRY_ENABLED` on.
6. First real transfer by robot, small, with the owner watching: the document in SOFTECH, the
   read-back, the receipt at the receiving branch.
7. Strips: record how the screen takes a part pack; lifting D5 is a later change.

## 7. Constraints

- CLAUDE.md rules: SOFTECH integrity, idempotent writes, audit, server-side permissions, backend
  owns the rules, calm UI, help for every changed screen.
- No direct SQL write is added. SOFTECH reads only through `config/sybase.py`, live, never a mirror.
- Tests one module at a time, never in parallel, none between 01:45 and 03:00 Cairo.
- The root folder stays on main; work happens in `wt-transfer-s3` (branch `claude/transfer-s3`).
- Test access changes with `RBAC_ENFORCEMENT='enforce'` as well: tests default to RBAC off
  (lesson from PR 315).

## 8. Left to the builder

- Field and function names beyond those given; migration numbers.
- Where the network rule hooks into the agent's claim request, within §6.4's rule.
- The exact Arabic of refusals and panel text, in the style of the existing transfer panels.
- How `robot.py` imports `apps/rpa` and `apps/rpa` calls `robot.settle` without a circular import
  (lazy imports, as `writer.py` does).
