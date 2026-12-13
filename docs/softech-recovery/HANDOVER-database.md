# SOFTECH Smart Business — Database-side handover

Date: 2026-12-13 · Status: findings from a read-only scan of the live DB · No source code involved

> Consolidated entry point (Prompt 1 handover, incl. the code-side library/screen map):
> [HANDOVER.md](HANDOVER.md).

> This is the half of the handover that does **not** need the PowerBuilder source. It comes from
> the live database catalogue, the config files on this PC, and the `.Lic` file — all read-only.
> The code-level handover (Prompts 1–4) waits on the source recovery; see
> [2026-12-13-decompile-plan.md](2026-12-13-decompile-plan.md).
>
> **Redaction note:** specific hosts, the DB login name, the licence id and the customer identity
> are shown here as placeholders (`<HQ_HOST>`, `<DB_LOGIN>`, `<LUID>`, `<CUST_CODE>`, `<CUST_NAME>`,
> `<LIC_FILE>`). The real values are in the git-ignored `real-values.private.md`, which is never
> committed.

## 1. Summary (for a non-technical owner)

- SOFTECH stores everything in one Sybase database, **`SOFTECHDB9`**, on the HQ server (`<HQ_HOST>`).
- It is **Sybase ASE 12.5.2 from 2004** — very old, and the single biggest risk here.
- The database has **738 tables**, **61 stored procedures**, **65 triggers**. Users, groups,
  branches and permissions all live in plain tables you already understand.
- **You can add/change users and branches directly in these tables** (through the app normally;
  through SQL in an emergency). Nothing stops that.
- **Licensing is the one thing that is locked.** It is enforced by a signed `.Lic` file plus the
  program, not by a database table. Issuing a new licence needs SofTech's signing key, which we
  do not have. This matches what the licence file itself says (see §6).

## 2. Database connection

| Item | Value |
|---|---|
| Engine | Sybase ASE **12.5.2** (EBF 11798, 2004), 32-bit |
| Server | `<HQ_HOST>`, port `5000` |
| Database | `SOFTECHDB9` |
| App login (client PC) | `<DB_LOGIN>` — password stored **in clear text** in `C:\SSB9\SofTech\SOFTECH9.INI` under `[MyDB] DBLogPass` |
| Our extension reads it via | `config/sybase.py` (`SYBASE_HOST/PORT/USER/PASSWORD`), always through the read-only gate |

The same `SOFTECH9.INI` also records this PC's identity: `CustCode=<CUST_CODE>`, `CustBranch=100`,
`LUID=<LUID>` (the licence unit id), `ComputerName=SERVER`.

## 3. Branches

Table **`branches`** (13 rows). Key columns: `branchcode` (PK, e.g. '100'), `branchname` /
`branchename` (Arabic / English), `btype`, `brelationtype`, `companycode`, `noofstores`,
`branchip`, `branch_lastupdate`, plus tax identifiers (`commercialno`, `taxfileno`, `taxcardno`).

(Branch IPs are on the private LAN; the full code→IP table is in `real-values.private.md`.)

| code | name (EN) | live? |
|---|---|---|
| 100 | HQ | yes (6 stores) |
| 130 | ElNozha ElGedida #2 (ElAdib) | yes |
| 140 | Giza Sq, 3 Mourad St | yes |
| 150 | Ain Shams, Ahmed Esmat St | yes (2 stores) |
| 160 | Ramsis Sq, Bab ElHadid | yes |
| 170 | ElGeish Sq, Abbasia | yes |
| 200 | Sheraton, Gad ElHak St | yes |
| 110, 120, 180, 190, 210, 220 | marked **Cancelled-…** in the name | closed |

- **Stores** per branch live in `branchstores` (19 rows; branch × `storecode`, `defpos` = default POS store). HQ (100) has 6 stores (100–105).
- Each branch keeps its own document-number counters in **`lastdocnumbers`** (`lastdocnumberin/out`, `ver_branch`). This is why doc numbers must always be read per-(branch,doctype) — see the project memory on docnumber collisions.
- Branches sync to HQ by replication (`branch_main30`, `branches_trans`, `ssbsb9_replicate.exe`, `ssb9_service_bus.exe`); the replication status proc is `rs_check_repl_stat`.
- **Adding a branch** means: a `branches` row, its `branchstores` row(s), a `lastdocnumbers` row, and replication setup. Do this through the app's branch screen (SOFTECH system **MB – Sales to Branch** / **BC – Download Transactions**). Direct SQL is possible but must set up all four, so it is the emergency route only.

## 4. Users, groups and permissions

This is the fine-grained ACL already documented in
[../architecture/SOFTECH_PERMISSIONS_MODEL.md](../architecture/SOFTECH_PERMISSIONS_MODEL.md).
The scan confirms it live:

