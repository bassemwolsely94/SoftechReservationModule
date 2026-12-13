# Regaining control of your own licensing infrastructure

Date: 2026-12-13. Context: the company **owns** softechsmartbusiness.com (a subsidiary) and the
SOFTECH product, but the late head of development held **all master access** for security. The
per-branch **concurrent-user cap** is issued by your own online licence service — so raising it is a
matter of **getting back into your own accounts**, not decompiling or bypassing anything.

## Where it all lives (from public DNS of your own domains, 2026-12-13)
| Asset | Resolves to / hosted at |
|---|---|
| softechsmartbusiness.com, softech-group.com, compuscope.net (web) | **87.106.74.236** (IONOS/1&1) |
| api.softechsmartbusiness.com | **109.228.35.158** (IONOS/1&1) |
| DNS (nameservers) | **IONOS** (ns*.ui-dns.org/.de/.com/.biz) |
| Email (MX) | **IONOS UK** (mx00/mx01.ionos.co.uk) |
| Licence web service (from the app binaries) | `…/mylicense_webservice/n_mylicense_webservice.asmx` + `…/mylicense_doctorws/…` on the above server |
| ssb-tenants.com | does not resolve (unregistered or lapsed) |

**One provider holds nearly everything: IONOS.** The domains, DNS, company mailboxes, and the VPS
hosting the licence service are all there. Recover that account and you recover the licensing
mechanism.

## ⚠️ Urgent risk — act first
Your branches phone home to `softechsmartbusiness.com` to validate licences. If the IONOS account's
**billing lapses** (e.g. it was on the developer's personal card) the domains/servers could expire
and **every branch's activation could fail at once** — a chain-wide outage. Before anything else:
1. Confirm the **IONOS account is paid and current**; make sure a renewal card that is *not* the
   developer's is on file.
2. Check the **domain expiry dates** for the three domains.
This is the single highest-risk item in the whole recovery.

## Recovery steps (legitimate — official provider recovery only; no break-ins)
1. **Recover the IONOS account.** Contact IONOS with proof the company owns it (company
   registration, the ownership/IP contract, past invoices/payment records, domain-ownership proof).
   This restores control of the domains, DNS, mailboxes, and the VPS console. IONOS has a formal
   process for a company reclaiming an account set up by a (now deceased) employee.
2. **Recover the developer's company mailbox** (on IONOS). Email is the password-reset path for most
   other services (source-code host, registrar, cloud, 2FA), so this unlocks the rest.
3. **Reach the licence servers** (87.106.74.236, 109.228.35.158) via the IONOS VPS console → reset
   the server admin password you don't have. On those servers you'll find the **licence web service,
   its database (the seat/branch licence records), and the signing mechanism/key**.
4. **Raise the concurrent-user seats** for each branch through the existing **License Manager /
   License Request → Activation** flow the system already uses (the app has these screens). This is
   the clean path to "more concurrent users" — operating your own mechanism, no decompile.
5. **Round up the remaining master-access routes** the developer held (see Phase-0 too): the SOFTECH
   source (`.pbl`), the code/licence **signing key**, any **source-code host** (GitHub/GitLab/
   Bitbucket — search his recovered mail), the **domain registrar** login, and any **2FA** tied to
   his phone/email (ask the mobile carrier / reset via recovered mail).

## What Claude can help with once you have access
- Read the licence database/schema on the recovered server and document how seats/branches are
  counted and signed.
- Help issue the additional concurrent-user licences through the existing mechanism, and verify the
  new count takes effect at a branch.
- Draft an **owner-operated License Manager** runbook so your team can issue seats/branches itself.
- Continue the SOFTECH **source recovery** (decompile plan) so you own the code end-to-end and can
  re-key licensing to keys you control.

## What Claude will not do
- Attempt to break into, brute-force, or probe these servers/accounts (recovery goes through IONOS
  and official channels).
- Decompile and patch the software to **defeat** the concurrent-user check — unnecessary once you
  can issue valid licences as the owner, and it's a circumvention step.

## First action
Open an **IONOS account-recovery case** with company-ownership proof, and confirm billing/renewal is
current today. Everything else unlocks from there.
