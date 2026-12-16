# SOFTECH exit readiness — rulebook, full archive, shared data map, parity checker

Date: 2026-12-16. Status: **DESIGN — awaiting owner approval.** Nothing here writes to SOFTECH.

## 1. Why

The owner wants to be ready to leave SOFTECH, for three reasons (owner's words, summarised):

1. **Risk of losing SOFTECH** — no maintainer, and the licence service / signing key sits on the late
   developer's IONOS account (`docs/softech-recovery/HANDOVER.md`, `OWN-STACK-REKEY-ROADMAP.md`).
2. **Features SOFTECH cannot give.**
3. **SOFTECH's old structure cannot keep up**; the owner intends to migrate later — either to **Odoo**
   or to **our own pharmacy system** (this repo, going live on the VPS soon). **Which one is not
   decided yet** (owner chose "decide later", option C).

So everything SOFTECH does — its logic, transactions, structures and workflows — must be **fully
studied, written down and planned** before the VPS go-live, and the parts needed whatever the
destination must be **built** (or ready to build), so a migration can start whenever the owner decides.

## 2. Goals, non-goals, anti-goals

**Goals**

- G1. **SOFTECH rulebook** — every document type, numbering sequence, posting rule, trigger, stored
  procedure, stock/cost calculation, party-balance update, accounting entry, report formula and screen
  workflow, written in plain business terms, each rule with its evidence and a confidence mark.
  Destination-neutral: an Odoo partner or our own team can build from it.
- G2. **Full data archive** — every SOFTECH table that holds business data copied into PostgreSQL,
  with history, refreshed daily, so the data survives if SOFTECH dies and every migration starts here.
- G3. **Shared data map** — one neutral model of items, customers, suppliers, branches/stores,
  documents, stock, payments and accounts, with each SOFTECH field mapped onto it (and, later, onto
  the chosen destination).
- G4. **Parity checker** — recomputes SOFTECH's results (stock balances, cost price, revenue/COGS,
  customer and supplier balances, account balances, number sequences) from the archive using the
  rulebook, and reports every difference. It proves the rulebook is right and later proves a cutover.

**Non-goals (owner decisions)**

- No stock, costing, posting or accounting **engine** in our system yet; no Odoo work yet. Those wait
  for the destination decision (option C).
- **No emergency trading mode.** If SOFTECH stops before the destination is chosen, continuity relies
  on SOFTECH itself and the IONOS/licence recovery thread — not on this work.
- No change to how our live features read or write SOFTECH. This work sits beside them.

**Anti-goals (would be failure even if it "works")**

- Any write, lock or heavy read on **live** `SOFTECHDB9` or a branch node. All work runs on a
  **restored copy** (owner choice A).
- A rulebook that restates our own assumptions instead of SOFTECH's real behaviour (the 2026-12-16
  logic audit showed this happens — e.g. finance gross profit used purchases as COGS).
- An archive mixed into live feature tables, or that our features start reading — it is a separate
  store with its own life.
- Patient/customer data leaking: the archive holds phones, names, prescriptions; it gets the same
  protection as the live database, never exported raw.

## 3. Constraints and facts this design rests on