- **`users`** — 424 rows. Columns: `userid` (login name), `userpassword` (**hashed**, variable length ~330–600 bytes, 107 distinct lengths → salted, not plain text), `usercode` (5-char id, the identity used across the ERP), `usergroup` (FK → one group), `branchcode`, `storecode`, `user_nomore` ('1' = disabled), `userlanguage`, `userdate`.
  - Active vs disabled is `user_nomore`: roughly half the rows per branch are disabled historical accounts.
  - `usercode` is numeric for staff; the max seen is 12315.
- **`usergroups`** — 22 groups; none currently blocked (`groupblocked`=0). Group **10 = Administrator** (9 users). Others: 23 Accountant, 24 Call Center, 26 OFFERS, 27 Internal Auditor, 29 Multi Branch Access, 31 PIC Customer Data, plus Arabic-named operational groups (branch manager, storekeeper, cashier…).
- **`mitems`** — 528 screens/functions; **`mglevels`** — 5,035 rows = (group × screen) each with 12 action flags (enable/show/retrieve/save/datain/print/scan/data/money/cost/brmb/shortcut). **`mitemssys`** — the 6 top-level systems (Retail `cr`, BackOffice `bo`, Human Resources `cp`, Fixed Assets `fa`, Medical F.O. `L`, Personal `sg`).
- **`storesusers`**, **`usersfavorites`** (802), **`banksusers`** — supporting links.
- Triggers `tr_mglevels` (2018) and `tr_branchstores_insert/_delete` fire on permission and store changes — any direct SQL edit must respect them.

**Admin recovery (emergency only).** An administrator is any `users` row with `usergroup=10` and
`user_nomore<>'1'`. If every admin is locked out, the safe recovery is a documented SQL script,
run against a **test copy first**, that re-enables one existing admin `usercode` (set
`user_nomore=''`) or resets its password **through the app's own hashing** — never by writing a
hash by hand, and never on production without a fresh backup. We do not yet know SOFTECH's hash
scheme (it is in the PowerBuilder source), so a password reset must go through the app until the
source is recovered. Adding/disabling users and assigning groups is all doable from the app's user
screen today.

## 5. Settings

- **`cfarmasetup`** — 1,121 rows, the main app settings table (`cfsetupcode`, `cfsetupvalue`, `cfsetuptext`, `cfsetuptype`, `cfsetupclassif`). 34 rows are classed `pos`. A trigger `tr_cfarmasetup` guards it.
- **`pcmachines`** — POS/terminal registry (machine code, IP, name, domain, printers). Currently 0 rows at HQ.
- Document/accounting counters: `lastdocnumbers`, `accdocnumbers`.

## 6. Licensing (what is actually locked)

- **No licence table exists in the database.** Searched all 9,151 columns across 738 tables: nothing holding a licence key, seat count, or expiry. (`temp_inv6.luid` is a scratch column, unrelated.)
- Licensing is a **signed file** `C:\SSB9\SofTech\<LIC_FILE>` (6.5 KB, UTF-16, high-entropy signed/encrypted body). Its readable header states the model in SofTech's own words (customer code and name redacted):

  > *"Copyright (C) 2005-2019 SofTech — Software License File — SofTech Smart Business MINI Ver. 9. This License File should be supported with HardCopy License and Sales Invoice. Installation and/or technical support should only be through SofTech's authorized dealers or resellers… The software vendor — SofTech — has the right to ask the customer to re-activate… Customer Code=`<CUST_CODE>`, Customer Name=`<CUST_NAME>`."*

- The file is **bound to this machine/customer**: the filename and `SOFTECH9.INI` carry the same `LUID` (`<CUST_CODE>`, branch 100). `diskid32.exe` in `C:\SSB9` reads the disk serial, so the check is [inferred] machine-locked.
- **The signing key is not on this PC and not in the database.** So a valid new licence cannot be generated from what we have. Even though you own the software, re-signing needs either the original signing key (look for it during the Phase-0 source search) or the recovered source that contains the verification logic. **Do not attempt a bypass** — it risks corrupting the licence check for every branch.
- Path forward on licensing, in order: (1) find the signing key / source in the Phase-0 search; (2) if found, build an owner-controlled "License Manager" as in Prompt 3; (3) if not, the licence logic is one of the first things to re-key to a key *we* control once the source is rebuilt.

### Licensing architecture — discovered from the binaries (2026-12-13)
Readable strings in the compiled programs show the concurrent-user cap is enforced by the
**application licence**, not by a database setting, and that activation is **online**:
- `softechsmartbusiness9.exe` contains: `Exceeding No. of Licensed Users`, `License Concurrent
  Users`, `SofTech Software Licenses are Per User License(s)`, `License S/No [ LUID ]`,
  `License Rectivation ALERT`, and a full EULA. → the cap is **per-user concurrent licensing**,
  checked by the app against the `.Lic` (LUID), i.e. **the limit you are hitting**.
