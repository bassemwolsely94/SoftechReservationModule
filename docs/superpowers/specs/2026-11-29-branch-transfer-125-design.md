# Branch transfers into SOFTECH: «تجهيز التحويل» screen + direct doc-125 writer + robot

**Status:** design approved in conversation 2026-11-29, written up for approval. Nothing built.
**Owner decisions:** 2026-11-28 / 2026-11-29 (listed in §4).

## 1. Why

Overstocked branches must supply other branches, and nobody should have to retype lists into SOFTECH.

The first tool for this was an ISR (طلب توريد) written by our system. On 2026-11-28 the owner trialled
it from branch 150 (IsrPush #35, SOFTECH ISR 2615078, three items):
- the branch **sees** the ISR in «طلب توريد أصناف»;
- **importing** it into «إذن صرف لفرع» (doc 125) is refused: «هذا الإختيار متاح فقط من الفرع الرئيسي !!».

So an ISR helps only when **HQ** ships. When a **branch** ships, the goods need another way into its doc 125.
That covers the first leg of every two-leg transfer, and the التوزيعة feeder.

## 2. What we're building

One screen, **«تجهيز التحويل»**:
- It starts from any recommended transfer: التوزيعة plan, WhatsApp request, shortage list, the engine's
  transfer pairs, or a transfer request a staff member raised.
- A person edits the items, quantities and lots, against **live stock**.
- A **second** person approves.
- The approver sends it to SOFTECH one of two ways:
  1. **Write directly:** a new doc-125 writer creates the «إذن صرف لفرع» in the sending branch's database.
  2. **Robot types it:** the existing SOFTECH screen robot (apps/rpa) fills the إذن صرف screen at the
     branch, the person checks it and presses save.

  Either way, our system then confirms the document landed and follows it to receipt.

## 3. Goals, non-goals, anti-goals

**Goals**
- Every branch-shipped transfer reaches SOFTECH without retyping.
- Two people on every transfer; the preparer can never approve.
- What is sent matches what the branch really holds: live stock and real lots.
- One record per transfer, from recommendation to receipt, auditable.
- Nothing is counted twice: the supply engine and التوزيعة see open transfers as committed stock.

**Non-goals**
- Writing the receipt (doc 25). The receiving branch records it in SOFTECH as today.
- Cancelling a written 125 from our system. Cancelling stays a SOFTECH action within its own window;
  our system shows the document and records the cancellation it reads back.
- Changing how HQ-shipped goods work. They stay ISRs, which HQ imports (proven by #29).
- Retiring DataLoad, or the manual typing path.

**Anti-goals** (a failure even if it "works")
- A 125 written twice for one transfer, or written for stock the branch no longer has.
- Stock leaving a branch without the second person's approval.
- A 125 lacking the lot / expiry detail SOFTECH would have recorded through its own screen.
- Pharmacists or salespeople able to approve, or a manager approving another branch's stock.

## 4. Decisions (owner)

| # | Decision | Date |
|---|---|---|
| D1 | Every path is available: (a) transfer request, (b) robot, (c) the ISR as a pick list. Which one is used depends on the request and the user's role. | 11-29 |
| D2 | NEW: a **direct doc-125 writer**. Our system writes the «إذن صرف لفرع» into SOFTECH's database the way it writes ISRs: built from a copy of a real 125, proven by a rollback test first. This **reverses** the 2026-11-16 robot-design non-goal of «no new direct SQL write». | 11-29 |
| D3 | The robot path must be fully usable too (robot Stage 2: real save). | 11-29 |
| D4 | **Two people**: the preparer can never approve. | 11-29 |
| D5 | **Approvers**: the sending branch's **مدير صيدلية** (only for transfers leaving their own branch), plus **purchasing, admins and QA** (any branch). | 11-29 |
| D6 | **Preparers**: supervisors, pharmacists and salespersons (prepare, never approve), plus every approver role. Pharmacists and salespersons may also raise a طلب تحويل. | 11-29 |
| D7 | **«مدير صيدلية» = SOFTECH user group 11.** No new app role. A manager approves only when their **home branch in our system** and their **SOFTECH branch** agree; if either is missing or they differ → no approval until fixed. | 11-29 |
| D8 | **Route per branch pair** (direct branch → branch, or through HQ) is decided per pair by distance. The owner fills a route table. | 11-29 |
| D9 | Order of approaches: **A — build on the transfers module** (one record type for every branch-shipped transfer). | 11-29 |
| D10 | **The 125 is written only after a third step at the sending branch:** someone there picks the goods and presses «تم التجهيز». They may lower a line (never raise one). Approval says what may go; the branch confirms what actually went. | 11-29 |
| D11 | **Strips are allowed** where the item is sold in strips; otherwise whole packs. | 11-29 |

Facts behind D7 (office data 2026-11-29):
- Group 11 has 10 active SOFTECH users; 9 have accounts here, all with app role «salesperson».
- Their SOFTECH branches: 140 ×3, 170 ×2, 160, 100, and 3 with −1. Two have no home branch here.
- **Branches 130 and 150 have no مدير صيدلية**, so only purchasing / admin / QA can approve their outgoing
  transfers until someone is added to group 11.

## 5. Approaches considered

- **A. Build on the transfers module — chosen.**
  - Extend `transfers.TransferRequest` into the one record for every branch-shipped transfer.
  - It reuses: the module branches already use; the SOFTECH document-number check
    (`transfers/erp_matcher.py`); the supply engine's committed-stock count
    (`supply/engine/commitments.py` already reads open, undispatched requests); and the transits mirror
    for receipt.
  - Cost: the module grows, and its current screens must keep working.
- **B. A new «branch issue» record inside apps/rpa.** It reuses the robot's four-eyes and verifier, but runs
  alongside transfer requests. The engine, التوزيعة and the transfers screen would all need teaching
  about it, which is duplicate logic (project rule 6). Rejected.
- **C. Stretch IsrPush to carry 125s.** It reuses the ISR approve/push guards, but an ISR is a request while
  a 125 moves stock and carries lots; mixing them confuses both. Rejected.

## 6. How it works

### 6.1 The record

`TransferRequest` stays the record. It gains:
- **Lot lines:** per item, one or more lines of (lot / expiry, store, qty). The existing
  `TransferRequestItem` keeps the item and total; a child line holds the lot split.
- **Prepared by / approved by** (two different people, enforced on the server) plus timestamps. The
  existing `reviewed_by` is the approver.
- **Vehicle:** `direct` | `robot` | `manual` (the person types the 125 and enters its number — today's flow).
  Chosen by the approver.
- **Source link:** a generic reference to what produced it (distribution `PlannedMove`, WhatsApp
  `BranchRequestLine`, shortage list, engine pair, raised by a person). The source is marked
  «issued» once the 125 is verified.
- **SOFTECH result:** the written / verified 125 document number, plus a write attempt key (§6.5).

Existing statuses stay. These are added (D10):
- `approved` → **`packed`**: someone at the sending branch confirms «تم التجهيز», lowering lines if
  something is missing, never raising one → **`writing`** (claimed by the writer or the robot) →
  `sent_to_erp` (verified in SOFTECH) → `completed` (receipt seen).
- **`write_failed`**: needs a person; it can be retried only after a read-back confirms nothing landed.
- A packed transfer lowered to zero lines is closed as «لم يُرسل شيء», with the reason.

Each lot line carries a **unit**: `pack`, or `strip` only when the item is sold in strips (D11; strips per
pack read from the item, as `supply/branch_requests.strips_per_pack` and the POS writer already do). The
written quantity follows SOFTECH's own rule for part packs: `transqty = round(strips / packqty, 5)`,
confirmed by the S0 probe.

### 6.2 Who can do what (server-enforced)

| Action | Who |
|---|---|
| Raise a request | pharmacist, salesperson, supervisor, and every approver role (own branch for branch roles) |
| Prepare (edit lines, lots) | supervisor, pharmacist, salesperson, and every approver role |
| Approve | group-11 manager of the **sending** branch (D7 agreement rule); purchasing; admin; quality_manager. **Never the preparer.** |
| Choose the vehicle | the approver, at approval |
| Confirm «تم التجهيز» (lower lines only), which triggers the write / robot job | any active staff member whose home branch is the **sending** branch (pharmacist, salesperson, supervisor, manager), or purchasing / admin on the branch's behalf. The preparer may do it too; the two-person rule is preparer ≠ approver. |
| Edit the route table | purchasing, admin |

**Consequence for today's screen:** the existing approve action allows «sending-branch staff or
supervisors» (`_can_supply_side`). It narrows to the approver rule above. Pharmacists and supervisors who
approve today lose that button. The owner accepted this (one record type, one rule).

Group 11 is read the way supply groups are (`apps/purchasing/access.py`): a setting (for example
`TRANSFER_APPROVER_ERP_GROUPS='11'`), refreshed on the nightly user sync. Removal in SOFTECH removes the
right.

### 6.3 The screen «تجهيز التحويل»

```
┌ تجهيز التحويل #TR-1234 · من عين شمس (150) ← إلى النزهة (130) · المسار: مباشر (جدول المسارات)
│ المصدر: خطة التوزيعة #12 · أعدّه: 1776 · Carol · الحالة: بانتظار الاعتماد
├────────────────────────────────────────────────────────────────────────────────────
│ الصنف            │ الكمية │ التشغيلة / الصلاحية     │ رصيد المصدر (لحظي) │ رصيد المستلم │ بيع المستلم/ش │ بالطريق │
│ BRUFEN 100 SYR   │   3    │ 1103 · 05/2027 (3)      │ 42                 │ 0            │ 4.2           │ 0       │
│ D-OXYGEN DROPS   │   5    │ 2201 · 02/2027 (4)      │ 44                 │ 1            │ 2.0           │ 0       │
│                  │        │ 2207 · 09/2027 (1)      │                    │              │               │         │
├────────────────────────────────────────────────────────────────────────────────────
│ before approval:  [⟳ تحديث الأرصدة]  [اعتماد ← كتابة في سوفتك] [اعتماد ← الروبوت] [اعتماد ← إدخال يدوي]  [رفض] [يحتاج تعديل]
│ after approval, at the sending branch:  qty cells can only go DOWN ·  [✓ تم التجهيز ← كتابة / الروبوت]
```

- **Live stock** = the sending branch's stock read now, from its own server where reachable, else server
  100's copy with the «as of» time shown. The receiving branch's stock, sales rate and goods on the way
  come from our synced copies.
- **Lots** are filled **nearest expiry first** from our lot copy (`batches.StockExpiryBalance`, the
  `stkbalexpiry` mirror). This matches SOFTECH's own «Expiry Optimizer». The preparer can change a lot. A
  quantity bigger than one lot splits into one line per lot. **Store 110 is never offered**; quarantine
  stores (102/103/105) only when explicitly picked.
- A line asking for more than live stock (or the lot's live balance) is refused on save and on approval.
- Calm UI: inline, no modal for common actions; sortable grid; keyboard (useGridKeyboard).

### 6.4 Route table

A small table (branch pair → `direct` | `via_hq`), filled by the owner per pair (D8).
- **direct:** one TransferRequest from the sending branch to the receiving branch.
- **via_hq:** one TransferRequest from the sending branch to HQ (its 125 goes to HQ), then the HQ → branch
  ISR, pushed only after HQ receives (the receipt rule already on main, `isr_guards.receipt_status`).
- **An unset pair** is treated as `via_hq` (today's behaviour) and shown as «لم يُحدَّد المسار» so the
  owner fills it. *(Builder's call, marked.)*

### 6.5 Vehicle 1: the direct doc-125 writer

New module `apps/transfers/writer_125.py`, built the way the existing SOFTECH writers are
(`apps/invoices/writer.py`, `apps/purchasing/isr_writer.py`):

1. **Golden template first.** Read a real native 125 and its lines (and the matching 25 at the receiver)
   from SOFTECH, read-only. Then run a **rollback probe**: the real insert in one transaction, read back,
   compare every column to the native document, ROLLBACK. Nothing goes live until the probe matches. This
   answers how SOFTECH stores:
   - docnumber per (branch, doctype);
   - store codes;
   - the lot / expiry columns, including whether `stkbalexpiry` is moved by a trigger or must be written;
   - packs vs strips (`transqty`);
   - the receiving-branch fields the 25 later links to (`docnumber2`).
2. **Write** on the **sending branch's own server**, one transaction: allocate the docnumber under a lock
   (as the ISR writer does), insert header + lines, read back, commit only if the counts match. Avoid the
   chained-mode trigger trap the stktrans writers already handle (`sp_expirytrans`).
3. **Never twice:**
   - a pg advisory lock per TransferRequest;
   - a status re-read inside the lock;
   - a write attempt key stored on the record and in the SOFTECH document (in a reference field the probe
     identifies), so a retry after an unclear failure first **looks for the document** and adopts it
     instead of writing again;
   - an `approved` → `writing` claim that only one worker wins.
4. **Runs only from `packed`** (D10). Re-check at write time: live stock and lot balance on the sending
   branch's server. If any line no longer fits → refuse, back to the packer (who may lower it) or the
   approver, nothing written.
5. **Gate:** switch `TRANSFER_125_WRITER_ENABLED` in `config/writers.py`, default **OFF**, writer instance
   only. Dry-run (plan + review, no insert) is the default. Registered in
   `apps/tests/security/softech_write_manifest.py`.
6. **Audit:** `core.softech_audit.audit_softech_write`: who prepared, who approved, before/after stock per
   line, the docnumber, the vehicle.

### 6.6 Vehicle 2: the robot

- «تم التجهيز» on a transfer whose vehicle is «robot» creates an `RpaJob` for screen 125 with
  `source_kind='reshuffle'` and `source_ref` = the TransferRequest. Its lines are the packed lot lines.
- The existing robot flow does the rest: claim, type, the person checks and presses save, verify by
  reading SOFTECH back. On verify, the TransferRequest moves to `sent_to_erp` with the docnumber.
- **Robot Stage 2** (real save) must be finished. Open items from its own spec:
  - record the save keys and the reference field with the owner;
  - the device / network zone limit;
  - recipe key-cell form;
  - packs vs strips;
  - lines split by expiry.
- The robot's four-eyes (importer ≠ approver) is satisfied by D4. The writer and the robot honour each
  other's states: a transfer the robot has claimed can't be written, and vice versa.

### 6.7 Vehicle 3: manual, and the ISR as a pick list

- **Manual:** today's flow. The branch types the 125 and enters its number; `erp_matcher` verifies it.
- **ISR pick list:** only where HQ ships (HQ → branch ISR, HQ imports it). For a branch-shipped transfer,
  the printable «تجهيز التحويل» sheet replaces the branch ISR. No more branch → HQ ISRs are generated.

### 6.8 After it lands

- **Verified 125** → TransferRequest `sent_to_erp`, source marked «issued». The committed-stock count stops
  counting it as a request; the shared in-transit rule counts it as on the way.
- **Receipt (25)** seen through the transits mirror → `completed`. For `via_hq` routes, that receipt
  releases the HQ → branch ISR (rule already on main).
- A 125 cancelled in SOFTECH (read back) → `cancelled`, with the reason, and the source returns to
  «planned».

### 6.9 Changes to the generators

- **التوزيعة plan generation:** branch-sourced moves now create TransferRequests (one per sending branch
  per route, per the route table). The «branch → HQ ISR» feeder is no longer generated. HQ «جاهز الآن»
  stays an ISR. The «بعد الاستلام من S» HQ ISR is created only on `via_hq` routes, linked to the
  TransferRequest leg instead of an IsrPush feeder.
- **WhatsApp / shortage-list transfers and engine pairs:** same split.

## 7. Constraints

- Project rules: SOFTECH writes registered, flag OFF by default, dry run, idempotent, audited.
  Server-side permissions. Backend owns the rules. Calm UI.
- Security definition of done:
  - module access mapping for any new prefix (transfers already mapped);
  - branch scope via `core/branch_scope` (transfers are branch-level);
  - canary-buildable models;
  - exports via `core/export_safety`;
  - perf budget rows for new list endpoints;
  - help in Arabic + English for the new screen and statuses, with updated dates.
- Run tests one at a time on the office PC (memory limits); the root folder stays on main; merges go
  through the coordinator session.
- SOFTECH reads only through `config/sybase.py`.

## 8. Staging (proposed)

1. **S0 — golden template + rollback probe** of a native 125 (read-only, then insert + rollback). It
   produces the field mapping and answers §6.5.1. No product code depends on guesses.
2. **S1 — the record and rules:** TransferRequest extensions, lot lines with pack / strip units, the
   approver / preparer rule (D4–D7), the packing step (D10), route table, the «تجهيز التحويل» screen with
   live stock and lots, manual vehicle. Help. Tests.
3. **S2 — the direct writer**, switch OFF, dry run on screen; first live write on one small transfer with
   the owner.
4. **S3 — robot Stage 2** for screen 125, wired to TransferRequests.
5. **S4 — generators:** التوزيعة / WhatsApp / shortage / engine pairs create TransferRequests per the route
   table; branch → HQ ISR generation removed.

## 9. Left to the builder

- Exact model and field names; migrations with server defaults.
- How the live-stock read falls back when a branch server is down (reuse the ISR-fulfilment fallback to
  server 100's copy, with the «as of» time).
- The grid layout details, keyboard, and sorting (house conventions).
- How old transfer requests in flight are migrated (they keep their current status; the new rules apply
  to new approvals).
