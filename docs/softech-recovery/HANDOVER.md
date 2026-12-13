# SOFTECH Smart Business — consolidated handover (Prompt 1)

Date: 2026-12-13. Status: **read-only findings only** — nothing was edited, built, or run against
any database. This is the single entry point for the takeover; it consolidates and cross-links the
detailed recovery docs instead of repeating them.

**Evidence base:** the live `SOFTECHDB9` catalogue (read-only scan), the config files and `.Lic`
header on the office client PC, readable strings in the compiled executables, and the direct
read-only extraction from all 516 `.pbd` libraries (8,477 object names, 8,423 embedded SQL
statements, 1,871 DataWindow data-source fragments — see `EXTRACTION-FINDINGS.md` in the
out-of-repo `Softech-Decompile-Pilot` folder).

**Redaction:** hosts, DB login, licence id and customer identity are placeholders
(`<HQ_HOST>`, `<DB_LOGIN>`, `<LUID>`, `<CUST_CODE>`, `<LIC_FILE>`). Real values live only in the
git-ignored `real-values.private.md`. Anything inferred is marked **[inferred]**; anything not
determinable from the files is **[unknown]**.

---

## 1. Summary (plain language)

- SOFTECH is a **PowerBuilder 2022 R3** desktop application over a **Sybase ASE 12.5.2 (2004)**
  database at HQ; branches replicate to HQ. We have the compiled program, **not the source**.
- **Users, roles and branches are ordinary database tables** and can be administered from the
  app's existing screens today — nothing licence-related blocks normal user/branch admin
  **[inferred — confirm with the 15-minute app test in `test-environment-setup.md`]**.
- **Licensing is the locked part:** a signed, machine-bound `.Lic` file plus an **online licence
  service on the company's own IONOS servers** sets the concurrent-user cap and branch
  activations. The signing key is not on this PC.
- The way back in is **ownership-based IONOS account recovery** (no password needed) and a
  **last search for the original source** on the developer's machines/accounts.
- Everything needed to act is prepared: recovery pack, decompile pilot, test-env plan, and a
  safeguarded admin-recovery SQL script.

## 2. Stack and versions (verified)

| Layer | Fact | Evidence |
|---|---|---|
| Application | PowerBuilder **2022 R3, build 22.2.0.3356**, Unicode, PBD library format `0600` | PBD headers of all 518 libraries |
| Form | **Compiled p-code only** — 518 `.pbd` + `softechsmartbusiness9.exe` in `C:\SSB9`; **0** `.pbl/.pbt/.pbw/.sr*` source files anywhere on this PC (incl. `.rar` archives) | full C: sweep + archive listing |
| What survives in the PBDs | object names, embedded SQL, DataWindow **data sources** (`PBSELECT … TABLE(NAME=…)`); **not** script logic or full DataWindow layout | direct extraction, `EXTRACTION-FINDINGS.md` |
| Database | **Sybase ASE 12.5.2** (EBF 11798, 2004), 32-bit, `<HQ_HOST>:5000`, DB `SOFTECHDB9`; 738 tables / 61 procs / 65 triggers | live catalogue scan (`HANDOVER-database.md`) |
| Client config | `C:\SSB9\SofTech\SOFTECH9.INI` — `[MyDB]` holds the DB login + **clear-text password**; also `CustCode`, `CustBranch=100`, `LUID`, `ComputerName` | read with password masked |
| Helper executables | `ssbsb9_replicate.exe`, `ssb9_service_bus.exe` (licence web-service caller + "License Manager"), `diskid32.exe` (disk serial → machine binding), `ssbsb9_backup.exe`, `nepton_fusion.exe` (neptontech.co.uk integration) | `C:\SSB9` listing + binary strings |
| Licence server side | `mylicense_webservice` / `mylicense_doctorws` (SOAP `.asmx`) on IONOS; its own DB is **SQL Server** (the service bus issues `ALTER LOGIN … CHECK_EXPIRATION=OFF` / `sp_password` — MS-SQL dialect) | `LICENSE-DATAFLOW.md` |
| Build tools / IDE | **none on this PC** — no PowerBuilder IDE installed; the build machine is elsewhere | Phase-0 sweep (`phase0-source-hunt.md`) |

