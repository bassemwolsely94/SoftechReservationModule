# Cutover day sheet — office → LDC VPS

Print this page and tick each box with initials and the time. It holds **no secrets**: keys and passwords are typed by
the owner from the password manager, never written here and never pasted into a Claude chat.
The full commands are in [`GO_LIVE_CHECKLIST.md`](../GO_LIVE_CHECKLIST.md) §3 (W0–W9), the
[runbook §11](../../deploy/LINKDATACENTER_VPS_RUNBOOK.md) and the [tax cutover steps](2026-11-tax-cutover-steps.md).
If this sheet and those pages ever disagree, **stop and ask**.

*Updated 2026-12-18:*
- *Stage A is live on the VPS.*
- *The office runs as two Windows services from the `main-runtime` folder.*
- *19 writer switches are ON in the office.*
- *Call transcription moves to the VPS.*

Date: ____________ Window start: ______ End: ______ Owner: ______________ Second person: ______________

> **Second person** = someone who stays with the owner for the whole window: a staff member or a branch manager. They
> read each line aloud, tick the box and write the time, and do the in-app checks: open a screen, make one test sale
> or ISR and look it up in SOFTECH. The owner types the commands. Two people catch a skipped line.

> **The one rule:** never two SOFTECH writers. From W1 until W6 **nobody** writes to SOFTECH. Never turn the office
> back into a writer while the VPS has any writer flag on.

**VPS shell:**
- Log in: `ssh bassemwolsely94@41.196.0.34`.
- App folder: `/opt/elrezeiky/app`. The admin user can't `cd` into it, so use `sudo -iu elrezeiky` for an app shell.
- Run Django commands as `cd /opt/elrezeiky/app && sudo -u elrezeiky /opt/elrezeiky/venv/bin/python manage.py <command>`.
- Code reaches the VPS only through `sudo /opt/elrezeiky/release.sh`, never by hand.

**Office:**
- The live copy is the `.claude\worktrees\main-runtime` folder. **Its `.env` is the live settings file.**
- Run commands as `..\..\..\venv\Scripts\python.exe manage.py <command>` from that folder.
- Services `ElRezeikyPlatform` (web) and `ElRezeikyScheduler` run from that folder. Start, stop and disable them from an
  **administrator** PowerShell.

---

## Before the day (all must be ✔ or don't start)

| ✔ | Item | Where |
|---|---|---|
| ✔ | Stage A done: VPS runs as a reader, `writer_status --expect reader` passes (2026-12-18, release `f83c1e94`) | done |
| ✔ | Nightly dump 02:30 (VPS), off-site pulls 04:30 (office OneDrive) + 06:00 (HQ `D:\Backups\erp`), **one tested restore** (52078 items / 906 migrations), uptime monitor | done 2026-12-18 |
| ☐ | LDC snapshot ticket (optional; the backups above already cover a restore) | LDC panel |
| ☐ | P-54 switch table signed: **the VPS gets the same 19 switches the office has today** (list in W7), no more | owner |
| ☐ | Old worktree `.env` copies read-only | owner steps §5a |
| ☐ | Secrets that appeared in chat rotated: SSTP, smoke-test admin, ETA portal (+ the VPS login password) | owner |
| ☐ | Ain Shams route on the HQ MikroTik | owner steps §6 |
| ☐ | VPS DB checks: `check_schema_drift` clean, `makemigrations --check` clean, live `auto_repair` value noted: ____ | VPS |
| ☐ | Branches told: system down in the window, new address `https://elrezeikyapp.dawalvry.com` | owner |
| ☐ | Real roles on real accounts applied from the owner's sheet (UAT D4, 2026-12-14), then `SELF_APPROVAL_ADMIN_EXEMPT=False` | owner sheet |
| ☐ | Today's office writer flags written down: `writer_status` on the office prints **19** `effective=True` lines (list in W7) | office |
| ☐ | Call recordings reachable from the VPS: `PBX_RECORDINGS_SFTP_*` filled in the VPS `.env`, «🩺 فحص الاتصال» reads the latest recording | VPS |

---

## Cutover

