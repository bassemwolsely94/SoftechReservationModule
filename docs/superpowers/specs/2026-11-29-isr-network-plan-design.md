# ISR fulfilment — one network plan (every branch's need, not only the requester's)

Status: draft for the owner's approval (2026-11-29). Module: `apps/purchasing/isr_fulfillment.py`
(/supply «تلبية طلبات الفروع», the `isr_fulfillment_*.xlsx` workbook, «طلبات واتساب», shortage lists).

## 1. Why

The owner opened `isr_fulfillment_2026-11-29.xlsx` (11 ISRs, 790 items). In «تجميعي», CATAFLAM 50MG (89489):

| Branch | Stock | Sales/mo | Need | Requested |
|---|---|---|---|---|
| 130 | 4.5 | 14.5 | 14 | — |
| 140 | 5 | 19.1 | 19 | — |
| 150 | 8 | 13.5 | 9 | — |
| 160 | 14 | 37.7 | 34 | — |
| 170 | 5 | 14.5 | 7 | 10 |
| HQ | 20 | | | |

- The file mixes two coverages: 130–160 at the donor coverage (1.25 months), 170 at the requester's 0.8.
- The sheet sends 170 its 7 from HQ, buys **0**, and leaves 13 at HQ.
- Under one target coverage (D2), the network need and the buy are:
  - at **T = 0.8**: needs 8 + 11 + 3 + 17 + 7 = **46**; HQ's 20 cover 20; **buy 26**;
  - at **T = 1.25**: needs 14 + 19 + 9 + 34 + 14 = **90**; **buy 70**.

**Root cause:** the plan only serves branches that raised a request. Every other branch is only a possible
donor. Its own «الاحتياج» is computed and shown, but it never enters the allocation or the purchase.

**Size in this file:** 525 of 790 items have unrequested need. The buy is 1,914 packs (≈245K EGP) today,
against ≈7,341 packs (≈1.04M EGP) with every other branch counted at the donor coverage (1.25). With
one target it scales with `T`. The real figure is computed once the engine exists.

**Second defect, same root:** each per-ISR sheet and the screen's per-ISR plan (`compute()`) plan every ISR
alone. Two ISRs can promise the same HQ stock or donor excess.
- «تجميعي» (`compile_items()`) does not have this problem.
- `create_donor_returns()` builds its proposals from `compute()`, so it can propose more than a donor has.

## 2. Owner decisions (2026-11-29)

- **D1 — Who counts:** every live branch (`_eligible_branches()`: today 130–170). For every item in any
  selected request, each branch's need is counted, whether it asked or not.
- **D2 — Coverage:**
  - One **target coverage** applies to every branch that needs filling, requester or not.
  - A branch above the **donor coverage** keeps the donor coverage and may give the excess above it.
    The donor coverage is used in calculating allocations.
- **D3 — Unrequested branches:**
  - Their need is bought.
  - HQ's leftover is also planned out to them, lowest cover first, in a «توزيع مقترح» (proposed
    distribution).
  - Nothing is sent until someone approves it.

## 3. The rules (deterministic; one engine)

Settings on «ملخص» / the screen:
- **C4 donor coverage `D`:** what a giving branch keeps. Default 1 month, as today.
- **C5 target coverage `T`:** renamed «شهور التغطية المستهدفة». It fills every needy branch. Default 1.5.
- **C6 basis:** requested / recommended / min. It applies to requesting branches only (my call: a branch
  that didn't ask has no "requested" quantity, so its quantity is always its need at `T`).

Per item, each live branch gets exactly one role. `cover = (stock + in transit) ÷ sales`; it does not
depend on the settings.

| Role | When | Quantity |
|---|---|---|
| **طالب** (requester) | in a selected request | `plan_qty(basis)` at `T`, with today's no-sales rules (network rate / seed) unchanged |
| **محتاج** (needy) | not requesting, sells it, stock + transit < `T` × rate | `ROUNDUP(T × rate − stock − transit)` |
| **مانح** (donor) | not requesting, not needy, stock > ceiling(`D`) | excess = `ROUNDDOWN(stock − ceiling(D))`, shelf stock only |
| — | otherwise (incl. no sales and not requesting) | nothing |

- My call: a branch that needs filling never gives. This only matters if `D` < `T`, where a branch
  between the two would otherwise be both.
- A requester never gives, as today.

**Supply pool** = HQ whole packs (real-balance stores, as today) + Σ donor excess.

**Allocation order:**
1. Requesters first, lowest cover first, then older request, then branch code. This is today's «أولوية الصرف».
2. Then needy branches, lowest cover first, then branch code.
3. No-sales branches come last in each group.

For each branch in turn, today's HQ rule applies: if what is left at HQ covers its whole quantity, HQ alone
fills it. Otherwise what is left of the donors' excess first, then HQ. The rest is **نقص (شراء)** (shortage
to buy). Donors hand over in «most excess first» order, as today.

