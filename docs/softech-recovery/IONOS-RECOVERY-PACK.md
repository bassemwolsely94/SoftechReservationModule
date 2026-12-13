# IONOS account-recovery pack

Date: 2026-12-13. Goal: regain control of the company's IONOS account that hosts the licensing
backbone, so you can issue branches more concurrent-user seats and recover the signing key. You do
**not** need the late developer's password — this is ownership-based recovery.

## What the account holds (reclaim all of it)
- **Domains / registrar:** `softechsmartbusiness.com`, `softech-group.com`, `compuscope.net`
  (registrar IONOS SE; expiry Jan 2027).
- **DNS:** IONOS (ns*.ui-dns.*).
- **Company email:** IONOS UK mailboxes (`mx00/mx01.ionos.co.uk`) — including the developer's.
- **Servers (VPS):** `87.106.74.236` (main web + licence service) and `109.228.35.158` (api) — these
  host the `mylicense` web service and its licence/seat database.

## Current state — verified by public DNS 2026-12-13 (evidence for the case)
All three domains are live and still on IONOS, which supports the ownership claim:
- All three resolve to the same web server (`87.106.74.236`).
- Nameservers are IONOS (`ns*.ui-dns.com/.org/.biz/.de`); mail is IONOS UK (`mx00/mx01.ionos.co.uk`).
- Registrar IONOS SE; domains created 2012, expiry Jan 2027, renewed Jan 2026 (no imminent lapse,
  but confirm the payment method so the Jan 2027 renewal cannot fail).

## Evidence to gather before contacting IONOS
Have these ready as PDFs/scans:
1. **Company registration / commercial record** (proves the company exists and who its officers are).
2. **The ownership / IP contract** for SOFTECH / the softechsmartbusiness subsidiary.
3. **Proof of payment for the IONOS services** — bank/card statements or invoices showing IONOS
   charges (ties the account to the company).
4. **Domain ownership proof** — the three domain names, and any renewal receipts.
5. **The deceased account-holder's details** — name, and a **death certificate** (IONOS will ask for
   this for a deceased-holder case) and your authority to act for the company.
6. **A new company admin** — name, company email, and phone to become the account contact.

## Draft support request (adapt the [bracketed] parts, then send from a company address)
> Subject: Business account recovery — deceased sole administrator (domains + hosting we own)
>
> Hello IONOS Support,
>
> Our company, [COMPANY LEGAL NAME], owns the IONOS account that holds the domains
> softechsmartbusiness.com, softech-group.com and compuscope.net, their DNS and email, and the
> servers at 87.106.74.236 and 109.228.35.158. The account was set up and solely administered by our
> head of development, [NAME], who has passed away; we do not have his login credentials.
>
> We are the rightful owner and need to recover administrative control and update the account
> contact to [NEW ADMIN NAME, EMAIL, PHONE]. We can provide: company registration, our ownership
> contract, proof of payment for the IONOS services, domain-ownership proof, and [NAME]'s death
> certificate.
>
> Please tell us your process and required documents for a deceased-account-holder business
> recovery, and confirm the current billing/payment method on file so we can ensure renewals do not
> lapse. Thank you.
>
> [COMPANY], [YOUR NAME & ROLE], [CONTACT]

Phone support is usually faster than email for this; keep a case/ticket number.

## Ask IONOS specifically for
- The **deceased-holder / change-of-ownership** process and document list.
- To **transfer the account** to the new company admin (not just a password reset).
- The **payment method** on file (replace it with a company card today to protect the Jan 2027
  renewals).
- Access to the **VPS console** for both servers.

## After you're back in — the concurrent-user goal
1. On the licence server, open the `mylicense` web service and its database (the seat/branch
   allowance records live here, not in SOFTECHDB9).
2. Issue each branch the concurrent-user seats you need through the existing mechanism, and confirm
   the new count takes effect (the client reads it on next activation). I can help read the schema
   and verify this once you have access.
3. Recover the **signing key** from that server (likely stored there) — it unlocks owner-issued
   licences long-term and the Prompt-3 License Manager.
4. **Retrieve the `mylicense` service itself** (its `.asmx` + `bin\` DLLs, `web.config`, the licence
   SQL database, and the signing key/cert) so it can be run and, if ever needed, rebuilt. The
   retrieval checklist and the (fallback) .NET decompile steps are in the out-of-repo pilot folder:
   `MYLICENSE-SERVICE-RECOVERY.md`. Note: the service runs on the IONOS server, so there is nothing
   to decompile until these files are retrieved — recovery is the prerequisite, and running the
   recovered service is preferred over rebuilding it.

## Parallel: the developer's other master-access routes
Recovering his **IONOS mailbox** (step above) is the master key, because it's the password-reset
path for the rest. Then reclaim, in order:
1. **Email** (IONOS) → reset everything else from it.
2. **Source-code host** — search the recovered mail for GitHub/GitLab/Bitbucket/Azure DevOps
   invites or notifications; the `.pbl` source may be there (would make the decompile unnecessary).
3. **Code / licence signing key** — on the licence server and/or his build machine.
4. **Any other registrar or cloud** accounts, and **2FA** tied to his phone/email (ask the mobile
   carrier to recover the number, then reset).
5. His **build machine** (Phase-0 source hunt) for the PowerBuilder `.pbl` workspace.