| ✔ | Step | Where | Do | Pass when | Time / initials |
|---|---|---|---|---|---|
| ☐ | **W0** | VPS | `writer_status --expect reader` | `ROLE = reader`, exit 0 | |
| ☐ | **W1** | office | Run the W1 PowerShell block (checklist §3) on **every** office `.env`, `main-runtime\.env` first. In each, also set `TAX_ETA_READ_PREPROD_ENABLED=False` and `TAX_ETA_READ_PRODUCTION_ENABLED=False`. Admin PowerShell: `Restart-Service ElRezeikyPlatform, ElRezeikyScheduler` | every file prints `READER` | |
| ☐ | **W2** | office | `writer_status --expect reader` | `ROLE = reader`, exit 0; scheduler log says `not the writer instance` | |
| ☐ | **W3** | office | Drain. `/api/pos-orders/queue-status/` queued and push_failed = 0. No ISR / invoice / A/P / insurance item "pushing". No ISR draft proposed or approved. **Tax drain** command (tax steps §W3). Call transcription: `/pbx/live` → «⚙️ إعدادات السنترال» → transcription panel shows nothing «قيد التفريغ» (wait or press pause) | all 0; tax prints `0 0 0 0`. **Anything left → stop and ask** | |
| ☐ | | office | Note the last good time of each sync domain on the freshness bar | written down | |
| ☐ | **W4** | office | Stop everything. Admin PowerShell: `Stop-Service ElRezeikyScheduler, ElRezeikyPlatform` then `Set-Service ElRezeikyScheduler -StartupType Disabled` and the same for `ElRezeikyPlatform`. Close the AMI bridge window (`run_ami_bridge`) and the screens window (Vite `:5173`). **Delete `ElRezeiky office start.cmd` from the Windows Startup folder** (it would start them again at the next logon). **Disable the 3 Task Scheduler tasks** `ElRezeiky_Daily_Followup`, `ElRezeiky_Transfer_Flag_Check`, `ElRezeiky_Weekly_Summary` (they send reminders and summaries from the office database). Leave `ElRezeiky ERP backup pull` alone | `Get-Service ElRezeiky*`: both `Stopped` + `Disabled`; Task Manager: no `python.exe` with `runserver` / `run_scheduler` / `run_ami_bridge` / `run_whisper_queue` / `daphne`; the 3 tasks show `Disabled` | |
| ☐ | **W5** | both | Final `pg_dump` on the office → copy → restore on the VPS → `migrate` → media rsync → `vacuumdb --analyze-in-stages` (runbook §11.4). Start VPS web, then **enable + start the scheduler**: `sudo systemctl enable --now elrezeiky-scheduler`. It is still a reader (§11.5). From now on `release.sh` restarts it too | one full sync cycle green; `writer_status --expect reader` still passes; `systemctl is-enabled elrezeiky-scheduler` = `enabled` | |
| ☐ | | VPS | `omni_credentials` | ends `OK` | |
| ☐ | **W6** | VPS | Kill-switch test: with `SOFTECH_READ_ONLY=True` a writer dry-run is refused. Tax keys into `.env` (names in tax steps §W6; every tax flag `False`). Then `SOFTECH_READ_ONLY=False` + `WRITER_INSTANCE=True`, **all writer flags still False**. Restart web + scheduler | `writer_status --expect writer`: `ROLE = writer`, every flag `effective=False` | |
| ☐ | **W7** | VPS | Writer flags **one at a time**, up to the signed table, never more than the office had (order below). After each: restart, one real operation, read it back in SOFTECH | each read-back matches | |
| ☐ | | VPS | `/sync` → «🔐 مفاتيح الكتابة» | matches the signed table: 19 ON | |
| ☐ | **W8** | VPS | `RBAC_ENFORCEMENT=enforce`, restart | normal users still reach their screens | |
| ☐ | | VPS | `DEBUG=False` (owner 2026-12-14: the office keeps DEBUG on until this day) | an unknown URL shows the plain 404, no code | |
| ☐ | **W9** | VPS | External channels (runbook §11.7): WhatsApp / Meta webhooks, VAPID, `FRONTEND_BASE_URL` | webhook verified; bell WebSocket 101 | |
| ☐ | | VPS | AMI bridge: office copy already stopped (W4) → `sudo systemctl enable --now elrezeiky-ami-bridge` | `/pbx/live` → «🩺 فحص الاتصال» all green, «السنترال: متصل» | |
| ☐ | | VPS | **Call transcription moves to the VPS** (owner 2026-12-18; replaces the 2026-11-09 "office PC transcribes" plan in runbook §11.7). VPS `.env`: `WHISPER_ENABLED=True`, `WHISPER_LAUNCH_RUNNER=True`, restart. In `/pbx/live` → «⚙️ إعدادات السنترال» → transcription panel, set model `small` and 2 CPU threads for the first week (8 GB RAM), window 02:00–06:00. The office runs no transcription any more | next morning: last night's calls show transcripts; Cockpit/`free -h` showed no swap storm overnight; the 02:30 backup file exists | |
| ☐ | | office | Attendance agent: `url` under `[erp]` in `agent.ini` → the VPS (`https`), restart the agent. `HR_ATTENDANCE_ENABLED` off on the office (attendance doc §11) | agent reaches the VPS | |
| ☐ | | 192.168.1.8 | Restart the signing agent; on the VPS Settings → electronic signature → «اختبار الختم» | company certificate + thumbprint shown | |
| ☐ | | branches | Users open the new address; remove old office bookmarks (runbook §11.8) | — | |