**Item totals:**
- requested need, unrequested need;
- from branches, from HQ;
- **buy = Σ every branch's shortage**;
- HQ left after the plan.

Cataflam at D = 1.25, T = 0.8, basis recommended: 170 gets 7 (HQ). HQ's remaining 13 go lowest cover
first among the needy: 140 (0.26) gets 11, then 130 (0.31) gets the last 2. The rest is bought: buy 26.

**Donor give is split** (my call): «يعطي للطالبين» and «يعطي للمحتاجين». P1 donor→HQ return proposals
(`create_donor_returns`) carry only the part to requesters. The part to needy branches is proposed in P2.

**Missing stock reads** (my call): a branch that is `down` with no HQ-copy fallback is neither needy nor a
donor for the item. It is flagged «رصيد غير متاح — مستبعد». A live branch with no stkbal row counts as 0
stock, as today.

**No-sales rules:** a no-sales requester keeps today's network-rate / seed rules (average over all other live
branches, non-sellers as 0). A no-sales branch that didn't ask gets nothing.

**Same-branch ISRs** merge into one branch quantity, as in «تجميعي» today. When the plan is split back per
ISR (per-ISR sheets, `origin_isr` on proposals), the older ISR is filled first (my call).

**One engine:** a single pure function computes the network plan for the selected requests. The screen, the
workbook's Python side, «طلبات واتساب», shortage lists and `create_donor_returns` all use it. The per-ISR
view becomes a **slice** of the network plan (that ISR's branch and items) instead of an independent plan.
This removes the double promise.

## 4. Workbook

«تجميعي» stays the sheet to act on. It keeps live formulas, so editing C4 / C5 / C6 re-plans the sheet.
- Roles and quantities are formulas:
  - needy = `need_T > 0`;
  - donor excess = `IF(requester OR need_T>0, 0, ROUNDDOWN(stock − cap_D))`.
  The allocation chain order is fixed at build time by `cover`, which no setting changes.
- Every branch block (not only requesters) gets «يستلم من الفروع / يستلم من الرئيسي / نقص (شراء)», plus a
  «الدور» cell and «توزيع مقترح» for needy branches.
- The totals group adds «احتياج غير مطلوب», «إجمالي الشراء (الشبكة)» and «متبقي بالرئيسي».
- «تجميعي» is built for every workbook, one request included (my call: one engine, one sheet to act on).
- Per-ISR sheets stay live: their allocation cells are formulas that reference that item's «تجميعي» cells
  (split oldest ISR first). They no longer compute their own allocation, so they can't promise the same
  stock twice.
- «ملخص» totals come from «تجميعي» only, and the C5 label is renamed.
- «الشرح» is rewritten for the new rules.
- `compile_items()` and the formulas stay in step, enforced by tests, as today.

## 5. Screen (/supply «تلبية طلبات الفروع»)

- The same numbers as the workbook: per item, requested need vs unrequested need, buy, and proposed
  distribution.
- The C5 label changes there too.
- No new write actions in this batch.

## 6. Phases

- **P1 (this batch):** the engine, the workbook, the screen numbers, help (AR + EN), and tests. Read-only, as
  the module is today.
- **P2 (after branch-transfer Stage 1 merges):** create the «توزيع مقترح» as proposals.
  - Either draft `TransferRequest`s (source_kind `isr_plan`) through the new two-person approval, or
    `IsrPush` HQ→branch proposals for HQ-sourced lines.
  - Nothing goes to SOFTECH without approval.
- `create_donor_returns` / `create_request_transfers` switch to the network plan in P1, but still create
  proposals only for requesting branches.

## 7. Non-goals / constraints

- No SOFTECH writes (the module stays read-only). No pricing / discount logic. No change to the demand
  engine's rates.
- Open purchase orders not yet received at HQ are not netted (no source today). The buy column says
  «قبل خصم أوامر الشراء المفتوحة».
- The purchase horizon (lead time, HQ safety stock) is not added. `T` is the only target.
- Items no branch requested are not added. The plan covers the items in the selected requests.

## 8. Approaches considered

- **A (chosen): one engine, live formulas, per-ISR sheets as slices.** It fixes both defects and keeps the
  editable settings.
- **B: static values workbook** (no formulas). It is simpler, but loses the re-plan-by-editing the owner uses.
- **C: an extra «احتياج الشبكة» sheet next to today's logic.** It is the least change, but leaves the wrong
  numbers in «تجميعي» and the double promise.

## 9. Left to the builder

- Column order inside branch blocks; colours (needy branches a third shade); exact Arabic wording of new
  headers (reviewed by the owner on the PR).
- Test fixtures: Cataflam's row from §1 as a golden case (buy 26 at D=1.25, T=0.8, basis recommended;
  buy 70 at T=1.25), plus D < T, a no-sales non-requester, a down branch, two ISRs of one branch, and an
  HQ-covers-all case.
