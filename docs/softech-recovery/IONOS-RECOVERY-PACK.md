# IONOS account-recovery pack

Date: 2026-12-13. Goal: regain control of the company's IONOS account that hosts the licensing
backbone, so you can issue branches more concurrent-user seats and recover the signing key. You do
**not** need the late developer's password — this is ownership-based recovery.

## File it here — the exact IONOS channel (verified 2026-12-13, IONOS UK Help Centre)

IONOS runs a dedicated **account-holder bereavement / ownership-transfer** process. This is the
official, credential-free route. Source:
`https://www.ionos.co.uk/help/my-account/access-passwords/ionos-account-holder-bereavement-process/`

- **Open the case by email: `bereavement@ionos.co.uk`.** IONOS reviews and responds **within ~48
  hours** (Mon–Fri, excl. bank holidays). Good-quality **digital copies** of documents are enough —
  no paper originals needed.
- **Business/company accounts are explicitly handled:** *"If the account is registered to a business
  or company, the business owner or an active Company Director should contact us."* So an active
  director of the company can file. If the account is in the developer's **personal** name instead,
  the personal representative / next of kin files (proof of that status may be required).
- **Documents IONOS may ask for (their list):** details of the account holder; **proof of death**
  (death certificate — they verify it against the General Register Office); **your details and, in
  some circumstances, proof of your ID**; and **your instructions for the account or its assets**.
  For a business, also bring company registration + proof you are an active director (see evidence
  checklist below).
- **⚠️ Instruct TRANSFER (ownership change), NOT closure.** The two outcomes are *transfer ownership*
  or *close the account*. **Closure deletes the hosting / email / server data** — that would destroy
  the licence servers and mailboxes. State clearly: **transfer the account to the company's new
  administrator and keep every product running** (domains, DNS, email, both VPS). Then **update the
  payment method to a company card** so renewals cannot lapse.
- **Faster parallel route — phone (24/7):** IONOS UK **0808 303 0000** (international
  **+44 1452 945625**). Call to open/escalate the case and get a ticket number; follow up in writing
  to `bereavement@ionos.co.uk`. Online support portal: `https://contact.ionos.co.uk/contact`.
- **Confirm which IONOS entity holds the account.** The registrar is **IONOS SE** and mail is
  **IONOS UK**; the account is most likely IONOS UK (use the channel above). If IONOS says the
  account sits with another IONOS entity (e.g. DE/SE), ask them to route the bereavement/ownership
  case to the right team — the ownership-proof approach is the same.

**First decide:** is the IONOS account registered to the **company** or to the **developer
personally**? That determines who files (active director vs personal representative) and which
proof is needed. Check any old IONOS invoice/receipt or the bank/card statement that pays it.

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

## Draft support request — send to `bereavement@ionos.co.uk` from a company address

Adapt the [bracketed] parts. If the account is in the **company's** name, an active Company Director
sends it; if in the developer's **personal** name, the personal representative / next of kin sends it.

> **To:** bereavement@ionos.co.uk
> **Subject:** Ownership transfer — deceased sole administrator of a business account (domains + hosting we own)
>
> Hello IONOS Bereavement Team,
>
> Our company, [COMPANY LEGAL NAME], owns the IONOS account that holds the domains
> softechsmartbusiness.com, softech-group.com and compuscope.net, their DNS and company email, and
> the servers at 87.106.74.236 and 109.228.35.158. The account was set up and solely administered by
> our head of development, [DECEASED NAME], who has passed away; we do not have his login credentials.
> We are not certain whether the account is registered to the company or to [DECEASED NAME]
> personally — please **locate the account by the domains above** and confirm the registered holder.
>
> We request a **transfer of ownership / administrative control to the company's new administrator,
> [NEW ADMIN NAME, EMAIL, PHONE]** — please **keep the account and every product active** (domains,
> DNS, email mailboxes, and both servers). **Please do not close the account or delete any data**, as
> the servers host live business systems. I am [YOUR NAME & ROLE], an active Company Director /
> authorised representative of [COMPANY LEGAL NAME].
>
> We can provide: company registration / commercial record, our ownership contract for the software
> and domains, proof of payment for the IONOS services, domain-ownership proof, [DECEASED NAME]'s
> death certificate, and my proof of ID / director authority. Please confirm the exact documents you
> need and the next steps.
>
> Please also confirm the **billing/payment method on file** and update it to a company card so
> renewals (domains are paid to Jan 2027) cannot lapse. Thank you.
>
> [COMPANY LEGAL NAME], [YOUR NAME & ROLE], [CONTACT EMAIL + PHONE]

**Also call (24/7) 0808 303 0000 / +44 1452 945625** to open/escalate and get a ticket number; the
email above is the written record. Keep every case/ticket number. Attach digital copies of the
documents you already have; IONOS will tell you if anything else is needed.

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