### W7 order — tick each flag as it goes on

These are the **19** switches ON in the office on 2026-12-18. Turn on only those signed in the switch table.

**SOFTECH writers first, one at a time** (runbook §11.6):
- ☐ discount / offers ×3: `POS_OFFERS_EXECUTION_ENABLED`, `POS_OFFERS_POSDISCP_WRITE_ENABLED`, `POS_OFFERS_PROMO_WRITE_ENABLED`
- ☐ pricing: `PRICING_SOFTECH_WRITE_ENABLED`
- ☐ ISR: `ISR_WRITER_ENABLED`
- ☐ sales rate: `SALES_RATE_WRITER_ENABLED`
- ☐ coverage ×3: `COVERAGE_WRITER_ENABLED`, `COVERAGE_WRITE_MAXQTY`, `COVERAGE_AUTO_TOPUP_ENABLED`
- ☐ demand engine schedule: `DEMAND_ENGINE_SCHEDULE_ENABLED`
- ☐ invoices ×2: `INVOICE_WRITER_ENABLED`, `INVOICE_SUPPLIER_ITEM_WRITE_ENABLED`
- ☐ A/P: `AP_RECONCILE_WRITER_ENABLED`
- ☐ insurance: `INSURANCE_SOFTECH_WRITE_ENABLED`
- ☐ shortage: `SHORTAGE_SOFTECH_WRITE_ENABLED`
- ☐ customer branch copy: `CUSTOMER_BRANCH_COPY_WRITE_ENABLED`
- ☐ points removal: `POINTS_REMOVAL_WRITE_ENABLED`

**POS writer and POS cancel log:** they are not ON in the office today. They stay OFF unless the owner signs them
separately.

**Tax last**, after every SOFTECH writer is read back (tax steps §W7):
- ☐ `TAX_ETA_CODING_ENABLED` (ON in the office today; check that a status refresh answers)
- ☐ `TAX_ERECEIPT_SUBMIT_ENABLED` (ON in the office today; read back one test receipt)
- ☐ `TAX_ETA_READ_PREPROD_ENABLED` (only if signed; check that a history round shows)
- ☐ `TAX_ETA_SUBMIT_ENABLED` (only if signed, and only after «اختبار الختم» passes)

`TAX_ETA_PRODUCTION_ALLOWED` stays **False**. Production sending is a separate owner yes, not part of the cutover.

---

## Rollback (only if the VPS can't carry the day)

| ✔ | Step |
|---|---|
| ☐ | 1. VPS: `WRITER_INSTANCE=False` + `SOFTECH_READ_ONLY=True`, restart, then `writer_status --expect reader`. Stop and **disable** the VPS scheduler (`sudo systemctl disable --now elrezeiky-scheduler`) and the AMI bridge. Set `WHISPER_ENABLED=False` |
| ☐ | 2. Only then, office **`main-runtime\.env` only**: `WRITER_INSTANCE=True` + `SOFTECH_READ_ONLY=False`. Admin PowerShell: set both services to `Automatic` and start them. Start the AMI bridge. Put the Startup file back and re-enable the 3 tasks if wanted |
| ☐ | 3. List what was entered on the VPS since W5 from its audit log (and `TaxAuditEvent`); the office DB does not have it |

Tax sending was drained at W3, so switching back loses no receipt.

---

## After cutover

| ✔ | Item |
|---|---|
| ☐ | Finance GL on the VPS: `import_gl_coa`, `import_gl_opening`, `import_gl_parties` (unless done in the office before W5). Keep `GL_DRAFTING_SCHEDULE_ENABLED=False` until finance confirms the parties |
| ☐ | If the receipts reconciliation (PR #138) is merged: one-time `eta_recon` backfill (see the PR) |
| ☐ | `backfill_upload_hashes --apply` (data lifecycle) |
| ✔ | Uptime monitor on `https://elrezeikyapp.dawalvry.com/api/public/health/` (added 2026-12-18) |
| ☐ | 📸 LDC snapshot `04-live` (if the snapshot ticket was done) |
| ☐ | Office copy kept as a cold fallback for 2 weeks: data intact, reader, both services `Disabled`, nothing auto-starting |
| ☐ | First 7 mornings: «المشتريات والوارد» freshness green through yesterday; `journalctl -u elrezeiky-web -u elrezeiky-scheduler --since yesterday -p err`; RAM / swap in Cockpit (the transcription runs 02:00–06:00); off-site backup files arrived on both PCs |
| ☐ | Daily small counts on for **every** branch (owner 2026-12-14): `DAILY_COUNT_ENABLED=True`, restart, tick «الجرد اليومي» on each open branch |
| ☐ | Then turn the other switches on one per calm day, with the owner (checklist §4) |
