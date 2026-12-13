# SOFTECH recovery — master index & action plan

Date: 2026-12-13. The in-house ERP/POS **SOFTECH Smart Business** (owned by the company) lost its
maintainer. This folder is the recovery record: how the system works, how to regain control, and
how to unblock new branches, more concurrent users, and licence renewal. Start here.

## The one thing that unblocks almost everything
New branches, more concurrent-user seats, and licence renewal **all** require the `mylicense`
service to issue a freshly **signed licence (LUID)**. That service, its licence database, and the
signing key live on the company's **IONOS** account, which the late developer solely controlled.
**Recovering the IONOS account is the critical path.** It also holds the developer's email (the
reset path to everything else) and the likely location of the source and signing key.

> **Urgent, low-effort:** confirm the IONOS account's **billing/payment method** is valid and put a
> company card on it. Domains are paid to **Jan 2027**, but a lapsed card could drop the domains,
> email and licence servers — failing activation at every branch at once.

## Status of each thread
| Thread | State | Blocked on | Owner |
|---|---|---|---|
| **IONOS account recovery** | Pack ready; DNS evidence captured | Gather documents + open IONOS case | **You** |
| More concurrent users / new branch / renewal | Mechanism fully understood | IONOS recovery (signed LUID) | You → then Claude verifies |
| `mylicense` service retrieval + (fallback) decompile | Retrieval checklist ready | IONOS recovery (files are on the server) | You → then Claude analyses |
| Client source recovery (decompile `.pbd`) | Pilot package + direct extraction done | NDA + vendor + PB 2022 R3 + VM | **You** (vendor) → then Claude |
| Admin lock-out safety net | Guarded SQL ready (re-enable disabled admin) | Run on a test copy first | You/Claude on test DB |
| Test environment (restore DB copy) | Runbook ready | A DB backup file + install OK | You send backup → Claude builds |

## Priority order
1. **IONOS account recovery** — unblocks seats, branches, renewal, and holds the keys/email.
2. **Protect billing** (today) — stop any chance of a renewal lapse.
3. **Client source hunt** (parallel, free) — search the developer's machine/email/cloud for the
   PowerBuilder `.pbl` source and the signing key; finding them can make the paid decompile and the
   service rebuild unnecessary.
4. **Decompile vendor pilot** — only if the source isn't found.
5. **Test environment** — whenever a DB backup is available; needed for any safe change later.

## Documents in this folder (in the repo)
- `README.md` — this index.
- `HANDOVER-database.md` — how SOFTECHDB9 works: users, groups, branches, the permission matrix,
  capacity, and the licensing architecture.
- `IONOS-RECOVERY-PACK.md` — evidence checklist, drafted support request, what to ask, current DNS
  snapshot, post-recovery steps.
- `licensing-infrastructure-recovery.md` — the licensing backbone and the recovery reasoning.
- `OWN-STACK-REKEY-ROADMAP.md` — own our system + licence service + hosting: the two client checks,
  the re-key migration after source recovery, and gradual replacement via the extension.
- `2026-12-13-decompile-plan.md` — phased plan to recover the client source from the `.pbd` files.
- `phase0-source-hunt.md` — field checklist to find the original source + signing key.
- `test-environment-setup.md` — restore a DB copy locally; the no-install in-app licence test.
- `admin-recovery.sql` + `admin-recovery-README.md` — guarded re-enable of a disabled admin.

## Out-of-repo (proprietary / detailed internals — `…\Claude Development\Softech-Decompile-Pilot\`)
Kept off GitHub on purpose (binaries and licence internals):
- `pilot-pbd\` + `sha256-manifest.txt` + `VENDOR-BRIEF.md` + `VM-SPEC.md` — the decompile pilot.
- `EXTRACTION-FINDINGS.md`, `pbd-object-names.txt`, `pbd-sql-inventory.txt` — what was pulled
  directly from the libraries (8,477 object names, 8,423 SQL statements).
- `LICENSING-MAP.md` — where the licence logic lives (which libraries/objects).
- `LICENSE-DATAFLOW.md` — exactly what is sent to / matched with the `mylicense` service.
- `MYLICENSE-SERVICE-RECOVERY.md` — what to retrieve off the licence server + .NET decompile steps.
- `real-values.private.md` — the real hosts/logins/ids (git-ignored).

## After IONOS recovery — how we verify the concurrent-user fix
Once you control the licence service and raise a branch's seats:
1. **Read the licence record** — confirm the signed LUID for that customer/branch now shows the new
   `luid_no_of_users` and the correct `licexpiry` (Claude can read the licence DB schema and check).
2. **Re-activate the branch client** — run the app's License Request → Activation so the branch
   pulls the refreshed LUID.
3. **Confirm in the app** — the "Exceeding No. of Licensed Users" block should no longer appear when
   the previously-capped number of users log in concurrently; test with one extra session.
4. **Record it** — note the old vs new seat count and date (audit), and keep the printed EUL receipt.

## What Claude can resume the moment a thread unblocks
- IONOS restored → read the licence DB, verify/raise seats, retrieve & analyse the `mylicense`
  service, map the signing.
- Vendor returns source → organise it into git, fix compile errors, rebuild-and-compare.
- Backup provided → restore the test DB copy and run the licence/seat tests safely.