- **What is recovered** (`…\Claude Development\Softech-Copycat\`): 738 tables with full DDL; all 126
  triggers/procs decrypted (incl. `tr_stktrans`, `tr_stktransm`, `tr_lastdocnumbers`,
  `tr_branchesales*`, `sp_expirytrans`); 6,714 embedded SQL statements; 690 DataWindow sources;
  an object inventory of 518 libraries (≈1,150 windows, 1,101 functions, 35 menus). PowerScript
  (screen logic, validations) is **p-code only** — readable only after the decompiler vendor pilot.
  Existing syntheses: `REBUILD-SPEC.md`, `POSTING-NUMBERING-ANALYSIS.md`, `SQLHANDLE-MINED-POSTING.md`,
  `POWERSCRIPT-POSTING-DECOMPILED.md`, `SALES-PURCH-REPORTING-ANALYSIS.md`,
  `DELIVERY-EINVOICE-ANALYSIS.md`, `REPLICATION-BACKUP-ANALYSIS.md`, and the logic audit
  `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md` (on branch `claude/softech-logic-audit`).
- **Key verified rules already known:** document identity = (branchcode, doccode, docnumber,
  docdate); doccode < 100 = stock in, ≥ 100 = out; four sale/return pairs (115↔30, 110↔20, 125↔25,
  170↔70); per-branch `lastdocnumbers` counters; posting triggers are INSERT-only; trigger text
  differs per install (`ver_branch`); ASE binds one trigger per table per operation.
- **Topology:** HQ database (`SOFTECHDB9`, ~18.6 GB) plus one Sybase node per branch; branches
  replicate to HQ through `r3*`/`srep*` and `table_dumped`. Whether **every** branch table reaches
  HQ is not confirmed — some branch-local tables (e.g. POS pending `stktransm5`) may exist only on nodes.
- **Backups:** full `dump database` (`bckp.yyyy_mm_dd` under `e:\backup\` on the HQ server, or a
  5-stripe set, volume `729385`). Which job actually runs is not confirmed.
- **No test copy exists yet.** `docs/softech-recovery/test-environment-setup.md` describes restoring
  onto this office PC (31 GB RAM, ~37 GB free disk — tight). A Sybase dump can only be loaded by a
  Sybase ASE engine: either the original **12.5.2 media** (no time limit) or **ASE 16 trial**
  (90 days, upgrades the dump one-way). A nightly pipeline cannot rely on a 90-day trial.
- `config/sybase.py` already supports a `test` profile (`SOFTECH_PROFILE=test`,
  `SOFTECH_TEST_HOST/PORT`) and the global `SOFTECH_READ_ONLY` switch.
- The VPS is 4 vCPU / 8 GB (performance design 2026-11-19); it should not host a Sybase engine.
  **Owner decision:** a paid Sybase licence and a dedicated office server host the restored copy and
  the archive (see §7).

## 4. Approaches considered

**Rulebook source**

| | Approach | Trade-off |
|---|---|---|
| **1 (chosen)** | From the recovered artefacts (schema, decrypted triggers/procs, embedded SQL, DataWindow sources), every rule marked verified/inferred; inferred rules and the screens branches actually use are confirmed by posting test documents on the restored copy and recording the before/after of every table | Starts now; screen-level logic (validations, on-screen maths) only surfaces through those test postings |
| 2 | Wait for the decompiler vendor's recovered PowerScript | Most complete, but gated on pilot + NDA + Appeon IDE + VM; months. **Kept as a later supplement** |
| 3 | Record every one of ≈1,150 screens on a test copy | Very accurate, very slow. **Used only for inferred rules and screens in real use** |

**Archive**

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Every business table copied as-is into a separate PostgreSQL store, refreshed from the nightly HQ backup restored onto a test Sybase server | Zero load on live SOFTECH; simple; neutral for both destinations; up to a day old |
| B | Changed rows only, straight from live SOFTECH | Fresher, but adds live load that doc 40 is trying to remove |
| C | Extend our per-module mirrors to every table | Duplicates work; tangles the archive with live features |

**Destination** — owner chose **C (decide later)** over A (our system becomes the full ERP) and
B (Odoo for accounts/stock/purchasing, our system as the pharmacy layer). This design builds only what
both A and B need.

## 5. The design

### 5.1 Restored copy (foundation, owner actions first)

- A test Sybase server (distinct port, e.g. 5001; never 5000) loads the latest HQ full dump every
  night. It is read-only to everything except the load job and the test-posting sessions in 5.2.
- Our tooling reaches it only through `config/sybase.py` with `SOFTECH_PROFILE=test`; a guard refuses
  to run any archive/rulebook job unless the connected server reports the test identity (mirrors the
  `node_identity_error` idea from the logic audit).
- **Test postings** run on a **separate scratch copy** restored from the same dump and thrown away
  after each session, so the nightly archive source is never altered.

### 5.2 Rulebook (G1)

- Lives in the repo as Markdown under `docs/softech-rulebook/`, one file per business area, plus an
  index. Areas (initial; the builder may split/merge):
  sales & POS · returns · purchasing & purchase returns · transfers (125/25, 110/20, ISR) · stock
  ledger, balances, cost price & expiry lots · stock-taking & adjustments · items, pricing, offers &
  barcodes · customers, points & loyalty · suppliers & A/P · insurance (motalba) & replacement ·
  payments, cheques & treasury · general ledger, cost centres & fixed assets (`fa_*`, `acctrans`,
  `sacctrans`) · delivery & trips · e-invoice (ETA) · HR & payroll (`hr*` libraries) · numbering ·
  replication & backup · users, groups, permissions & licensing · reports.
- **Rule entry format** (same in every file): ID (`AREA-n`), plain statement, worked example with
  numbers, tables/columns touched, trigger/proc/screen that does it, evidence path(s), confidence
  **V** (verified in recovered SQL), **T** (confirmed by a test posting), **I** (inferred), **G**
  (gated on source recovery), and "how the parity checker tests it".
- **Coverage register** (`docs/softech-rulebook/COVERAGE.md`, generated by a script): every table,
  trigger, proc and window → area → status (documented / not used / gated). Done = no row
  "unassigned". Usage is measured from the archive (tables with rows changed in the last 12 months;
  doccodes actually posted), so dead screens/tables are marked "not used" rather than documented in
  full.
- Each area also lists **what our system already does for it** (from `10_FEATURE_INVENTORY.md` and
  `11_ERP_INDEX.md`) and the gaps, so the later build plan for either destination starts from facts.
- The rulebook **corrects** the Copycat docs and our own code comments where they disagree with
  verified evidence (logic audit §4 lists known errors).

### 5.3 Full archive (G2)

- A **separate PostgreSQL database** (`softech_archive`), not a schema inside the live app database,
  so it can sit on different hardware, be backed up on its own, and never slow the live system.
- **Raw layer:** one table per SOFTECH table, same column names, types mapped faithfully (money and
  quantity as exact `numeric`, never float — logic audit S-16), plus `_loaded_at` and `_dump_date`.
  Refreshed nightly from the restored copy (full copy for small tables, changed-rows via
  `trans_time`/`table_dumped` for large ledgers, with a periodic full reconciliation count).
- **History:** daily snapshots of balance-type tables (`stkbal`, `lastdocnumbers`, party balances) so
  the parity checker can compare any day; ledgers are append-only already.
- **Which tables:** all with business data. Licence/crypto, replication plumbing (`rs_*`) and empty
  tables are listed in the coverage register with the reason they are skipped.
- **Branch-node-only data:** step 1 of the build measures which tables/rows exist on nodes but not at
  HQ. Any found are listed; how to capture them is a decision brought back to the owner (it would need
  node backups or reads from nodes).
- **Access:** no route from the live app or the API; read access for named admins only; phones and
  names stay in the archive and are never in logs or exports (CLAUDE.md privacy rules).

### 5.4 Shared data map (G3)

- A written model (`docs/softech-rulebook/DATA-MAP.md`) of the business entities — branch, store,
  item (+ units, barcodes, active ingredients, prices), customer (PIC), supplier, employee, document
  (header + lines + payments), stock movement, expiry lot, stock balance, account, journal entry,
  cheque, insurance claim, delivery trip — with each SOFTECH table/column mapped to it, including
  codes and their meanings (doccodes, status codes, payment types).
- Built as **database views over the raw archive** (`map_*` views), so the map is runnable, not only
  written, and both a future Odoo import and our own system read the same clean shape.
- Odoo and our-own-system columns are **not** filled in now; the map leaves a slot for them.

### 5.5 Parity checker (G4)

- A batch job over the archive that, for a chosen day range and branch, recomputes from the rulebook:
  stock balance per store/item, moving-average cost, revenue and COGS per document and per day,
  customer and supplier balances, account balances / trial balance, next document numbers.
- Compares with SOFTECH's own stored values and writes a **difference report** (counts, totals, top
  differences with document keys). Every rulebook rule with a parity test is marked pass/fail.
- Runs nightly after the archive load; a short summary goes to admins. A rule is only "done" when its
  parity test passes on 3 months of real data for at least HQ and two branches.

### 5.6 Ordering

Owner prerequisites (backup location, ASE engine, server/disk) → restored copy → archive raw layer →
coverage register → rulebook core areas (numbering, stock ledger & cost, sales/returns, purchasing,
transfers, payments & party balances, GL) with their parity tests → data map → remaining areas
(insurance, delivery, ETA, HR, reports, permissions). Before VPS go-live the target is: this design
and the build plan approved, owner prerequisites in motion. The build itself is not a go-live blocker.

## 6. Relationship to other threads

- **Copycat / decompiler pilot** — continues independently; the rulebook consumes its outputs and
  upgrades **I/G** rules to **V** when source arrives. Copycat docs found wrong are fixed there.
- **Logic audit fixes** (branch `claude/softech-logic-audit`) — separate; this work does not change
  our writers. Rulebook entries reference audit findings where relevant.
- **Doc 40 delta sync** — unaffected; the archive never reads live SOFTECH.
- **IONOS / licence recovery** — remains the continuity plan if SOFTECH stops (owner decision).

## 7. Decided vs left to the builder

**Decided by the owner:** destination deferred (C); no emergency trading mode; rulebook from
recovered evidence + targeted test postings (1); archive from the restored nightly backup (A).

**Owner answers after the builder check (2026-12-16):**

- **Engine:** buy a **paid Sybase ASE licence** for the restored copy. The builder confirms with the
  vendor that it can load a 12.5.2 dump; if only ASE 16 is sold, the one-way upgrade happens on the
  copy only, and rules that depend on engine behaviour are noted as checked on ASE 16.
- **Host:** a **dedicated office server** (not this PC, not the VPS) runs the restored copy, the
  scratch copy and `softech_archive`. The builder sizes it in build step 1 from the real dump size and
  history growth. Starting point: ≥ 250 GB SSD, 32 GB RAM, on the office LAN with a path to the HQ
  backup folder.
- **Still open:** who keys in the test postings, and whether the SOFTECH client will open against
  the restored copy given its licence check. Build step 1 tries the client against the copy. If it
  is blocked, rules stay at **V/I** until the recovered source arrives. Postings need a staff member
  who knows the screens, named by the owner before the core-area rules reach **T**.

**My calls (owner may override):** separate `softech_archive` database; rulebook as Markdown in this
repo; area list in 5.2; done-criteria for rules (5.5); scratch copy for test postings; Copycat
continues in parallel.

**My calls after the builder check (owner may override):**

- **Dump cadence sets archive cadence.** Build step 1 finds which backup job really runs, its
  schedule, size and copy time. If HQ produces a daily full dump, the archive and parity run nightly;
  if weekly, they run weekly and the owner is asked whether to add a daily dump job.
- **Branch nodes:** start HQ-only. "HQ + two branches" in 5.5 means two branches' data as replicated
  at HQ. Node-only tables and branch-path trigger behaviour (`ver_branch`) are listed by build step 1;
  confirming them needs one branch node dump restored once, brought to the owner as a separate ask.
- **When SOFTECH's stored values are wrong:** the rulebook records SOFTECH's **actual** behaviour.
  Where that differs from the evident intent (a bug, a manual fix), the rule gets a separate
  **"SOFTECH defect"** note with examples. A parity test passes when it matches SOFTECH's actual
  stored values, with listed defects excluded and counted. A migration takes SOFTECH's stored
  balances as opening balances; the defect list says what to correct, decided then.
- **Access:** archive readers are the owner and the IT admin only (more by owner's written
  approval). The nightly summary goes to them as an in-app notification with counts and totals only:
  no names, phones or item-level patient data.

**Left to the builder:** table-type mapping details, incremental-load mechanics per table, file
layout inside `docs/softech-rulebook/`, parity-report format, job scheduling tool, order of the
non-core areas.
