# Regaining control of your own licensing infrastructure

Date: 2026-12-13. Context: the company **owns** softechsmartbusiness.com (a subsidiary) and the
SOFTECH product, but the late head of development held **all master access** for security. The
per-branch **concurrent-user cap** is issued by your own online licence service — so raising it is a
matter of **getting back into your own accounts**, not decompiling or bypassing anything.

## Owner control: raising seats, reactivation and modification ARE possible

As the owner of the product **and** the licence service, you can change the concurrent-user seat
count, reactivate a lapsed licence, and modify licence terms. This is a supported owner operation,
not a circumvention. The mechanism is to **operate the signer you own**, in one of two ways:

1. **Operate the existing `mylicense` service** (after the ownership-based IONOS recovery below).
   You then hold the running service + its signing key + the seat database. Issue each branch a new
   LUID with the `luid_no_of_users` you need through the service's built-in **`licreissue`** path;
   verify it with **`fml_get_luid_status`**. The unmodified clients accept a validly signed LUID
   normally — nothing is patched and no branch is desynced. (API surface:
   `MYLICENSE-SOAP-CONTRACT.md` in the pilot folder.)
2. **Re-key to owner-controlled keys** (after the source recovery compiles). Point the client's
   activation at a licence service + signing key you control and issue your own licences. Do this
   **on the test copy first, one branch at a time, with the original kept for rollback**, so current
   access is never at risk. This is the sustainable owner-controlled end-state.

**Why not patch the check or forge the `.Lic`/LUID:** the file is signed; without the signing key a
modified `.Lic` will not validate, so the only way to make it work is to patch the client's
verification — the one step that can desync every branch's activation and cost you the access you
have now. It is also unnecessary, because you own the service that signs. Operate/re-key the signer
instead; both routes above raise seats / reactivate / modify **without** touching the running
clients until proven on the copy.

**Have the ownership/IP contract on file.** It is the single document that makes this unambiguous
and protects you if a dealer, auditor, or the IONOS recovery ever asks (see Open questions in
`HANDOVER.md`).

## Where it all lives (from public DNS of your own domains, 2026-12-13)
| Asset | Resolves to / hosted at |
|---|---|
| softechsmartbusiness.com, softech-group.com, compuscope.net (web) | **87.106.74.236** (IONOS/1&1) |
| api.softechsmartbusiness.com | **109.228.35.158** (IONOS/1&1) |
| DNS (nameservers) | **IONOS** (ns*.ui-dns.org/.de/.com/.biz) |
| Email (MX) | **IONOS UK** (mx00/mx01.ionos.co.uk) |
| Licence web service (from the app binaries) | `…/mylicense_webservice/n_mylicense_webservice.asmx` + `…/mylicense_doctorws/…` on the above server |
| ssb-tenants.com | does not resolve (unregistered or lapsed) |

**Registrar confirmed: IONOS SE** (IANA ID 83) for both `softechsmartbusiness.com` and
`softech-group.com` — the *same* company as the DNS/mail/VPS hosting. So one provider (IONOS) holds
nearly everything: domain registration, DNS, company mailboxes, and the VPS hosting the licence
service. Recover that account and you recover the licensing mechanism. (If the team "doesn't recall
using IONOS", it was likely set up via an IONOS reseller or a brand login — the registry still shows
IONOS SE as registrar.)

Registry facts (RDAP, 2026-12-13): both domains created **2012**, **expiry 2027-01-01 / 2027-01-04**,
last renewed **2026-01** (so auto-renew is probably on), status `clientTransferProhibited` (normal
registrar lock). Registrant contact is not public.

## Risk — not a fire, but confirm
Because the domains are paid to **Jan 2027** and were renewed in Jan 2026, there is **no imminent
expiry**. The remaining risk is only if the **renewal payment method was the developer's personal
card** — then a future charge could fail. Confirm the IONOS billing/payment method is a company one.
Not urgent this week, but do it before Dec 2026.

## Recovery steps (legitimate — official provider recovery only; no break-ins)
1. **Recover the IONOS account — you do NOT need the developer's login.** Contact IONOS customer
   support and open an account-ownership recovery / deceased-account-holder case. Prove the *company*
   owns it with: company registration/commercial record, the ownership/IP contract, past
   invoices/bank or card statements showing the IONOS payments, the domain names, and the mailbox
   addresses. IONOS (as both registrar and host) can verify ownership and restore access or transfer
   the account to a new company administrator. This is the credential-free route — recovery is proof
   of *ownership*, not knowledge of his password. Ask also which payment method is on file.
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
