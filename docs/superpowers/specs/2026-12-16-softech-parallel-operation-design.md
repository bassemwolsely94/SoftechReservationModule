# SOFTECH parallel operation — more users through our system, no faults in SOFTECH

Date: 2026-12-16. Status: **DESIGN — awaiting owner approval.** Supersedes the same-day draft
"SOFTECH exit readiness" (option C), which the owner changed after reading it.

## 1. Why

- The owner intends to **renew the SOFTECH licence**. SOFTECH stays the **back end and front end**
  for the time being.
- SOFTECH limits **concurrent users per licence**. The owner wants **more active users**, working
  through **our system**, **in parallel with SOFTECH**, with **no faults or errors** in SOFTECH.
- Our system also carries the **extra features** SOFTECH cannot give.
- **Later**, the company leaves SOFTECH fully for **Odoo or similar pharmacy software**; our extra
  features may then need to work **inside that system**.

Why this works at all: SOFTECH's user cap is enforced by the SOFTECH **program** on each PC against
its licence file (`docs/softech-recovery/HANDOVER-database.md` §6). Our system talks to the
database directly over JDBC and is not counted. The only database ceiling is Sybase's
`number of user connections` per server (HQ 150, branches 25–80; 2–7 used on 2026-12-13).

## 2. Goals, non-goals, anti-goals

**Goals**

- G1. Staff can do **purchasing, transfers, returns and stock counts** entirely in our system, and
  the result in SOFTECH is **identical** to what the native SOFTECH screen would have produced —
  stock, cost, lots, counters, party balances, accounting rows.
- G2. **No double posting and no silent failure**: every write is idempotent, audited, recoverable,
  and switched off by default.
- G3. **Proof before use**: each writer is proven on a restored copy of SOFTECH, then watched every
  night by a parity check against SOFTECH's own figures.
- G4. Laid down now so the later move to Odoo is cheaper: a written rulebook of SOFTECH's behaviour
  for these workflows, and our features reaching SOFTECH through one connection layer.

**Non-goals (owner decisions)**

- **The indirect POS (`apps/pos_orders`) stays exactly as built**: pending order in our system,
  cashier settles in SOFTECH. No change to it, and no cashier settlement in our system.
- No emergency trading mode, no full SOFTECH replacement, no Odoo build now.
- No change to how SOFTECH's own screens work.

**Anti-goals**

- Any write on live SOFTECH from a writer not yet proven on the restored copy.
- Any test, probe or experiment run against live `SOFTECHDB9` or a live branch node.
- Wrong stock or money in SOFTECH caused by us, even briefly. A blocked document is acceptable;
  a wrong one is not.
- A writer that works only because of our assumptions. The 2026-12-16 logic audit showed several
  (e.g. insurance "add line" charging stock to the wrong item).

## 3. Constraints and facts