- `ssb9_service_bus.exe` calls licence **web services**:
  `http://softechsmartbusiness.com/mylicense_webservice/n_mylicense_webservice.asmx`,
  `.../mylicense_doctorws/...`, `https://api.softechsma…`, and has a "License Manager" with
  "License Request → License Activation". → activation **phones home to `softechsmartbusiness.com`**
  (a vendor domain), not to a private PC.
- Other vendor domains referenced: `SofTech-Group.com`, `CompuScope.net`. `nepton_fusion.exe`
  integrates with `neptontech.co.uk` web services and a `Yodawy-Signature`.

**Implication:** SOFTECH Smart Business presents as a **commercial, per-user-licensed product with
online activation to a vendor service** — which needs reconciling with the "developed fully
in-house / we own it" understanding. Resolve with the **ownership/IP contract** before any
licensing work. Raising the concurrent-user count legitimately = through the licence/activation
authority (the vendor service, or the entity the owner controls if they own SofTech-Group), or by
obtaining more per-user licences. Defeating the check by patching a decompiled binary is a
licence-circumvention step and is **out of scope** here.

### ASE per-branch concurrent-connection limits (separate, lower-level) — verified 2026-12-13
`number of user connections` (sp_configure) per server, with current usage:
HQ(100)=150 (4 used) · 130=25 (4) · 140=25 (2) · 150=25 (2) · 160=80 (7) · 170=50 (2) · 200=unreachable.
These are the **Sybase** connection limits (raisable by a DBA via `sp_configure` + restart, subject
to memory and the ASE licence) — a *different* ceiling from the app per-user licence above. None are
near their limit right now, so the symptom is the **app licence** cap, not these.

### Current capacity (verified read-only, 2026-12-13) and how to test the cap
- **Branches:** 7 live (of 13 rows; 6 are `Cancelled-…`). **Users:** 89 enabled (of 424 rows).
- The database holds **no user/branch cap**: `error_messages_sys` has no licence/limit/expiry
  message, `cfarmasetup` has no max-users/branches setting, and the `.Lic` file's readable part
  holds only the customer code/name — any limit or expiry is in its **encrypted body**, enforced by
  the program, not visible from outside.
- **So whether you can add users/branches right now is only answerable by trying it in the app.**
  Fastest safe test (≈15 min), on a **restored test copy**: log in as admin, add one user and one
  branch.
  - If the app accepts them → you are **not** capped; add users/branches normally in production
    (users: user screen; branches: `branches` + `branchstores` + `lastdocnumbers` + replication).
  - If the app blocks with a "licence/activation limit" message → you **are** capped; raising the
    limit needs the signing key (Phase 0) or the recovered source. **No bypass** — patching the
    licence check risks breaking every branch's activation.

## 7. Risks (ranked)

1. **Sybase ASE 12.5.2 (2004)** — long out of support; a hardware failure of the HQ server is an existential risk. Verify the backup/replication actually restores onto a spare box.
2. **DB password in clear text** in every client's `SOFTECH9.INI`. Can only be rotated once the app (which reads it) can be rebuilt — so it waits on source recovery.
3. **Licence is machine-locked with a key we don't hold** — a disk/PC change could disable a branch with no way to re-issue. Priority to find the key.
4. **Single admin dependency** — only 9 admin accounts; document a tested recovery path.
5. **No source for the ERP itself** — see the decompile plan.

## 8. What can start now vs. what waits

**Can do now (database side, no source):**
- Add / disable users and assign groups and branches — app user screen.
- Add a branch and its stores — app branch screens (set up all 4 structures).
- Read the full permission matrix and mirror it into the extension (the design is in SOFTECH_PERMISSIONS_MODEL.md §4).
- Keep building features in the Django extension against `SOFTECHDB9` through the read-only gate.

**Waits on source recovery (Prompts 1–4):**
- Anything that changes SOFTECH program behaviour.
- Issuing/altering licences.
- Rotating the DB password.
- Resetting a password by writing a hash directly (need the hash scheme first).

## 9. Open questions for the owner

1. Does a **hard-copy licence + the original sales invoice** exist (the file says they should)? And a dealer/reseller contact for re-activation, given you now own the product outright?
2. Where might the **signing key** be — the developer's PC, a USB, an email? (Same search as Phase 0 for the source.)
3. Is branch replication **tested to restore** onto a spare server? When was the last full restore drill?
4. Shall I prepare (not run) the **tested admin-recovery SQL script** against a test copy, for the drawer?