### Library family map (NEW — from the extraction, 2026-12-13)

The 516 PBDs group into module families by prefix. Meanings verified against the SQL/objects found
inside each family are marked ✔; the rest are **[inferred]** from naming.

| Prefix | Count | Module | Basis |
|---|---|---|---|
| `smfo*` | 83 | Medical F.O. — insurance claims (`motalba`) + lab (`patienttests`, `joborder`) | ✔ SQL |
| `sgnl*` | 65 | General/system: **admin screens, permissions, licensing** (see §5–6) | ✔ SQL + `LICENSING-MAP.md` |
| `sar*` | 58 | Retail sales / AR — incl. **login** (`sar302`) and `branchesales` reads | ✔ SQL |
| `sinv*` | 28 | Inventory documents — writes `stktrans`/`stktransm` (e.g. `sinv660` purchase save) | ✔ SQL |
| `srep*` | 22 | **Replication** branch↔HQ (`srep2_10/3_10/4_10` carry the most SQL) | ✔ SQL |
| `sap*` | 19 | POS application **[inferred]** | naming |
| `sppp*` / `sppy*` | 18 + 18 | Payroll (`sppy` ✔: `empsalary`, `temp_empslip`); `sppp` **[inferred]** purchasing/personnel | partial |
| `scm*` | 17 | Cash management — `dailyexpenses`, payment values | ✔ SQL |
| `scrm*` | 16 | CRM (`basic_data`, `dw_crm_*` objects) | ✔ SQL + objects |
| `sset*` / `set*` | 15 + 9 | Setup screens (licence setup lives here too: `set200`, `set020`) | ✔ `LICENSING-MAP.md` |
| `sbo*` | 15 | BackOffice — incl. **password change** (`sbo__1`) | ✔ SQL |
| `smbr*` | 15 | Multi-branch **[inferred]** | naming |
| `sfa*` | 13 | Fixed assets (matches `mitemssys` system `fa`) **[inferred]** | naming |
| `stran*` | 13 | Transfers/transactions **[inferred]** | naming |
| `smi*` | 13 | Medical insurance **[inferred]** | naming |
| `sbogl*` | 11 | BackOffice GL **[inferred]** | naming |
| `sppt*` | 10 | **[unknown]** | — |
| `shos*` | 7 | Hospital module **[inferred]** (`w_users_hos` exists) | naming |
| `sdm*`, `sppc*`, `smsgg*`, `ssb*`, `sam*`, `sgl*`, `scc*`, `sboutl*`, `smaint*`, `smanuf*` | 3–6 each | `smsgg` = SMS gateway ✔ (`dw_smsgggroups`); `ssb` = service bus **[inferred]**; `smaint` = maintenance, `smanuf` = manufacturing, `sgl` = GL **[inferred]**; others **[unknown]** | mixed |
| `hr`, `hr_dw`, `hr_win` | 3 | HR (matches system `cp`) | ✔ objects |
| `cace` | 1 | Call center **[inferred]** (`group_screen` ACL reads) | partial |
| `run_db`, `rundb` | 2 | DB run helpers **[inferred]** | naming |

**Maintenance implication:** the admin surface we care about is concentrated in a handful of
libraries — `sgnl5110/5120` (branches/users/screens), `sgnl5010–5110` (permissions), `sgnl0610`
(licensing), `sar302` (login), `sbo__1` (password change), `srep*_10` (replication). These are the
first libraries to open after any decompile.

## 3. How to build and run it locally

**Today: not possible.** There is no source and no IDE on this PC; the PBDs are compiled p-code.
The run path is the decompile plan, in order:

1. **Phase 0** — last search for the real `.pbl` source + signing key (`phase0-source-hunt.md`).
   If found, everything below is skipped.