- **Recovered SOFTECH logic** (`…\Claude Development\Softech-Copycat\`): 738 tables, all 126
  triggers/procs decrypted (incl. `tr_stktrans`, `tr_stktransm`, `tr_lastdocnumbers`,
  `sp_expirytrans`), 6,714 embedded SQL statements, 690 DataWindow sources, ≈1,150 windows. Screen
  logic (PowerScript) is p-code only until the decompiler vendor pilot. Syntheses: `REBUILD-SPEC.md`,
  `POSTING-NUMBERING-ANALYSIS.md`, `POWERSCRIPT-POSTING-DECOMPILED.md` (save flows of `w_purchase`,
  `w_purchase_ret`, `w_fr22` retail return, `w_fs1` transfer, `w_stocktaking_fix`).
- **Posting facts (verified):** document key = (branchcode, doccode, docnumber, docdate); posting
  triggers are **INSERT-only** — any INSERT into `stktrans`/`stktransm` posts stock, an UPDATE
  re-posts nothing; trigger text differs by `ver_branch` (HQ vs node path); ASE binds one trigger per
  table per operation; qty 5 dp, money 2 dp.
- **Logic audit** `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md` (branch
  `claude/softech-logic-audit`, batch 1 already committed there: INS-1 guard, `node_identity_error`
  for purchase and 125 writes). Its findings PUR-1…8, T125-1…5, ISR-1…3 apply directly here.
- **Write-safety framework already in place:** `apps/tests/security/softech_write_manifest.py`,
  flags in `config/writers.py` (default OFF), dry-run default, `SOFTECH_READ_ONLY` kill switch,
  AuditLog, CLAUDE.md "stop and ask" rules (double posting, payment/checkout, pricing).
- **Restored copy — owner decisions:** a **paid Sybase ASE licence** and a **dedicated office
  server** (not this PC, not the VPS). `config/sybase.py` already has a `test` profile.
- **Not known yet:** which backup job runs and how often; whether the SOFTECH client opens against
  the restored copy (licence check); who keys in the native comparison documents.

### 3.1 Where each workflow stands (2026-12-16)

| Workflow | SOFTECH document | Our system today | Gap |
|---|---|---|---|
| Purchase | 10 (`w_purchase`) | `apps/invoices/writer.py`, flag `INVOICE_WRITER_ENABLED` off; audit PUR-1…8 open (PUR-1 fixed on the audit branch) | fixes, proof, switch-on |
| Purchase return | 120 (`w_purchase_ret`) | same writer, return path; PUR-4/PUR-6 | fixes, proof, switch-on |
| Transfer send | 125 (`w_fs1`) | `apps/transfers/writer.py` + `writer_125.py`, flag `TRANSFER_125_WRITER_ENABLED`; T125-1…5 | fixes (non-expiry items blocked today), proof, RPA cross-check |
| Transfer request | ISR (`stockisrm/stockisr`) | `apps/purchasing/isr_writer.py`; ISR-1/2 | fixes, proof |
| Transfer receive | 25 | **none** — receiving branch keys it in SOFTECH; `apps/transits` only mirrors and marks received | **new writer** |
| Customer return | 30 (`w_fr22`) | **none** — read only | **new writer** (touches refunds: §5.4) |
| Stock count | stock-taking adjustments (`w_stocktaking_fix`) | `apps/stockcount` sessions, snapshot, Excel; nothing posted | **new writer** |

## 4. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **1 (chosen)** | Our system writes the **final documents directly** into SOFTECH, replaying exactly what the native screen writes, proven on the restored copy, watched nightly, switched off until proven | Saves every seat for these workflows; highest risk, so it rests on the rulebook, the test server and the parity check |
| 2 | Our system writes drafts; a SOFTECH user per branch confirms them in SOFTECH | Lower risk, but still needs seats. **Used as the fallback for any workflow whose writer is not yet proven** |
| 3 | The existing RPA robot types documents into SOFTECH screens | Native, but uses a seat per robot and adds no users |

Owner decision: **1, in stages**; indirect POS untouched.

## 5. The design

### 5.1 Test server (foundation)

- Dedicated office server, paid Sybase ASE, distinct port (never 5000), loaded from the latest HQ
  full dump. Two databases on it: **reference copy** (refreshed per dump) and **scratch copy**
  (restored before each test session, thrown away after).
- Our tooling reaches it only through `config/sybase.py` profile `test`; every writer test refuses to
  run unless the connected server reports the test identity (same idea as `node_identity_error`).
- At least **one branch node dump** is restored too, because writers run on branch nodes and the
  trigger path differs by `ver_branch`. Which branch is the builder's choice (one with real purchase,
  transfer and count activity).

### 5.2 Rulebook for these workflows

- `docs/softech-rulebook/`, one file per workflow (purchase, purchase return, transfer send/request/
  receive, customer return, stock count) plus shared files: numbering (`lastdocnumbers`), stock
  ledger and cost price, expiry lots (`stkbalexpiry`, `sp_expirytrans`), party balances, accounting
  rows (`acctrans`/`sacctrans`), replication marks (`table_dumped`, `r3*`).
- Each rule: ID, plain statement, worked example with numbers, every table/column touched (header,
  lines, balances, lots, counters, party, accounting, replication queues), trigger/proc/screen
  responsible, evidence, confidence **V** (recovered SQL) / **T** (confirmed by native capture) /
  **I** (inferred) / **G** (needs source), and the parity test that checks it.
- **Native capture:** on the scratch copy, a staff member keys a set of documents in the real SOFTECH
  screen (normal, edge cases: non-expiry item, partial return, negative stock refusal, multi-lot,
  zero-cost item, ...). A capture script records every row changed in every table, before and after.
  That before/after is the **golden reference** each writer must reproduce exactly.
- SOFTECH's actual behaviour is recorded even where it looks wrong; such cases get a separate
  **"SOFTECH defect"** note. Writers reproduce SOFTECH, not our idea of correct.

### 5.3 Writer contract (every writer, existing and new)

1. **Plan, then write**: a pure plan step builds every row; a separate step executes it in one
   batch with `@err` accumulated and commit only if all statements succeeded (fixes PUR-3 pattern).
2. **Identity check** inside the batch: the connected database is the document's branch
   (`lastdocnumbers.ver_branch='1'` and branchcode match). No HQ fallback.
3. **Idempotency**: a stamp on the document (existing `vf2`/`RPA-<id>` patterns) looked up before
   every write, across **both** the direct writer and the RPA path; a lost commit reply is resolved
   by lookup, never by retry.
4. **Exact numerics**: Decimal end to end; 5 dp qty, money as SOFTECH stores it; no floats.
5. **Trigger refusals are definite failures** (e.g. raiserror 21100–21240, 22100–22160), not
   "unknown".
6. **Read-back** after commit: re-read header, lines, balances and lots and compare with the plan.
7. **Audit**: who, what, when, why, before/after, stamp; manifest entry; flag default OFF; dry run.
8. **Golden test**: the writer's output on the scratch copy matches the native capture for every
   case in 5.2, column for column (allowed differences listed: e.g. time stamps).

### 5.4 Stages

Each stage: rulebook files → native captures → fixes/build → golden tests pass on the scratch copy →
owner sign-off → switch on for **one branch** → 2 weeks of clean nightly parity → all branches.
Until a stage is live, staff use the **SOFTECH screen** for that workflow — no approach-2 draft
writer is built (the indirect POS is the only existing draft flow and stays as is).

| Stage | Scope | Notes |
|---|---|---|
| 0 | Test server, dump pipeline, capture script, parity check skeleton | Owner buys licence + server |
| 1 | **Purchase + purchase return** — audit fixes PUR-2…8, proof | Writer exists |
| 2 | **Transfer send (125) + request (ISR)** — T125-1…5, ISR-1/2, RPA cross-check, proof | Writer exists |
| 3 | **Transfer receive (25)** — new writer | Links to the 125 via `docnumber2`; `apps/transits` flow |
| 4 | **Stock count posting** — new writer from `apps/stockcount` sessions | Approval before posting (count adjustments change stock value) |
| 5 | **Customer return (30)** — new writer | Touches refunds and party balances. Per CLAUDE.md it is a payment/checkout-adjacent change: its detailed design returns to the owner before build |

### 5.5 Parity check (per document, then nightly)

- **What it compares:** document by document. For each document our writers posted, the rulebook
  gives the exact expected effect (header, lines, `stkbal` change, lots, cost, counters, party
  balance, accounting rows, replication marks). Parity checks SOFTECH's stored rows against that
  expectation. No comparison with "native documents of the same day" — native comparison happens
  once, in the golden tests on the scratch copy.
- **Where it reads:** read-only, small, indexed reads of **only our own documents** from the live
  branch node — at read-back (5.3 step 6), and again the next morning to catch late trigger or
  replication effects — plus the HQ replicated copy for the HQ-side effects. These are the same kind
  of reads our sync already does; no test, probe or experiment runs on live. Restoring every branch
  dump nightly is not needed.
- Any difference → that writer's **branch gate** is switched off automatically, admins are notified
  (counts and document keys only, no personal data), and the case is listed.

### 5.6 Gates

- The global flag in `config/writers.py` stays the master switch (OFF by default). Under it, a
  **per-branch, per-writer gate** stored in the database, changeable at runtime, every change
  audited (who, when, reason).
- An automatic job may **only switch a gate off**, never on. Switching on needs an admin, a written
  reason and, for the first time per branch, the owner sign-off from 5.4.

### 5.7 Later, prepared now (not built in these stages)

- **One SOFTECH connection layer:** new code reads and writes SOFTECH only through per-workflow
  service modules (no new raw table reads scattered in features), so the later move can swap SOFTECH
  for Odoo behind the same calls. Existing features move to it opportunistically, not as a project.
- **Full archive and data map** (the earlier option-C design, §5.3–5.4) remain the plan for the
  migration itself; the test server built here is their foundation.
- **"Embedded in Odoo"** — whether our features become Odoo modules or stay a separate system
  connected to Odoo — is decided when the destination is chosen.

## 6. Relationship to other threads

- **Logic audit branch** `claude/softech-logic-audit` — its batch 1 lands first; stages 1–2 take its
  remaining fix batches for purchase/125/ISR.
- **RPA** (`apps/rpa`) — stays as the approach-3 tool; must share the idempotency stamp lookup.
- **Copycat / decompiler pilot** — continues; source would upgrade **I/G** rules to **V**.
- **Licence renewal** — owner's action; worth confirming the renewed terms do not forbid other
  software from working on the database.

## 7. Decided vs left to the builder

**Owner decisions:** licence renewed, SOFTECH stays; more users via our system; approach 1 in
stages; indirect POS unchanged; scope = purchasing (+ returns), transfers (send, request, receive),
customer returns, stock counts; paid Sybase licence + dedicated office server; no emergency mode;
Odoo later.

**My calls (owner may override):** stage order in 5.4; one branch first then 2 weeks before all;
automatic flag-off on any parity difference; one branch node restored on the test server; customer
return last and back to the owner before build; SOFTECH connection layer for new code only.

**My calls after the second builder check:** parity is per document against the rulebook, read
from live nodes read-only for our own documents only (5.5); per-branch gates in the database under
the global flag, automatic switch-off only (5.6); fallback before a stage is live = the SOFTECH screen,
nothing built; **Sybase version** — current paid licences are ASE 16, so the copy is upgraded one way.
That is accepted because native captures and our writers run on the **same** copy, so the golden
comparison is like for like; the first live branch with per-document parity is the final proof on
12.5 production.

**Owner answers after the second builder check (2026-12-16):**

- **SOFTECH user on our documents:** each staff member gets their **own SOFTECH user code**, mapped to
  their login in our system (the `users_erpuser` cache already mirrors SOFTECH users). The writer
  stamps that code on every header/line where the native screen stamps the user; it **refuses** a
  document from a staff member with no mapped code. New codes are created by an admin in SOFTECH's
  own user screen (a normal app action; the licence cap counts concurrent logins, not codes —
  confirm against the renewed licence terms). User code is therefore **not** an allowed difference
  in the golden tests.
- **Stock count posting approval:** a **supervisor or an admin** approves before the count is posted;
  the person who submitted it cannot approve it (no self-approval, as in `apps/approvals`). No value
  threshold. What happens to sales/receipts between snapshot and posting follows SOFTECH's own
  stock-taking rule (rulebook).

**Still open (owner):** who keys the native captures (a staff member who knows the screens, a few
hours a week in stages 1–5); whether the SOFTECH client opens against the restored copy — tried in
stage 0; if it cannot, rules stay **V/I**, golden references come from recovered SQL only, and the
owner decides whether that is enough to switch a writer on.

**Left to the builder:** capture script design, parity report format, test case list per workflow,
module layout, scheduling, which branch goes first.
