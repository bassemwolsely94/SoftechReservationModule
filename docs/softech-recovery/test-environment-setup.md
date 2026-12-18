> **Superseded** by `test-server-runbook.md` in this folder; use the runbook, keep this file for history only.

# Test environment setup (restore SOFTECHDB9 onto a test server on this PC)

Date: 2026-12-13. Goal: a **safe copy** of the database to prove whether users/branches can be
added, and to do all future ERP work off production. Decision taken: host it **on this PC**.

This PC: 64-bit Windows, 31 GB RAM (plenty), **37.4 GB free on C:** (tight — DB is ~18.6 GB).
Only the Sybase **client** is installed (`C:\sybase`, Open Client/jConnect) — **no engine yet**.

## Fastest win first — does NOT need any of this
The urgent question "can we add more users / branches, or are we licence-capped?" can be answered
in ~2 minutes **in the app**, with no install and no restore, because adding a user is a normal,
reversible operation:
1. In SOFTECH, log in as an administrator and open the user-admin screen.
2. Add one test user (any group). Watch the result:
   - **It saves** → you are **not** user-capped; add users normally.
   - **It refuses with a licence/activation/limit message** → you **are** capped (note the exact
     message). Raising the cap needs the signing key (Phase 0) or recovered source — no bypass.
3. Either way, disable the test user afterwards (set it inactive / `user_nomore`), so nothing is left.
4. Repeat the same idea for a branch if branch count is the concern.

Do this in a quiet moment. It is the established app workflow, not a workaround. The test
environment below is still worth building for development and safe experiments.

## Choosing the test engine
| Option | Pros | Cons |
|---|---|---|
| **A. Original Sybase ASE 12.5.2 media** (same as production) | like-for-like; no version upgrade; no time limit | must locate the installer (HQ server, old media, or Sybase/SAP account) |
| **B. SAP ASE 16.0 Enterprise Edition — 90-day trial** | free, current, downloadable today | 90-day clock; loads the 12.5 dump and **upgrades** it (one-way); newer than production |

Prefer **A** if the 12.5.2 installer can be found. Otherwise **B** gets us going now.
Both downloads require **your** SAP account login and EULA acceptance — Claude cannot create the
account or accept the terms.

- Trial page: `https://www.sap.com/products/sybase-ase/trial.html`
- Windows install guide (16.0): on help.sap.com.

## Before installing (Claude will do these once you say go + give the backup path)
1. **Free up disk.** Aim for ≥35 GB free *after* the backup file is copied here. The DB needs
   ~18.6 GB of devices; loading needs working room; the dump file itself adds several GB.
2. Pick a **distinct port** for the test server (e.g. `5001`, not production's `5000`) and a test
   server name, so nothing can point at production by accident.

## Restore (method depends on the backup format — Claude detects it from the file)
- **Sybase `dump database` file** → create matching devices, `load database SOFTECHDB9_TEST from ...`,
  then `online database`.
- **`ssbsb9_backup.exe` output** → identify whether it wraps a Sybase dump or table BCP, then use
  the matching load/bcp path.
- **Raw device-file copies** → mount with `disk reinit`; trickier across versions.

## Point our extension at the test copy (never production)
`config/sybase.py` supports profiles. Set these so the test instance is a separate profile:
```
SOFTECH_PROFILE=test
SOFTECH_TEST_HOST=127.0.0.1
SOFTECH_TEST_PORT=5001
```
The live `SYBASE_HOST=<HQ_HOST>` / port 5000 stays the production (`prod`) profile. Keep
`SOFTECH_READ_ONLY` on until we deliberately test writes **against the test copy only**.

## Point the SOFTECH app at the test copy (to run the licence/add-user test in the app)
Copy `C:\SSB9\SofTech\SOFTECH9.INI`, change `[MyDB] DBServerName`/port to the test server, and run
the app from that copy — so the app talks to the test DB, not production.

## Done when
A restored `SOFTECHDB9` test database is online on this PC's test instance, our extension can read
it under the `test` profile, and the SOFTECH app can log in against it.