2. **Phase 1 pilot** — 3 PBDs to a decompiler vendor under NDA; pass = exported `.sr*` that
   compile in PB 2022 R3 with Arabic intact (`VENDOR-BRIEF.md`, package ready in
   `Softech-Decompile-Pilot\`). No public tool confirms 2022 R3 support — prove before paying.
3. **Phase 2** — Appeon PB 2022 R3 IDE licence + isolated no-network VM (`VM-SPEC.md`) + test
   Sybase server.
4. **Phases 3–4** — decompile all, fix per-library (one commit per fix), rebuild, side-by-side
   behavioural proof against the **test** DB before any production use.

Full detail: [`2026-12-13-decompile-plan.md`](2026-12-13-decompile-plan.md).
Test database restore plan (engine choice, disk, ports, profiles):
[`test-environment-setup.md`](test-environment-setup.md). **Never** run recovery tools on office
PCs or connect to production `SOFTECHDB9` during recovery.

## 4. Database

Full detail: [`HANDOVER-database.md`](HANDOVER-database.md). Headlines:

- Sybase ASE 12.5.2, `SOFTECHDB9` @ `<HQ_HOST>:5000`; app login `<DB_LOGIN>`, password in clear
  text in every client's `SOFTECH9.INI`. Our Django extension reads it via `config/sybase.py`
  under the `SOFTECH_READ_ONLY` gate.
- 738 tables / 61 procs / 65 triggers. Key tables: `branches` (13 rows, 7 live), `branchstores`
  (19), `lastdocnumbers` (per-branch doc counters — never globally unique), `users` (424, 89
  enabled), `usergroups` (22; **10 = Administrator**, 9 members), `mitems` (528 screens),
  `mglevels` (5,035 group×screen rows × 12 action flags), `cfarmasetup` (1,121 settings),
  `cfarmalog` (the app's own change/upgrade log — `transtype`, `transbuild`, `run_result`).
- **No licence table exists** — all 9,151 columns searched. Licensing is file+service based (§6).
- Triggers guard edits: `tr_mglevels`, `tr_branchstores_insert/_delete`, `tr_cfarmasetup` — any
  emergency direct SQL must respect them.

## 5. Users, roles, branches — screens and code locations (NEW from extraction)

### Users and roles
- **Screens (object names recovered):** `w_users`, `w_newusers` (create), `w_usermodi`/`w_usermodif`
  (edit), `w_users_prop`, `w_users_view`, `w_fulluser`, `w_user_group`, `w_screen_group`
  (group×screen permissions), `dw_usergroups`, `dw_users`, `dw_storesusers`, `dw_banksusers`,
  `dw_users_db` / `dw_user_group_db` **[inferred: per-user DB-login management]**.
- **User creation SQL:** `insert into users` lives in **`sgnl5120.pbd`** (same library also
  inserts `mitems` — the screen registry — and `mglevels`). Most other saves are
  DataWindow-driven (PB generates the INSERT/UPDATE at runtime), which is why they do not appear
  as embedded SQL **[inferred]**.
- **Login:** `sar302.pbd` runs `select userpassword, usergroup, usercode from users where
  userid = …` — the hash is fetched and compared **client-side**; the hashing/encryption scheme
  is inside PB functions `f_check_pass`, `f_encrypt`, `f_decrypt`, `f_generate_random_password`
  (p-code — **[unknown]** until decompiled). Password **change** is a plain
  `update users SET userpassword = …` in **`sbo__1.pbd`** — the hash is computed in script, not
  SQL. **Consequence: a password reset must go through the app until the source is recovered;
  never hand-write a hash.**
- **Permissions:** `mglevels` inserts/updates concentrate in **`sgnl5010–sgnl5120`** (one library
  per module family); runtime checks read
  `select mitemsave, mitemprint, … from mglevels where usergroup = … and mitemname = …`
  (seen in `scm120`, `sppy350`, others). The ACL model is fully documented in
  [`../architecture/SOFTECH_PERMISSIONS_MODEL.md`](../architecture/SOFTECH_PERMISSIONS_MODEL.md).
- **Enable/disable:** `users.user_nomore = '1'` disables. Emergency re-enable of an existing
  admin: [`admin-recovery.sql`](admin-recovery.sql) + [`admin-recovery-README.md`](admin-recovery-README.md)
  (prepared, **not run**; rollback-by-default; test copy first).

### Branches
- **Screens:** `w_branch`, `w_branches`, `w_branches_new`, `dw_branches_new`, `dw_branch_db`
  **[inferred: branch DB/replication setup]**, `dw_branchstores2`, `w_popup_branch_gps_location`.
- **Branch creation SQL:** `insert into branches (…)` + `update branches` in **`sgnl5110.pbd`**.
- **A new branch needs four structures** (from the DB handover): `branches` row, `branchstores`
  row(s), `lastdocnumbers` counters, replication setup — **plus a licence activation** (§6).
  Use the app's branch screens; direct SQL is the emergency route only.

## 6. Licensing — how it works and where the limits live

Full detail: `LICENSING-MAP.md` + `LICENSE-DATAFLOW.md` (pilot folder) and
[`licensing-infrastructure-recovery.md`](licensing-infrastructure-recovery.md). Summary:

1. **Server authority (source of truth):** the `mylicense` SOAP services on the company's IONOS
   servers hold the seat/branch allowances in their **own SQL Server DB** — not in `SOFTECHDB9`.
   Activation is a 4-step wizard ("License Request → License Activation"); the service returns a
   signed LUID record carrying **`luid_no_of_users` (the concurrent-user cap)**, `licexpiry`,
   per-branch `bractivated`, and writes back a `New-LUID`.
2. **Local signed file:** `C:\SSB9\SofTech\<LIC_FILE>`, bound to `<CUST_CODE>` + `<LUID>`;
   machine binding via `diskid32.exe` disk serial, LUID cached in a hidden registry key.
3. **Client enforcement:** `cls_licenses`, `w_license*`, `f_activate_pos_device`,
   `f_check_internet`, `_lic_validate_sp`, dates/clock-rollback validation, `luid_stop`;
   the cap message is *"Exceeding No. of Licensed Users"*. Licence code concentrates in
   **`sgnl0610.pbd`** (primary), `sgnl0080/0605`, `set200/set020`.
4. **Activation also gates DB logins** (the service bus manages SQL Server logins on the licence
   server) — licence state and database access are tied together.

**Issuing a new licence / more seats / a new branch** therefore requires the `mylicense` service
and its signing key → **IONOS account recovery** ([`IONOS-RECOVERY-PACK.md`](IONOS-RECOVERY-PACK.md),
ownership-based, no password needed). Once recovered: issue seats through the existing mechanism;
long-term, re-key the client to owner-controlled keys after source recovery. **No bypass** —
patching the check is out of scope and risks every branch's activation.

## 7. Deployment to branches and sync (NEW detail from extraction)

- **Replication is its own subsystem:** 22 `srep*` libraries; the SQL-heavy engines are
  **`srep2_10.pbd` (143 stmts), `srep3_10.pbd` (147), `srep4_10.pbd` (50)**.
- **Screens:** `w_branch_to_main30` / `w_branch_from_main30` (branch side),
  `w_main_to_branch30` / `w_main_from_branch30` (HQ side), `w_main_with_branches`,
  `w_r_branch_from_hq_control` (control report), plus older `main20` variants
  (`w_branch_from_main20`, `w_main_to_branch20_since`) — **[inferred]** two protocol generations
  coexist; "30" is current.
- **What replicates** (DataWindows `dw_branch_to_main30_*`): `br`, `branchesales`,
  `companiesitems`, `d2`, `localcustomers`, `localcustomerspoints`, `stktrans`, `stktransm`.
- **Mechanics:** `table_dumped` timestamp columns mark replicated rows; `branch_main30` /
  `branch_main30_olddata` are the transfer staging tables (`srep3_10` deletes/inserts them);
  functions `f_replicate_t`, `f_replicate_ttype_02/03/04` **[inferred: per-type transfer modes]**;
  status proc `rs_check_repl_stat`; executables `ssbsb9_replicate.exe` + `ssb9_service_bus.exe`.
- **Client install:** `C:\SSB9` on each branch PC with its own `SOFTECH9.INI` (branch code, DB
  host) and machine-bound `.Lic`. Installer/build process **[unknown]** — no build machine or
  installer source found yet; ask the owner / search the developer's machines (Phase 0).

## 8. Risks and recommended first fixes (ranked)

1. **Sybase ASE 12.5.2 (2004), single HQ server** — existential hardware risk. *Fix:* prove a
   backup restores onto a spare box (`test-environment-setup.md` is the first drill).
2. **Licence machine-lock + signing key we don't hold** — a disk/PC change can disable a branch
   with no re-issue path. *Fix:* IONOS recovery (key + service) and Phase-0 key hunt, in parallel.
3. **DB password in clear text on every client** — rotation waits on source recovery (the exe
   reads the INI). *Fix:* restrict LAN access meanwhile; rotate only after rebuild.
4. **No source, no version control for the ERP itself** — *Fix:* Phase-0 search, then the
   decompile pilot; recovered code goes into git from day one (originals kept as reference).
5. **Single-admin dependency** (9 admin accounts, hash scheme unknown) — *Fix:* keep
   `admin-recovery.sql` tested on the copy; document which admin passwords are known.
6. **Untrusted decompiler tools** — *Fix:* isolated no-network VM, snapshot first, NDA + pilot
   acceptance criteria before any purchase.
7. **Jan 2027 domain renewals** — paid to Jan 2027, but confirm the IONOS payment method is a
   company card, not the developer's personal one (before Dec 2026).

## 9. Open questions for the owner

1. **Ownership/IP contract** for SOFTECH / softechsmartbusiness subsidiary — needed for the IONOS
   case and to reconcile "commercial per-user product" with "in-house, we own it".
2. Who can access the **developer's PC/laptop, external drives, and (with family consent) email /
   cloud / code-host accounts**? (Phase 0 — the source or key may skip the whole decompile.)
3. Does the **hard-copy licence + original sales invoice** exist (the `.Lic` header says they
   should)? Any dealer/reseller contact?
4. **Backup file path** for `SOFTECHDB9` + engine choice (original 12.5.2 media vs SAP ASE 16
   trial) to start the test restore.
5. When was the last **replication restore drill** onto a spare server?
6. Budget approval: **Appeon PB 2022 R3 IDE licence** + decompiler (only after the pilot passes).
7. Run the **15-minute app test** (add one test user on a quiet moment, then disable) to confirm
   whether normal user admin is licence-capped at all?

---

## Companion documents (the "developer's memory")

| Doc | Role |
|---|---|
| [`HANDOVER-database.md`](HANDOVER-database.md) | full DB-side handover (tables, users, branches, settings, licensing evidence) |
| [`2026-12-13-decompile-plan.md`](2026-12-13-decompile-plan.md) | source-recovery plan, phases 0–5, tool research, rules |
| [`phase0-source-hunt.md`](phase0-source-hunt.md) | where/how to search for the original source + signing key |
| [`licensing-infrastructure-recovery.md`](licensing-infrastructure-recovery.md) | licensing architecture + IONOS recovery route |
| [`IONOS-RECOVERY-PACK.md`](IONOS-RECOVERY-PACK.md) | evidence checklist + draft support letter |
| [`test-environment-setup.md`](test-environment-setup.md) | test-DB restore plan + the fast app-side cap test |
| [`admin-recovery-README.md`](admin-recovery-README.md) / [`admin-recovery.sql`](admin-recovery.sql) | safeguarded admin re-enable (prepared, not run) |
| `Softech-Decompile-Pilot\` (out of repo) | `VENDOR-BRIEF.md`, `VM-SPEC.md`, `EXTRACTION-FINDINGS.md`, `LICENSING-MAP.md`, `LICENSE-DATAFLOW.md`, `MYLICENSE-SERVICE-RECOVERY.md`, inventories + hashes |

**Standing rules:** never modify production `SOFTECHDB9` directly — work on a restored copy,
back up first; never touch `C:\SSB9` (working client); decompiler tools only in the isolated VM;
no licence-check bypass; recovered source into git from day one.
