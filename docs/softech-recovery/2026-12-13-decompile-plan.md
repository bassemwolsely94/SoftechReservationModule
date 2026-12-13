# SOFTECH Smart Business — source recovery by decompiling (plan)

Date: 2026-12-13 · Status: PLAN, nothing run yet · Owner decision needed (section 6)

## 1. What we verified on this PC (read-only)

| Fact | Evidence |
|---|---|
| SOFTECH is a PowerBuilder application. | `C:\SSB9\softechsmartbusiness9.exe` + 518 `.pbd` libraries (`sap*`, `sar*`, `sam*`, `hr*`, `cace` …). |
| **All 518 PBDs were built with PowerBuilder 2022 R3, build 22.2.0.3356** (Unicode, library format `0600`). | PBD header: `HDR*PowerBuilder … 0600 … 22.2.0.3356`. 3356 is the 2022 R3 maintenance release (Appeon). |
| No source anywhere in `C:\SSB9`, including its `.rar` archives. | No `.pbl/.pbt/.pbw/.sr*` files; archives hold only `.pbd/.exe/.dll`. |
| The compiled files do NOT carry readable script or DataWindow source. | 0 hits for `global type`, `datawindow(`, `table(column=` (ANSI and Unicode). Only 206 SQL fragments in 44 files. |
| Database login is stored in `SofTech\SOFTECH9.INI` (`[MyDB]`: Sybase ASE, `SOFTECHDB9`, user `<DB_LOGIN>`, password in the file). | Read with the password masked. |
| Licensing clues: `[MyDongle]` section, `LUID='<LUID>'`, matching `<LIC_FILE>`, and `diskid32.exe` (reads a disk serial). | [inferred] licence is tied to `<CUST_CODE>` / branch 100 / a machine ID. Not opened yet. (Real values in `real-values.private.md`.) |

So: the program runs, but there is no editable code on this PC. Getting it back needs a
PowerBuilder decompiler, and then the PowerBuilder 2022 R3 IDE to rebuild it.

## This source track needs NO credentials and NO IONOS access
Recovering the source is done entirely from the `.pbd` files already in `C:\SSB9` — it does not need
the developer's logins, the IONOS account, or the signing key. It is independent of the licensing
recovery. What it gives you: the editable application code, so you can maintain and change SOFTECH,
and (as the owner) take over its **licensing implementation** — re-key it to keys you control and
issue your own licences with the concurrent-user counts you need. That is the sustainable, legitimate
way to raise the per-branch concurrent-user cap once you own the code end-to-end — not patching the
check out of a compiled binary (a circumvention step this plan does not cover).
Decompiler output is approximate and must be recompiled in the PB 2022 R3 IDE, so a licence for that
IDE (from Appeon) is still required.

## 2. The hard truth about tools (researched 2026-12-13)

- **No tool we found publicly confirms support for PowerBuilder 2022 PBDs.**
  - PB DeCompiler (mis2erp.com) lists versions up to 12.6.
  - A toolkit on GitCode claims "PB 5.0 – 2019".
  - PyPbdViewer (GitHub) supports PB9 only.
  - PBKiller is old and reported to produce source with errors.
- Every source describes the output as *approximate* source that needs fixing before it compiles.
- These tools come from small vendors or unofficial download sites. Treat each one as untrusted
  software (see rule 3).

So step 1 of the plan is a **paid-for-nothing pilot**: get the vendor to prove 2022 R3 support on
our own files before we buy anything.

## 3. Rules for the whole recovery

1. Work on a **copy** (`D:\SSB9_recovery\…` or similar), never on `C:\SSB9` (it is a working
   client) and never on the HQ server.
2. **Never connect to the live database `SOFTECHDB9`** during recovery. Testing uses a restored
   backup on a separate Sybase test server.
3. Run any decompiler **only inside an isolated virtual machine with no network**. Snapshot the VM
   first. Claude will not download or run these tools on this PC.
4. Keep the ownership contract on file with the recovery records. Decompiling software you own
   is legitimate; the paper trail protects you if a vendor or auditor asks.
5. Everything recovered goes into a new **git repository** from day one, with the original PBDs
   kept unchanged next to it as the reference.

## 4. Phases

### Phase 0 — Last search for the real source (1–3 days, free; do in parallel)
Decompiled code is always worse than the original. Before paying anyone, search for `*.pbl`,
`*.pbw` and `*.pbt` on:
- the developer's PC or laptop;
- the HQ server's other drives;
- any backup drives and USB sticks;
- his email or cloud accounts, with the family's consent.

A PowerBuilder 2022 R3 licence registered to him also tells us which machine he built on.
**If the `.pbl` files turn up, stop this plan.**

