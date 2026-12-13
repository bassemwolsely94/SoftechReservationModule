# Own-stack re-key / replacement roadmap

Date: 2026-12-13. Status: ROADMAP (long-term). Captures the owner's goal — **own the whole stack:
our own system, our own licence service, our own hosting, and issue our own licences** — and the
*correct* way to reach it without breaking the running branches.

This is a legitimate owner goal. It is the **re-key / replacement end-state**, not a shortcut. Read
the two client checks below before attempting any part of it.

---

## 1. The goal (legitimate)

- Run a licence service **we control**, on a **new IONOS account we own**, with a **signing key we
  hold**, issuing licences with whatever concurrent-user seats, expiry and branch activations we need.
- Add features freely to our own system.
- Stop depending on the late developer's accounts / the original vendor key.

## 2. The two client checks — why a new service alone is NOT enough

The **compiled SOFTECH client** at each branch enforces two things a new account/service cannot
satisfy on its own (both verified 2026-12-13):

1. **Hardcoded activation domain.** The client calls
   `softechsmartbusiness.com/mylicense_webservice/n_mylicense_webservice.asmx` (and the `doctorws`
   twin). `SOFTECH9.INI` has **no licence-server setting** — the URL is baked into the binary /
   `ssb9_service_bus.exe`. A **new** IONOS account does not own that domain, so the new service never
   receives the request unless we control the domain or change the client.
2. **Embedded vendor public key.** The client verifies the returned **signed LUID** against the
   vendor public key compiled into it. A service signing with a **new** key produces signatures the
   unmodified client **rejects**.

**Consequence:** speaking the same SOAP contract (`MYLICENSE-SOAP-CONTRACT.md`) is *necessary but not
sufficient*. To make the client accept our service we must change the client itself — **repoint the
activation domain AND replace the trusted public key**. That requires the **recovered, rebuilt
source**. There is no new-account-only shortcut.

> **Boundary:** we do not forge LUIDs, hijack the domain, or patch the *unmodified* client to skip the
> check. Those are circumvention steps and risk desyncing every branch. The re-key **replaces the
> authority with our own** in a rebuilt client, proven on a copy first — a controlled migration, not
> a bypass of the running system.

## 3. Why not a big-bang "copycat"

SOFTECH is **518 compiled libraries, 738 tables, 61 stored procedures, 65 triggers** and decades of
pharmacy logic (POS, purchasing, stock, motalba/insurance, HR, GL, branch replication). Rebuilding it
faithfully from scratch is a **multi-year** project, and the branches run the **old client + Sybase** —
a clone would not keep them working. We would discard a running system to solve a licensing problem.
**Gradual replacement (below) is the sane scale.**

## 4. The re-key path (after source recovery) — controlled migration

Prereq: client source recovered and compiling (see `2026-12-13-decompile-plan.md`). Then:

1. **Stand up the owner licence service** on a **new IONOS account** we control, with a **new signing
   key we hold**. Reuse the documented SOAP contract (`fml_ask`, `fml_check_who`,
   `fml_get_cust_pending_licenses`, `fml_get_luid_status`; `licreissue`, `licexpiry`,
   `luid_no_of_users`, per-branch `bractivated`). The service's own DB is SQL Server (see
   `LICENSE-DATAFLOW.md`).
2. **Re-key the rebuilt client:** repoint the activation domain to our service and replace the trusted
   public key with ours. (Objects concentrate in `sgnl0610.pbd` — see `LICENSING-MAP.md`.)
3. **Prove on the test copy:** run original vs rebuilt side by side — login, a sale/purchase/transfer/
   return, reports, **licence activation**, seat count, expiry, replication. Any difference is a bug.
4. **Migrate one branch at a time**, original kept for **rollback**. After each, verify the new seat
   count via `fml_get_luid_status` and in the app (the "Exceeding No. of Licensed Users" block must not
   appear at the previously-capped concurrency).
5. **Issue our own licences** with the seats / expiry / branch activations we need. Record old vs new
   (audit) and keep the printed EUL receipt.

Current access stays intact until each branch is proven on the copy.

## 5. The immediate feature path — no decompile needed

The **Django extension (this repo) already IS the "new SOFTECH" for features**: 70 apps of
functionality around the ERP, and `apps/pos_orders` already writes POS orders into SOFTECH. New
features go here **now**, against the read-only mirror — they do not wait on source recovery or IONOS.

**Gradual replacement (strangler pattern):** over time the extension takes over more of SOFTECH's
functions (POS capture → writeback is the first step already live). This is the realistic way to "build
our own SOFTECH" — incrementally, keeping the branches running, not a big-bang clone.

## 6. How this relates to the other threads

| Thread | Role | Timing |
|---|---|---|
| **IONOS ownership recovery** (`IONOS-RECOVERY-PACK.md`) | Recover the **original** key + service → operate it as-is, raise seats with **no client change** | **Fast (~48h response)** — short-term seats |
| **This re-key roadmap** | Our **own** service + key + rebuilt client → full independence of the original key | Long-term (after source recovery) |
| **Extension features** | Add functionality now; gradual replacement | **Now** |

They are complementary: IONOS recovery is the quick win for seats; the re-key is the sustainable
end-state that no longer depends on the original key. Neither requires bypassing the running client.

## 7. Blockers (human-side)

- Source recovery: NDA **vendor pilot** (no public tool confirms PB 2022 R3) + paid **Appeon IDE** +
  **isolated VM** (`VM-SPEC.md`).
- A **new IONOS account** (owner creates) + a signing key we generate/hold.
- **Test environment** (restored DB copy) for the side-by-side proof.

## Companion docs
`HANDOVER.md` · `licensing-infrastructure-recovery.md` (owner-control section) ·
`2026-12-13-decompile-plan.md` · `IONOS-RECOVERY-PACK.md` · and, in the pilot folder,
`MYLICENSE-SOAP-CONTRACT.md`, `LICENSE-DATAFLOW.md`, `LICENSING-MAP.md`,
`MYLICENSE-SERVICE-RECOVERY.md`.
