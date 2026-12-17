# Phase 0 — finding the original SOFTECH source and signing key

Date: 2026-12-13. This is the **most important** recovery step: the original PowerBuilder source
and the licence **signing key** are worth far more than any decompile. Confirmed so far: the office
client PC is **not** the build machine (no PowerBuilder IDE installed, single C: drive), so the
search moves to the **developer's own machine(s) and accounts**.

Treat this with the family's consent and keep a record of where each item was found.

> **Why this is now THE critical path (2026-12-14):** our own reverse-engineering confirmed the
> PowerScript's embedded SQL is stored as **encrypted `cloud;sqlHandle` blobs** (737 key-groups,
> entropy ~7.8) that resist known-plaintext / many-time-pad / decompression attacks
> (`Softech-Copycat\POWERSCRIPT-RE-ATTEMPT.md`). So a decompiler alone will **not** recover the SQL
> without the key. **The original unencrypted `.pbl` source sidesteps all of this** — finding it is
> worth more than any decompile. The signing key is equally critical for issuing licences.

**Ready-to-run search:** `Softech-Copycat\tools\phase0_search.ps1` — a comprehensive **read-only**
sweep of every drive for `.pbl/.pbw/.pbt/.sr*`, keys (`.pfx/.snk/.pem/.p12`), licence generators
(`makelic/keygen/licgen`), the PB IDE (`PB220.exe`), and `SSB9*` archives; writes `phase0_findings.txt`.
Run it on each machine below (with consent) instead of the manual `dir` commands.

## Concrete source locations — recovered from DLL PDB paths (2026-12-14)
Read-only string inspection of `C:\SSB9\SofTechLib*.dll` exposed the developer's **build paths**
(embedded PDB strings). These are the exact folders to target on **his machine** (this office PC has
only `C:`; the source was on his `D:`/`E:` drives):
- **`D:\SSB\`** — main SSB source tree (`SofTechLib`, `SofTechLib2` live here).
- **`D:\SoftWare\PB125\SSB7\`** — PowerBuilder **12.5** source for **SSB7** (older version).
- **`D:\SoftWare\PB2022\SofTech\SSB9\`** — **the exact SSB9 / PB 2022 source path** (confirmed from an
  exe string: `…\SSB9\Mmedia\SSB9_Icon.ico`). **This is the primary target.**
- **`E:\My_Work\LEARN\C#\Project_DLL_To_PowerBuilder\`** — the C# helper-DLL projects.
Also: `pbcrypt.dll` = **Crypto++** (AES/Rijndael/CTR/OFB/CFB) and `SofTechLib4.dll` = e-invoice
signing/QR/email — so the **sqlHandle key is in the PowerScript p-code**, not these DLLs. A hardcoded
**backup password** exists in `fun_ssb.dll` (value kept out of git; see private notes) — useful for
restoring old `SOFTECHDB8` backups.

## What we are looking for (how to recognise it)

| Target | Looks like | Why it matters |
|---|---|---|
| **PowerBuilder source** | files ending `.pbl`, `.pbt`, `.pbw`, and exported `.sr*` (`.srw/.sru/.srd/…`); folders named `SSB9src`, `source`, `dev`, `build` | the real, editable code — avoids decompiling entirely |
| **PowerBuilder IDE** | "Appeon PowerBuilder 2022 R3" / `PB220.exe` installed; an Orca / workspace shortcut | proves which machine was the build box; its workspace points at the source |
| **Signing key / licence generator** | a key file (`.pfx/.snk/.pem/.p12`), a tool named like `makelic`, `keygen`, `licgen`, or an in-house "licence manager"; anything that produced `*.Lic` files | lets you issue licences yourself; without it, new branches/seats can't be licensed |
| **Database/build backups** | `.bak`, `.rar/.7z/.zip` dumps named by date; `SSB9_YYYY_MM_DD.rar` | may contain source snapshots or keys |
| **Version control** | a `.git`/`.svn` folder, or a GitHub/GitLab/Bitbucket login | best case — full history |

## Where to look (in priority order)

1. **The developer's primary PC / laptop** — fixed drives and all user profiles. Search every drive
   for the file types above. Check `Documents`, `Desktop`, a `D:`/`E:` data drive, and any
   `*.pbw` workspace.
2. **External drives and USB sticks** he used — developers keep source and keys on these.
3. **The HQ server's other drives/folders** (not just `C:\SSB9`) — sometimes a `source` or
   `backup` share lives there.
4. **His accounts (with consent):** email (search "powerbuilder", "pbl", "license", "SSB9",
   "activation"), Google Drive / OneDrive / Dropbox, and any GitHub/GitLab/Bitbucket.
5. **His password manager / notes** — for the signing key passphrase or a code-signing cert.
6. **SofTech paperwork** — the hard-copy licence and the original sales invoice the `.Lic` file
   says should exist; and any dealer/reseller contact, now that you own the product.
7. **The IONOS licence servers (parallel target):** the **signing key** and the **`mylicense` service
   source** live on the company's IONOS servers (`87.106.74.236` / `109.228.35.158`), not on any office
   PC. Recovering them is the **IONOS ownership-recovery** track (`IONOS-RECOVERY-PACK.md`) — once in,
   retrieve the key + the service code + the seat DB. This runs in parallel with the machine search.

## How to search a Windows machine quickly (read-only)

Open a Command Prompt on the machine and run, per drive letter:

```
dir C:\*.pbl /s /b
dir C:\*.pbw /s /b
dir C:\*.pbt /s /b
dir C:\*.pfx /s /b
```

`dir /s /b` only lists names, changes nothing, and does not download cloud files. Repeat for `D:`,
`E:`, and any USB drive letter. If any `.pbl`/`.pbw` turns up, **stop and copy that whole folder to
a safe drive before doing anything else** — that is the source.

## Decision points

- **Source found** → skip decompiling. Install PowerBuilder 2022 R3, open the `.pbw`, build against
  a **test** database, and do Prompts 1–4 on the real code.
- **Source not found, key found** → still decompile for the code, but you can at least issue
  licences with the recovered key (build the owner "License Manager", Prompt 3).
- **Neither found** → proceed with the decompile pilot in
  [2026-12-13-decompile-plan.md](2026-12-13-decompile-plan.md); plan to re-key licensing to a key
  you control once the source compiles.

## Status

- [x] Office client PC checked — no IDE; full C: sweep found **0** `.pbl/.pbt/.pbw/.sr*` source
  files and **no** signing key/licence-generator (only standard CA bundles). Source + key are not
  on this PC → they must come from the IONOS licence servers or the developer's own machine.
- [ ] Developer's PC / laptop searched
- [ ] External drives / USB searched
- [ ] HQ server other drives searched
- [ ] Developer's email & cloud accounts searched
- [ ] Hard-copy licence + sales invoice located
