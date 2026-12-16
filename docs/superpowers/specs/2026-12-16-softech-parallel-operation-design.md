# SOFTECH parallel operation — more users through our system, no faults in SOFTECH
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Date: 2026-12-16. Status: **DESIGN — awaiting owner approval.** Supersedes the same-day draft
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
"SOFTECH exit readiness" (option C), which the owner changed after reading it.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 1. Why
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- The owner intends to **renew the SOFTECH licence**. SOFTECH stays the **back end and front end**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  for the time being.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- SOFTECH limits **concurrent users per licence**. The owner wants **more active users**, working
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  through **our system**, **in parallel with SOFTECH**, with **no faults or errors** in SOFTECH.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Our system also carries the **extra features** SOFTECH cannot give.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Later**, the company leaves SOFTECH fully for **Odoo or similar pharmacy software**; our extra
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  features may then need to work **inside that system**.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Why this works at all: SOFTECH's user cap is enforced by the SOFTECH **program** on each PC against
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
its licence file (`docs/softech-recovery/HANDOVER-database.md` §6). Our system talks to the
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
database directly over JDBC and is not counted. The only database ceiling is Sybase's
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
`number of user connections` per server (HQ 150, branches 25–80; 2–7 used on 2026-12-13).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 2. Goals, non-goals, anti-goals
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Goals**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- G1. Staff can do **purchasing, transfers, returns and stock counts** entirely in our system, and
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  the result in SOFTECH is **identical** to what the native SOFTECH screen would have produced —
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  stock, cost, lots, counters, party balances, accounting rows.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- G2. **No double posting and no silent failure**: every write is idempotent, audited, recoverable,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  and switched off by default.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- G3. **Proof before use**: each writer is proven on a restored copy of SOFTECH, then watched every
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  night by a parity check against SOFTECH's own figures.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- G4. Laid down now so the later move to Odoo is cheaper: a written rulebook of SOFTECH's behaviour
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  for these workflows, and our features reaching SOFTECH through one connection layer.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Non-goals (owner decisions)**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **The indirect POS (`apps/pos_orders`) stays exactly as built**: pending order in our system,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  cashier settles in SOFTECH. No change to it, and no cashier settlement in our system.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- No emergency trading mode, no full SOFTECH replacement, no Odoo build now.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- No change to how SOFTECH's own screens work.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Anti-goals**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Any write on live SOFTECH from a writer not yet proven on the restored copy.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Any test, probe or experiment run against live `SOFTECHDB9` or a live branch node.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Wrong stock or money in SOFTECH caused by us, even briefly. A blocked document is acceptable;
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  a wrong one is not.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- A writer that works only because of our assumptions. The 2026-12-16 logic audit showed several
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  (e.g. insurance "add line" charging stock to the wrong item).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 3. Constraints and facts
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Recovered SOFTECH logic** (`…\Claude Development\Softech-Copycat\`): 738 tables, all 126
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  triggers/procs decrypted (incl. `tr_stktrans`, `tr_stktransm`, `tr_lastdocnumbers`,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  `sp_expirytrans`), 6,714 embedded SQL statements, 690 DataWindow sources, ≈1,150 windows. Screen
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  logic (PowerScript) is p-code only until the decompiler vendor pilot. Syntheses: `REBUILD-SPEC.md`,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  `POSTING-NUMBERING-ANALYSIS.md`, `POWERSCRIPT-POSTING-DECOMPILED.md` (save flows of `w_purchase`,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  `w_purchase_ret`, `w_fr22` retail return, `w_fs1` transfer, `w_stocktaking_fix`).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Posting facts (verified):** document key = (branchcode, doccode, docnumber, docdate); posting
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  triggers are **INSERT-only** — any INSERT into `stktrans`/`stktransm` posts stock, an UPDATE
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  re-posts nothing; trigger text differs by `ver_branch` (HQ vs node path); ASE binds one trigger per
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  table per operation; qty 5 dp, money 2 dp.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Logic audit** `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md` (branch
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  `claude/softech-logic-audit`, batch 1 already committed there: INS-1 guard, `node_identity_error`
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  for purchase and 125 writes). Its findings PUR-1…8, T125-1…5, ISR-1…3 apply directly here.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Write-safety framework already in place:** `apps/tests/security/softech_write_manifest.py`,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  flags in `config/writers.py` (default OFF), dry-run default, `SOFTECH_READ_ONLY` kill switch,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  AuditLog, CLAUDE.md "stop and ask" rules (double posting, payment/checkout, pricing).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Restored copy — owner decisions:** a **paid Sybase ASE licence** and a **dedicated office
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  server** (not this PC, not the VPS). `config/sybase.py` already has a `test` profile.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Not known yet:** which backup job runs and how often; whether the SOFTECH client opens against
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  the restored copy (licence check); who keys in the native comparison documents.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 3.1 Where each workflow stands (2026-12-16)
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Workflow | SOFTECH document | Our system today | Gap |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
|---|---|---|---|
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Purchase | 10 (`w_purchase`) | `apps/invoices/writer.py`, flag `INVOICE_WRITER_ENABLED` off; audit PUR-1…8 open (PUR-1 fixed on the audit branch) | fixes, proof, switch-on |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Purchase return | 120 (`w_purchase_ret`) | same writer, return path; PUR-4/PUR-6 | fixes, proof, switch-on |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Transfer send | 125 (`w_fs1`) | `apps/transfers/writer.py` + `writer_125.py`, flag `TRANSFER_125_WRITER_ENABLED`; T125-1…5 | fixes (non-expiry items blocked today), proof, RPA cross-check |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Transfer request | ISR (`stockisrm/stockisr`) | `apps/purchasing/isr_writer.py`; ISR-1/2 | fixes, proof |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Transfer receive | 25 | **none** — receiving branch keys it in SOFTECH; `apps/transits` only mirrors and marks received | **new writer** |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Customer return | 30 (`w_fr22`) | **none** — read only | **new writer** (touches refunds: §5.4) |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Stock count | stock-taking adjustments (`w_stocktaking_fix`) | `apps/stockcount` sessions, snapshot, Excel; nothing posted | **new writer** |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 4. Approaches considered
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| | Approach | Trade-off |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
|---|---|---|
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| **1 (chosen)** | Our system writes the **final documents directly** into SOFTECH, replaying exactly what the native screen writes, proven on the restored copy, watched nightly, switched off until proven | Saves every seat for these workflows; highest risk, so it rests on the rulebook, the test server and the parity check |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 2 | Our system writes drafts; a SOFTECH user per branch confirms them in SOFTECH | Lower risk, but still needs seats. **Used as the fallback for any workflow whose writer is not yet proven** |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 3 | The existing RPA robot types documents into SOFTECH screens | Native, but uses a seat per robot and adds no users |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Owner decision: **1, in stages**; indirect POS untouched.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 5. The design
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.1 Test server (foundation)
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Dedicated office server, paid Sybase ASE, distinct port (never 5000), loaded from the latest HQ
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  full dump. Two databases on it: **reference copy** (refreshed per dump) and **scratch copy**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  (restored before each test session, thrown away after).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Our tooling reaches it only through `config/sybase.py` profile `test`; every writer test refuses to
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  run unless the connected server reports the test identity (same idea as `node_identity_error`).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- At least **one branch node dump** is restored too, because writers run on branch nodes and the
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  trigger path differs by `ver_branch`. Which branch is the builder's choice (one with real purchase,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  transfer and count activity).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.2 Rulebook for these workflows
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- `docs/softech-rulebook/`, one file per workflow (purchase, purchase return, transfer send/request/
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  receive, customer return, stock count) plus shared files: numbering (`lastdocnumbers`), stock
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  ledger and cost price, expiry lots (`stkbalexpiry`, `sp_expirytrans`), party balances, accounting
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  rows (`acctrans`/`sacctrans`), replication marks (`table_dumped`, `r3*`).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Each rule: ID, plain statement, worked example with numbers, every table/column touched (header,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  lines, balances, lots, counters, party, accounting, replication queues), trigger/proc/screen
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  responsible, evidence, confidence **V** (recovered SQL) / **T** (confirmed by native capture) /
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  **I** (inferred) / **G** (needs source), and the parity test that checks it.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Native capture:** on the scratch copy, a staff member keys a set of documents in the real SOFTECH
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  screen (normal, edge cases: non-expiry item, partial return, negative stock refusal, multi-lot,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  zero-cost item, ...). A capture script records every row changed in every table, before and after.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  That before/after is the **golden reference** each writer must reproduce exactly.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- SOFTECH's actual behaviour is recorded even where it looks wrong; such cases get a separate
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  **"SOFTECH defect"** note. Writers reproduce SOFTECH, not our idea of correct.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.3 Writer contract (every writer, existing and new)
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
1. **Plan, then write**: a pure plan step builds every row; a separate step executes it in one
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   batch with `@err` accumulated and commit only if all statements succeeded (fixes PUR-3 pattern).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
2. **Identity check** inside the batch: the connected database is the document's branch
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   (`lastdocnumbers.ver_branch='1'` and branchcode match). No HQ fallback.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
3. **Idempotency**: a stamp on the document (existing `vf2`/`RPA-<id>` patterns) looked up before
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   every write, across **both** the direct writer and the RPA path; a lost commit reply is resolved
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   by lookup, never by retry.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
4. **Exact numerics**: Decimal end to end; 5 dp qty, money as SOFTECH stores it; no floats.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
5. **Trigger refusals are definite failures** (e.g. raiserror 21100–21240, 22100–22160), not
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   "unknown".
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
6. **Read-back** after commit: re-read header, lines, balances and lots and compare with the plan.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
7. **Audit**: who, what, when, why, before/after, stamp; manifest entry; flag default OFF; dry run.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
8. **Golden test**: the writer's output on the scratch copy matches the native capture for every
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
   case in 5.2, column for column (allowed differences listed: e.g. time stamps).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.4 Stages
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Each stage: rulebook files → native captures → fixes/build → golden tests pass on the scratch copy →
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
owner sign-off → switch on for **one branch** → 2 weeks of clean nightly parity → all branches.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Until a stage is live, staff use the **SOFTECH screen** for that workflow — no approach-2 draft
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
writer is built (the indirect POS is the only existing draft flow and stays as is).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| Stage | Scope | Notes |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
|---|---|---|
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 0 | Test server, dump pipeline, capture script, parity check skeleton | Owner buys licence + server |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 1 | **Purchase + purchase return** — audit fixes PUR-2…8, proof | Writer exists |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 2 | **Transfer send (125) + request (ISR)** — T125-1…5, ISR-1/2, RPA cross-check, proof | Writer exists |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 3 | **Transfer receive (25)** — new writer | Links to the 125 via `docnumber2`; `apps/transits` flow |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 4 | **Stock count posting** — new writer from `apps/stockcount` sessions | Approval before posting (count adjustments change stock value) |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
| 5 | **Customer return (30)** — new writer | Touches refunds and party balances. Per CLAUDE.md it is a payment/checkout-adjacent change: its detailed design returns to the owner before build |
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.5 Parity check (per document, then nightly)
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **What it compares:** document by document. For each document our writers posted, the rulebook
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  gives the exact expected effect (header, lines, `stkbal` change, lots, cost, counters, party
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  balance, accounting rows, replication marks). Parity checks SOFTECH's stored rows against that
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  expectation. No comparison with "native documents of the same day" — native comparison happens
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  once, in the golden tests on the scratch copy.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Where it reads:** read-only, small, indexed reads of **only our own documents** from the live
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  branch node — at read-back (5.3 step 6), and again the next morning to catch late trigger or
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  replication effects — plus the HQ replicated copy for the HQ-side effects. These are the same kind
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  of reads our sync already does; no test, probe or experiment runs on live. Restoring every branch
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  dump nightly is not needed.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- Any difference → that writer's **branch gate** is switched off automatically, admins are notified
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  (counts and document keys only, no personal data), and the case is listed.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.6 Gates
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- The global flag in `config/writers.py` stays the master switch (OFF by default). Under it, a
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  **per-branch, per-writer gate** stored in the database, changeable at runtime, every change
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  audited (who, when, reason).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- An automatic job may **only switch a gate off**, never on. Switching on needs an admin, a written
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  reason and, for the first time per branch, the owner sign-off from 5.4.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
### 5.7 Later, prepared now (not built in these stages)
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **One SOFTECH connection layer:** new code reads and writes SOFTECH only through per-workflow
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  service modules (no new raw table reads scattered in features), so the later move can swap SOFTECH
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  for Odoo behind the same calls. Existing features move to it opportunistically, not as a project.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Full archive and data map** (the earlier option-C design, §5.3–5.4) remain the plan for the
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  migration itself; the test server built here is their foundation.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **"Embedded in Odoo"** — whether our features become Odoo modules or stay a separate system
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  connected to Odoo — is decided when the destination is chosen.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 6. Relationship to other threads
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Logic audit branch** `claude/softech-logic-audit` — its batch 1 lands first; stages 1–2 take its
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  remaining fix batches for purchase/125/ISR.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **RPA** (`apps/rpa`) — stays as the approach-3 tool; must share the idempotency stamp lookup.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Copycat / decompiler pilot** — continues; source would upgrade **I/G** rules to **V**.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Licence renewal** — owner's action; worth confirming the renewed terms do not forbid other
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  software from working on the database.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
## 7. Decided vs left to the builder
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Owner decisions:** licence renewed, SOFTECH stays; more users via our system; approach 1 in
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
stages; indirect POS unchanged; scope = purchasing (+ returns), transfers (send, request, receive),
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
customer returns, stock counts; paid Sybase licence + dedicated office server; no emergency mode;
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
Odoo later.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**My calls (owner may override):** stage order in 5.4; one branch first then 2 weeks before all;
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
automatic flag-off on any parity difference; one branch node restored on the test server; customer
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
return last and back to the owner before build; SOFTECH connection layer for new code only.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**My calls after the second builder check:** parity is per document against the rulebook, read
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
from live nodes read-only for our own documents only (5.5); per-branch gates in the database under
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
the global flag, automatic switch-off only (5.6); fallback before a stage is live = the SOFTECH screen,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
nothing built; **Sybase version** — current paid licences are ASE 16, so the copy is upgraded one way.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
That is accepted because native captures and our writers run on the **same** copy, so the golden
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
comparison is like for like; the first live branch with per-document parity is the final proof on
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
12.5 production.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Owner answers after the second builder check (2026-12-16):**
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **SOFTECH user on our documents:** each staff member gets their **own SOFTECH user code**, mapped to
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  their login in our system (the `users_erpuser` cache already mirrors SOFTECH users). The writer
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  stamps that code on every header/line where the native screen stamps the user; it **refuses** a
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  document from a staff member with no mapped code. New codes are created by an admin in SOFTECH's
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  own user screen (a normal app action; the licence cap counts concurrent logins, not codes —
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  confirm against the renewed licence terms). User code is therefore **not** an allowed difference
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  in the golden tests.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
- **Stock count posting approval:** a **supervisor or an admin** approves before the count is posted;
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  the person who submitted it cannot approve it (no self-approval, as in `apps/approvals`). No value
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  threshold. What happens to sales/receipts between snapshot and posting follows SOFTECH's own
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
  stock-taking rule (rulebook).
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Still open (owner):** who keys the native captures (a staff member who knows the screens, a few
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
hours a week in stages 1–5); whether the SOFTECH client opens against the restored copy — tried in
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
stage 0; if it cannot, rules stay **V/I**, golden references come from recovered SQL only, and the
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
owner decides whether that is enough to switch a writer on.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/

llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
**Left to the builder:** capture script design, parity report format, test case list per workflow,
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
module layout, scheduling, which branch goes first.
llowed differences listed: e.g. time stamps, user code)/s/time stamps, user code)/time stamps)/