### Phase 1 — Pilot (1–2 weeks)
> **Pilot package prepared 2026-12-13** (outside the repo, with the proprietary binaries):
> `…\Claude Development\Softech-Decompile-Pilot\` containing `pilot-pbd\` (sap100.pbd, hr_dw.pbd,
> sap220.pbd), a full `sha256-manifest.txt` (516 PBDs + exe), `VENDOR-BRIEF.md` (what the vendor
> must prove, with acceptance criteria) and `VM-SPEC.md`. Next human step: NDA + send the 3 files to
> a decompiler vendor. The `.pbd` files are deliberately kept out of git.
>
> **Direct extraction already done (2026-12-13, no commercial tool)** — see
> `EXTRACTION-FINDINGS.md` in that folder. A read-only parse of all 516 PBDs recovered **8,477
> object names** (`pbd-object-names.txt`), **8,423 embedded SQL statements** (`pbd-sql-inventory.txt`)
> and 1,871 DataWindow data-source fragments. This confirms the PBDs are compiled p-code: names/SQL/
> data-sources survive as strings, but script logic and full DataWindow layout need the commercial
> decompiler + PB IDE to become compilable `.srw/.sru/.srd`. The inventories are a usable map + SQL
> reference now; they are kept out of git (may contain embedded literals).

1. Freeze a reference set: copy all 518 PBDs + the exe, and record a SHA-256 hash per file.
2. Pick 3 pilot libraries:
   - one small (e.g. `sam100.pbd`);
   - one DataWindow-heavy (`hr_dw.pbd`);
   - one central business library (a `sap*` file).
3. Send the pilot files to 1–2 decompiler vendors and ask for proof: exported `.sr*` files
   that **import and compile in PowerBuilder 2022 R3**.
4. **Pass criteria:** for each pilot library,
   - DataWindows come back complete, with their SQL;
   - more than 90% of scripts compile without hand fixes;
   - Arabic text is intact.

   If no vendor passes, skip to Phase 5 (rebuild in the extension) for the features you need.

### Phase 2 — Tooling (parallel with Phase 1)
- **Appeon PowerBuilder 2022 R3 licence (IDE).** This is required whatever happens: nothing can be
  rebuilt without it. Get a price from Appeon or its local reseller.
- **Isolated Windows VM** with:
  - the PB 2022 R3 IDE;
  - a Sybase ASE client;
  - a **test Sybase server** with a restored copy of `SOFTECHDB9`.

### Phase 3 — Full decompile and get it compiling (2–6 weeks, depends on output quality)
1. Decompile all 518 PBDs into a PowerBuilder workspace (`.pbw` / `.pbt` / `.pbl`).
2. Commit the raw output to git (commit "Decompiled baseline, unmodified").
3. Fix compile errors one library at a time. Each fix is its own commit, so every change is
   traceable.
4. Rebuild the exe and PBDs on the VM.

### Phase 4 — Prove the rebuild behaves the same (2–4 weeks)
Run the original exe and the rebuilt exe side by side against the **test** database. Compare:
- logins and menus;
- a sales invoice, a purchase, a stock transfer and a return;
- the main reports and printouts;
- licence checks;
- branch sync/replication (`ssbsb9_replicate.exe`, `ssb9_service_bus.exe`).

Any difference is a bug in the recovered code, not a new feature. **Only after this passes** may
the rebuilt version replace the original, at one branch first, with the original kept for rollback.

### Phase 5 — After recovery (or instead of it)
- With working source: do Prompt 1 steps 2–7 on the real code, then Prompts 2–4 (git, test
  environment, admin/user/branch/licence control).
- Many of these questions can be answered from the database **without** the source, and can start
  now: users, branches, how licences are stored, and the data model. The Reservation Module repo
  already documents much of the SOFTECH schema.
- New features keep going into the extension (this repo) where possible, so the old program has
  to change as little as possible.

## 5. Risks

| Risk | Mitigation |
|---|---|
| No decompiler supports PB 2022 R3 well | Phase 1 pilot proves it before money is spent; fallback is Phase 5 |
| Recovered code differs subtly (rounding, posting, numbering) | Phase 4 side-by-side tests on a test DB; no production use before |
| Decompiler tool carries malware | Isolated VM, no network, snapshot; never on office PCs |
| Licence check tied to disk ID / dongle breaks on new machines | Understand it from recovered code before moving any install |
| DB password readable in `SOFTECH9.INI` on every client | Note now; change only after recovery (the exe must know the new value) |

## 6. Decisions needed from the owner

1. Run Phase 0 (search for the original source) first — who can access the developer's PC/drives?
2. Budget approval for the Appeon PowerBuilder 2022 R3 licence and a decompiler (after the pilot).
3. A spare PC or server to host the isolated VM and the test Sybase database.
4. Start the database-side handover (users, branches, licence tables) now, in parallel?

## Sources
- PowerBuilder 2022 R3 MR #3356: https://ap.appeon.com/news ·
  https://www.appeon.com/company/news/powerbuilder-2022-r3-released-long-term-support.html
- PB DeCompiler version list: http://www.mis2erp.com/pageen.html
- PyPbdViewer (PB9 only): https://github.com/weifding/PyPbdViewer
- GitCode PB toolkit (PB 5.0–2019): https://gitcode.com/open-source-toolkit/96961
- PBKiller output quality: https://www.programmersought.com/article/6291741757/
