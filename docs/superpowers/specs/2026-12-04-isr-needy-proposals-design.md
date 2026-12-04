# ISR network plan P2: proposals for needy branches (short design)

Status: draft for owner approval, 2026-12-04. Builds on
`docs/superpowers/specs/2026-11-29-isr-network-plan-design.md` (P1, merged in PR 300) and the
branch-transfer S1 workflow (PR 299).

## Intent

The network plan (P1) already allocates stock to **needy** branches: branches that sell an item,
didn't request it, and hold less than the target cover `T`. Today those moves are numbers only, on the
screen and in «تجميعي». P2 turns them into approvable proposals so the needy branches actually get the
stock.

Owner decision 2026-11-29: «buy and plan transfers to unrequested branches — nothing is sent until
approved».

## Goals

- From the screens that show the «احتياج الشبكة» card (ISR fulfilment, «طلبات واتساب», shortage list),
  one action creates proposals for every needy-branch move in the current plan.
- Every proposal waits for the existing approval. Nothing reaches SOFTECH without it.
- Running the action twice, or re-running the plan, never proposes the same item for the same needy
  branch while an earlier proposal is still open.

## Non-goals

- No change to the plan's numbers, rules or the workbook.
- No change to the requesters' proposals (`create_donor_returns`, `create_request_transfers`). Switching
  those to branch transfers is branch-transfer S4.
- No new SOFTECH writer. The ISR writer is used through its existing approve → push. Branch transfers
  stay manual until S2.
- No pricing or discount logic.

## Approaches (owner picked «split by source», 2026-12-04)

1. **Split by source (chosen).**
   - HQ → needy goes through a proposed HQ→branch ISR (`IsrPush` kind `hq_to_branch`), on the live ISR
     path.
   - Donor branch → needy goes through a draft branch transfer (`TransferRequest`), with the two-person
     approval and the packing step from PR 299.
   - Each move uses the tool built for it. Cost: staff see two kinds of proposal.
2. **Everything as branch transfers.**
   - One list and one approval flow.
   - HQ-sourced moves lose the working ISR path into SOFTECH until the S2 writer exists.
3. **Everything as two-leg ISRs** (donor → HQ → branch, like WhatsApp today).
   - Everything reaches SOFTECH now.
   - It ignores direct routes and the new two-person flow.

## Design

**Where the moves come from:** the needy rows of `plan_network`. Each needy row carries `from_hq` and
the donor gives marked `give_needy`, per donor. Requester rows are untouched.

**HQ → needy:**
- One proposed `IsrPush` (source 100, dest = the needy branch, kind `hq_to_branch`) per needy branch,
  with all its HQ-sourced items.
- Lines come from `isr_writer.build_items_plan`, which reads HQ stock live.
- The note names the source screen (ISR numbers / WA-n / SL-n), the cover settings and the snapshot
  time.
- It then follows the ISR tab's usual review → approve → push.

**Donor → needy:**
- One draft `TransferRequest` per (donor, needy branch) pair: supplying = donor, requesting = needy
  branch.
- New `source_kind = 'isr_plan'` («خطة الشبكة»); `source_ref` = the source screen's reference.
- One `TransferRequestItem` per item at the planned quantity, and a chatter line saying where it came
  from.
- The route (direct / via HQ) is shown from `routes.route_for`, unchanged.
- It then follows the PR 299 flow: the sending branch prepares (lots), a different person approves,
  then the branch packs. The vehicle stays manual.

**Duplicate guard (per item, per needy branch):** a line is skipped and reported «مقترح بالفعل» when
an open proposal already brings that item to that branch. Open means any of:
- an `IsrPush` to that branch with the item in `lines_snapshot`, status proposed / approved;
- a pushed `IsrPush` not yet issued (see the builder notes);
- a `TransferRequest` to that branch with the item, status in `OPEN_TRANSFER_STATUSES` short of
  `sent_to_erp` (once in SOFTECH it shows as in transit).

This is needed because the plan's in transit counts only dispatched SOFTECH 125s, so drafts and
proposals are invisible to it. The whole create runs in one transaction under a lock per needy branch,
so two clicks can't both pass the guard.

**Live re-check at create:**
- HQ quantities come from the fresh snapshot's HQ stock (whole units).
- Donor quantities are capped at the donor's live shelf stock minus its ceiling (`D`). A line whose
  live excess is gone is skipped and reported «الفائض تغيّر».

**Screen:**
- A button «إنشاء مقترحات للفروع المحتاجة» on the «احتياج الشبكة» card, enabled when
  `need_unrequested > 0`.
- The result lists what was created: ISR proposal numbers and transfer numbers, linked, plus what was
  skipped and why.
- Same permission as the existing create buttons on that screen. The backend decides who may press it.

**Audit:**
- Each created proposal or draft gets an AuditLog row (who, when, source, quantities).
- The skipped lines are in the response.

**Help:** AR + EN for the card's new button, on the three screens. Bump `updated`.

**Tests:**
- Cataflam example: HQ 11 → 140 and 2 → 130 become two ISR proposals.
- A donor give to a needy branch becomes one draft transfer.
- Re-running creates nothing and reports «مقترح بالفعل».
- An open draft transfer blocks only its own item and branch.
- The donor's live excess shrank: the line is capped or skipped.
- Permission refused for view-only users.
- Requester proposals are unchanged.

**Pending SOFTECH ISR (owner, 2026-12-04):** an item is skipped for a needy branch, reason `pending_isr` «طلب الفرع مفتوح في SOFTECH #<isr>», when that branch raised its own ISR for it in SOFTECH within the in-transit window (`max_age_days`, default 14), approved or not. ISRs selected on the screen don't count. If server 100 can't be read, nothing is created (503).

## Left to the builder

- How "pushed but not yet issued" is detected. Use SOFTECH ISR state if the mirror has it; otherwise
  treat a pushed `IsrPush` as open for the in-transit freshness window (`max_age_days`, default 14).
- Exact endpoint names, and whether the three screens share one endpoint with a `source` argument (my
  call: one shared function, three thin endpoints, matching today's creators).
- The migration for the new `source_kind` choice (choices only, no column change).
