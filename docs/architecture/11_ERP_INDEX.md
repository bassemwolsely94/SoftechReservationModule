# 11 — ERP Index (Master Navigation Document)

This is the primary navigation document for the ElRezeiky platform.  
**Start here before every development task.**

---

## DESIGN DOCS & ROADMAPS

| # | Doc | Status | Summary |
|---|-----|--------|---------|
| — | [Full project audit](../full-project-audit/README.md) | 🔍 AUDIT (2026-11-15) | From-scratch audit of all 71 apps: security, backend, frontend/UX, SOFTECH integration, performance, business quick wins (Top 30 / Top 10), test strategy, release readiness, roadmap, decision register D-01…D-28. 90 findings (1 P0 config, 11 P1); 10 low-risk fixes on branch `claude/full-project-audit`. |
| — | [Performance boost design](../superpowers/specs/2026-11-19-performance-boost-design.md) | ✅ Stages 1–5 BUILT on main (2026-11-19): PRs 232–243, 247; Stage 2 switches OFF until set on the VPS; Stage 6 = doc 40; Stage 7 after a week of stats; owner steps in the design §12 | Fast and light for 20–40 concurrent staff on the 4 vCPU / 8 GB VPS: speed targets per request kind (poll ≤ 300 ms, list ≤ 800 ms, report ≤ 2 s, export as a background job), 7 stages (measure+guard, server setup, slow screens, exports, polling, SOFTECH delta sync = doc 40, index cleanup). CI query budgets in `apps/tests/perf/`; baseline in `../full-project-audit/07_PERFORMANCE_AUDIT.md` §6. Stage 1 plan: `../superpowers/plans/2026-11-19-perf-stage1-measure-and-guard.md`. |
| — | [Product & operations review](../product-review/00_INDEX_AND_DECISION_LEDGER.md) | 🔍 DISCOVERY (started 2026-10-30) | Evidence-based review of all 62 apps: inventory + adoption signals, current-state findings, SOFTECH data map, benchmark register, proposal backlog, decision ledger. Nothing authorised for build. |
| 32 | [32_STOCK_TRANSACTIONS_AUDIT.md](32_STOCK_TRANSACTIONS_AUDIT.md) | ✅ Phases 0–4 BUILT (2026-10-26): ledger mirror + engine (all 9 active checks) + API + `/stock-audit` screen + named branch managers + branch working hours | Stock Transactions Audit (تدقيق حركات المخزون): replaces the Power Query workbook. Read-only `StockLedgerLine` mirror (from HQ, ~3k lines/day) of all `stktrans` doccodes + deterministic engine with 10 checks (below cost, duplicates, invoice price variance, cost fluctuation, adjustments, stock-outs, overstock link, after-hours, returns without invoice, adjustment after count; back-dated dropped); chain-wide editable thresholds + per-branch overrides; findings with review lifecycle; `/stock-audit`. New `apps/stock_audit`. No SOFTECH writes. |
| 35 | [35_FINANCE_GENERAL_LEDGER.md](35_FINANCE_GENERAL_LEDGER.md) | ✅ Plan 1 BUILT (2026-11-04) — Plans 2 (SOFTECH drafting) and 3 (close & reconcile) planned | Finance General Ledger (دفتر الأستاذ العام): finance's own 4-digit chart of accounts, opening entry 1-1-2026, manual entries with approval (JV numbers) and reversal, trial balance, account statement, trading/P&L, financial position, branch P&L, year comparison; role `accountant`, RBAC module `ledger`; `/api/finance/gl/`, `/finance/{coa,journal,trial-balance,ledger,statements}`. No SOFTECH reads or writes. |
| — | [Softech screen RPA design](../superpowers/specs/2026-11-16-softech-screen-rpa-design.md) | ✅ STAGE 1 BUILT (2026-11-17) — switch `RPA_SOFTECH_ENTRY_ENABLED` OFF, dry-run only | SOFTECH screen robot (روبوت الإدخال): an attended Windows agent (`rpa_agent/`, device-token) types bulk spreadsheet data into SOFTECH screens (DataLoad-style) from approved, frozen recipes. Stage 1 = إذن صرف لفرع (doc 125), dry-run only: types the document then cancels it. Four-eyes approval of jobs and recipes, `RPA-<id>` reference + fingerprint lookup before every document, 10-minute lease then needs_person (never re-queued), screenshots per run. New `apps/rpa`, screen `/rpa`; SOFTECH access read-only in Stage 1. Plan: `../superpowers/plans/2026-11-16-softech-rpa-stage1.md`. |
| — | [SOFTECH parallel operation design](../superpowers/specs/2026-12-16-softech-parallel-operation-design.md) | 🟡 STAGE 0 IN PROGRESS (2026-12-16), nothing switched on | Run our own document writers beside SOFTECH: test server, native captures, writer contract, per-branch gates and nightly parity, stages 1–5 (purchase and return, transfers, receive, count, customer return). Plan: [stage 0](../superpowers/plans/2026-12-16-softech-parallel-stage0.md). Rulebook of what SOFTECH really posts (numbering, stock and cost, lots, party balances, accounting rows, replication marks; rule IDs with evidence and V/T/I/G marks): [`docs/softech-rulebook/`](../softech-rulebook/README.md). Documentation only; no SOFTECH reads or writes. |
| — | [Owner Business Intelligence design](../superpowers/specs/2026-11-29-business-intelligence-base-design.md) | ✅ S1 BUILT (2026-12-03) — Stage 1 Actuals; ✅ S2 BUILT (2026-12-06) — Debt & Cash (facilities, P-40 instalments, cash/working capital, bank ratios; job `bi_capture_month_end` 06:30 day 1,2); ✅ S3a BUILT (2026-12-07) — plan engine + «الخطط» tab (5 plan tables, `/api/bi/plans/…` + `/api/bi/plan-meta/`, 6 audit actions; an approved plan never changes); ✅ S3b BUILT on branch `claude/bi-s3b` (2026-12-13, PR pending) — owner drawings, part-year branches, covenant limits/breaches, low/high shifts (`/api/bi/plans/<pk>/shifts/`) + «اختبارات الضغط» (`/stress/scenarios|sweep|grid/`) | Owner BI (ذكاء الأعمال): monthly actual P&L by branch from SOFTECH snapshots + closed GL months (read-only), official figures + Excel upload, reconciliation with notes, top-ups, branch open/close history, owners-only access. `apps/bi`, `/api/bi/`, `/bi`. Owner rollout: `bi_grant` (Bassem, Admin, Dr Fady, Magy) → `bi_import_workbook` → accountant uploads official 2024–2025 income statements + 2020–2025 balance sheets → nightly `bi_backfill --max-months 1` in the window until 2020-01…2025-12 done → `bi_rebuild`. |
| 36 | [36_DATA_LIFECYCLE.md](36_DATA_LIFECYCLE.md) | ✅ Stages 1 and 3 BUILT (2026-11-07), Stage 5 BUILT (2026-11-12); every new rule in preview, nothing switched on | Data lifecycle (`apps/data_lifecycle`): rule register with floors, preview/on modes and a circuit breaker; row rules (`rate_runs`, transit notes and events); file rules with a 30-day holding folder and restore (locked until the VPS); table-size history; `/data-health` screen (growth, rules, held files, data problems; daily snapshot); findings (notifications are never read). No SOFTECH reads or writes. |
| 38 | [38_MARKETPLACE_CHANNELS_RESEARCH.md](38_MARKETPLACE_CHANNELS_RESEARCH.md) | 🟡 M1 INFRASTRUCTURE BUILT (2026-11-18), switches OFF, no platform connected | Marketplace / delivery-app channels (`apps/marketplace`): channels + per-branch stores, supervisor-approved listings (nothing listed by default; Rx only by explicit approval), order intake (manual + webhook), accept → POS draft on the platform's SOFTECH account (credit sale, cashier settles), dry-run stock/status push (`MARKETPLACE_PUSH_ENABLED` off), settlement file import + matching; `/marketplace` screen. Switch `MARKETPLACE_ENABLED`. No SOFTECH writes. |
| 33 | [33_PIC_ANALYTICS.md](33_PIC_ANALYTICS.md) | ✅ BUILT (2026-11-03, branch `claude/pic-analytics`, based on PR 41) | PIC Analytics (تحليلات الـ PIC): PIC-centric customer dashboard + Excel report — new vs returning vs reactivated, frequency, overdue, retention/cohorts, per-branch/salesperson/channel/category, call-center, missed/unanswered calls, new numbers. Read-only: day-fact + rollup tables built from the SOFTECH sales mirror and PBX CDR; no SOFTECH writes. New `apps/pic_analytics`. |
| 34 | [34_DRUG_ASSISTANT_COUNSELLING.md](34_DRUG_ASSISTANT_COUNSELLING.md) | ✅ BUILT (2026-11-03) — all switches OFF | Project 4: pharmacist-approved usage sheets (`/counselling`, AI drafts only), staff drug assistant (POS F7 «معلومات وبدائل», Ctrl+K, `/m/items`, product tab; verified vs unverified alternatives, drafts only to pharmacists), staff-sent WhatsApp counselling card (no medicine name; private `/c/:token` page; audit + opt-out); read helpers shared with the dosage-label printer. |
| 13 | [13_DEMAND_EVOLUTION_ROADMAP.md](13_DEMAND_EVOLUTION_ROADMAP.md) | ✅ BUILT (2026-06-12) | `apps/demand` evolved from a passive lost-sales log into an active recovery + intelligence engine: 4 loops shipped (back-in-stock recovery + ROI, confirmed valuation + reconciliation vs purchasing engine, value-weighted buy signal + therapeutic substitution, customer unmet-demand profile + churn). Plus Demand↔Reservation bridge and module-scoped notifications (demand/followups). Migrations demand/0003–0006, notifications/0015. |
| — | [SOFTECH_INDIRECT_POS_ORDER_WRITEBACK.md](SOFTECH_INDIRECT_POS_ORDER_WRITEBACK.md) | ✅ INVESTIGATED (2026-06-21) | Full read-only reverse-engineering of the SOFTECH Indirect-POS → Cashier pending-order subsystem: tables (`stktransm5`/`stktrans5`/`branchesales5`), dual serial sequences (`lastdocnumbers` `'000'` staging vs branch `ver_branch=1` final), pricing/tax/cost/discount formulas, channels, payments, points, and the full create→settle→refund lifecycle empirically validated on branch 130. |
| 14 | [14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md](14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md) | ✅ BUILT (2026-07-25) | Phase-2 SOFTECH pending-order **writer is shipped** as `apps/pos_orders`: PG mirror `SoftechSalesOrder`+lines+payments (referral-doctor/prescription/multi-channel extras), transactional writer modeled on `discount_approvals/replication.py` (collision-safe serial alloc + verify-readback + dry-run), read-back reconciler, **offline retry queue** (`queue-status`/`flush`), discount authority + batch availability. Live SOFTECH writeback (PENDING side only: `stktransm5`/`stktrans5`/`branchesales5`). Desktop `/pos` + mobile `/m/pos`. Ops: `POS_OFFLINE_RESILIENCE.md`, `POS_OPERATOR_RUNBOOK.md`, `MDA_INSTALL_RUNBOOK.md`. See [02_MODULE_REGISTRY.md#pos-orders-indirect-pos-writeback](02_MODULE_REGISTRY.md). |
| 15 | [15_CEP_OMNICHANNEL_DESIGN.md](15_CEP_OMNICHANNEL_DESIGN.md) | ✅ ALL PHASES 0–5 BUILT (2026-07-05) | Omnichannel Communication & Engagement Platform: thin `apps/omni` envelope layer (ChannelAccount / Conversation / TimelineEvent) unifying the EXISTING `apps/whatsapp` (Cloud API), `apps/pbx` (Issabel AMI), `apps/callcenter` (cases + AI) into one customer-grouped timeline; multi-account WhatsApp + provider abstraction, routing/SLA, supervisor wallboard, automation engine, social channels (FB/IG/TG/TikTok). 6-phase roadmap; extend-don't-rebuild. |
| — | [SOFTECH_GIFT_VOUCHER_STOCKING.md](SOFTECH_GIFT_VOUCHER_STOCKING.md) | 🟡 ARCHIVE BUILT (2026-10-06) | Gift coupons stocked from supplier 1268 on two items (102230 points / 118639 served −50), one qty-1 purchase line per serial (`item_partno`) with a unique expiry key. Archive + generator + print/DataLoad export built; SOFTECH auto-push, lifecycle tracking, POS serial guard, daily misuse digest and the «كوبونات الهدايا» screen (§9) built. |
| 29 | [29_GAMIFICATION.md](29_GAMIFICATION.md) | ✅ PHASES 1–6 BUILT (2026-11-22) — phase 6: attendance points from HR punches vs shifts (on time +3, late −2, early −1, missing punch −1, absent −3; only with a linked employee, a shift and machine data; leave/permits respected; HR screens stay display-only). Phase 5 (2026-11-10): phase 5: customer-code (PIC) points reusing doc 33 rules (new +10, served +1, won back +8, ≥70% coded day +5; excluded PICs never count), milestones, «عملائي» panel, PIC challenge metrics. Phase 4 — phase 4: daily-count points (+1/item, +5 finished, −1 missed), per-role rule points, branch team challenges (5 deterministic metrics, judged nightly, bonus per member, never in rankings). Phase 3 (2026-10-10): monthly champion: 1st-of-month crowning of branch #1 per role (+200), network top 3 per role (+500/+200), branch of the month; bonuses count for XP/wallet but never rankings; pinned announcement; revoke with reason. Phase 2 — reward catalog: wallet (net points − held/spent, never touches level/rank), redeem → `apps/approvals` workflow `gamification_reward` (branch manager → admin), refund on reject/cancel/expiry, self-approval refused, deliver step, catalog editor. Phase 1: | Gamification (التحفيز), recognition only: points for work already recorded (SOFTECH sales mirror — count + capped value + profit, cash ×1.5 — returns, reservations, demand, follow-ups, transfer requests + fast replies to other branches, 125 issue/receipt, ISR, stock count, shortage, tasks), mild penalties for overdue items at day close, clean-day streaks, 10 levels with titles (never drop), badges, branch + network rankings, executive reports + Excel. New `apps/gamification`; card on `/dashboard` and `/me`; `/gamification`, `/m/gamification`. Reward catalog = next phase. |
| 28 | [28_IN_APP_HELP.md](28_IN_APP_HELP.md) | ✅ BUILT (2026-10-10) | In-app help (دليل الاستخدام): «؟ مساعدة»/F1 panel on every staff screen opened on the current tab, `/help` center, Ctrl+K search, Arabic + English. Text lives in `apps/help/content/` (CI fails if a route lacks help, a text lacks a language, or a workflow drifts from the model/transitions); trainers edit in-app (RBAC `help`/`edit`) with history + revert; feedback + usage stats. Rich «اعرض لي» tours on every screen + journeys in every module (batches 1–6, done 2026-10-30). |
| 30 | [30_SOFTECH_LOAD_REDUCTION.md](30_SOFTECH_LOAD_REDUCTION.md) | ✅ PHASE 1 BUILT (2026-10-25) — Phase 2 waits on a read-only probe | SOFTECH read-load audit: full stock snapshot every 5 min, 2-day sales re-read every 5 min, transit docs re-checked forever, transfer docs fetched twice (transits + ERP matcher), hourly full master pulls, one connection per 200 customers for points, duplicate POS scheduler jobs, no connection reuse / query telemetry. 3-phase plan: quick wins → delta syncs (after read-only probe) → one shared sales mirror. |
| 29 | [29_PRODUCT_TOURS.md](29_PRODUCT_TOURS.md) | ✅ BUILT (2026-10-11) | «اعرض لي» product-tour coverage — every screen (140/140) and every workflow tour (desktop + mobile), per module. Generated by `manage.py help_tour_coverage`. |
| 27 | [27_CUSTOMER_CODE_MERGE.md](27_CUSTOMER_CODE_MERGE.md) | 🔍 INVESTIGATION (2026-10-08) | B7 — duplicate customer codes: SOFTECH deactivation field `phcodestatus` ('0'), main-code link `pphcode`, points balance `localcustomerspoints`; 11.4k shared numbers; merge design pending approval. |
| 26 | [26_WHATSAPP_REFILL_REMINDERS.md](26_WHATSAPP_REFILL_REMINDERS.md) | ✅ BUILT 2026-10-07 — sending OFF | Daily WhatsApp refill reminder (template `refill_reminder`) per due follow-up task; quick replies → `cc_whatsapp` reservation (pickup / delivery) or opt-out; review screen `/followups/reminders`. |
| 25 | [25_REPLACEMENT_CASE_ORCHESTRATION.md](25_REPLACEMENT_CASE_ORCHESTRATION.md) | ✅ P0 + P1 BUILT; parallel entry (§19) 2026-10-07; **entry-first (§20) BUILT 2026-10-26** — branch 130 from 2026-11-01 | Insurance replacement / client buy-back case orchestration (بدل الروشتة). Key finding: SOFTECH already models the entitlement as an A/P payable to virtual suppliers 4469–4472 (purchase 10 = credit, سداد voucher = redemption) — ≈23.8k cases / 15.06M EGP, ≈3.03M open. Case ledger = projection of `finance` A/P mirror; reuses invoices/pos_orders/recon writers. New `apps/lineage` + `apps/replacement`. Not built. |
| — | [SECURITY_HARDENING.md](SECURITY_HARDENING.md) | ✅ BATCH 1 BUILT (2026-10-08) | Deployment-readiness security batch: global `SOFTECH_READ_ONLY` kill-switch (java.sql proxy under every connection) + `SOFTECH_BRANCH_HOST_OVERRIDE`, hermetic test runner, production SECRET_KEY/ALLOWED_HOSTS guards, HTTPS-proxy settings, loyalty-adjust role gate, fail-closed webhooks, `ModuleAccessMiddleware` (RoleModuleAccess on the server; `RBAC_ENFORCEMENT` off/log/enforce), nginx fixes, safe `deploy/staging.env.example`, system-wide endpoint sweep tests. Lists remaining risks (media auth, JWT storage, RBAC rollout). |
| — | [Security test suite](../security/TEST_SUITE.md) | 🟡 BATCHES 0–4 BUILT (2026-10-29); BATCH 5 part 1 (branch scoping: helper + POS / payments / cheques / delivery / reservations, [permission matrix](../security/PERMISSION_MATRIX.md)) 2026-10-30 | Full security + regression suite ([design](../superpowers/specs/2026-10-26-full-security-test-suite-design.md), [inventory](../security/2026-10-26-security-inventory.md)): ratchet baselines in `apps/tests/security/`, role × route sweep (both RBAC modes, code matrix = truth), side-effect Tripwire, static guards (SQL from text, raw SOFTECH connects, SOFTECH write manifest, default-ON write switches, tracked secrets, unclassified API prefixes), CI bandit/pip-audit/npm audit/coverage. Batch 1: SQL injection fixed on every user-reachable read. Batch 2 (P-1…P-16): SOFTECH write safety — injection, switches default off, probe gate, read-only guard, real transactions, restore-in-finally, locks/idempotency, AuditLog on every write. Batch 3 (A-1…A-6): authentication — 2FA bypass, code limits/replay, sessions end on disable/reset, WebSocket token+Origin, 10-char password rules, unforgeable client IP (NUM_PROXIES). Batch 4 (Z-1…Z-12): authorization — every module's views follow the RoleModuleAccess matrix ("map by screen"; log-mode leaks 1391 → 2), mass assignment closed (workflow-only fields read-only / server-set; a supplier-invoice double-post route), `export` no longer a write grant, owner overblock review (all 352 kept lines reasoned; 8 lockouts opened; `users.0032` grants), no self-approval in the approvals engine, a confirmed invoice reopens on edit; production flips `RBAC_ENFORCEMENT=enforce` at the VPS cutover. The sweep covers GET/POST/PUT/PATCH/DELETE (Z-12). Open: 2 reviewed config leaks. Batches 5–8 (branch scoping, platform, per-app, frontend) follow. |
| 16 | [16_BRANCH_KPI_FORECASTING.md](16_BRANCH_KPI_FORECASTING.md) | ✅ PHASES 1–6 BUILT (2026-07-29) | Branch-KPI forecasting + target engine replacing the manual monthly Excel target/achievement workbooks (`تارجت/تحقيق شهر`). **Extends** `incentives.SalesTarget` (widen metrics) + adds a branch-KPI layer to `apps/forecasting` (`ForecastScenario`/`ForecastFactor`/`KpiActualRollup`/`ForecastBacktest` + config-driven `ChannelBucketMap`). All KPIs (cash/credit/delivery/beauty/gross-profit/customers/call-center) derived from the PG mirror; two engines (Model A base×growth÷threshold, Model B LM/PM/YoY blend) + average, backtested to auto-pick the best. Feeds the incentive ÷threshold gate. 6-phase plan; NOT built yet. |

---

## MODULE INDEX

| Module | App | Status | Doc Reference |
|--------|-----|--------|--------------|
| Branches | `apps/branches` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#branches) — `Branch.kind` (hq / retail / call_center / closed / `pending`) is the only liveness authority (`live()` = hq + retail); new SOFTECH branches arrive `pending` until an admin classifies them; `display_order` = the owner's screen order |
| Catalog / Items | `apps/catalog` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#catalog) |
| Customers / CRM | `apps/customers` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#customers) |
| Reservations | `apps/reservations` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#reservations) |
| Demand Records | `apps/demand` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#demand) |
| Transfer Requests | `apps/transfers` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#transfers) |
| Users / Roles | `apps/users` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#users) |
| Notifications (+ phone alerts) | `apps/notifications` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#notifications) |
| Purchasing / Demand Engine | `apps/purchasing` | PARTIAL | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#purchasing) |
| Supplier Invoices | `apps/invoices` | PARTIAL | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#invoices) |
| Vouchers | `apps/vouchers` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#vouchers) — incl. **gift-coupon stock archive + serial generator** ([SOFTECH_GIFT_VOUCHER_STOCKING.md](SOFTECH_GIFT_VOUCHER_STOCKING.md)) |
| Sales Incentives | `apps/incentives` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#incentives) |
| Stock Count | `apps/stockcount` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#stockcount) |
| Shortage Lists | `apps/shortage` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#shortage) |
| Call Center | `apps/callcenter` | PARTIAL | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#callcenter) |
| Follow-ups | `apps/followups` | PARTIAL | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#followups) |
| Chronic Medications | `apps/chronic` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#chronic) |
| System Config | `apps/config` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#config) |
| Analytics | `apps/analytics` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#analytics) |
| Audit Trail | `apps/audit` | PARTIAL | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#audit) |
| Network Access (trusted networks, request zone, device registry) | `apps/access` | COMPLETE (N1 log only; N2 device registry: enroll, approve/block/retire, remember 2FA on approved devices) | [network-device-access design](../security/2026-10-31-network-device-access-design.md) |
| ERP Sync | `apps/sync` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#sync) |
| Finance | `apps/finance` | COMPLETE | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#finance) |
| Owner BI (ذكاء الأعمال) | `apps/bi` | S1 BUILT (Actuals) + S2 BUILT (Debt & Cash) + S3a BUILT (Plan engine) + S3b built on branch (stress tests); SOFTECH read-only | [02_MODULE_REGISTRY.md](02_MODULE_REGISTRY.md#bi) — RBAC module `bi` + active `BiAccess` grant |
| Deliveries | `apps/delivery` | PARTIAL (backend complete) | |
| Marketplace channels (المنصات والتطبيقات) | `apps/marketplace` | M1 BUILT (switches OFF) | [38_MARKETPLACE_CHANNELS_RESEARCH.md](38_MARKETPLACE_CHANNELS_RESEARCH.md) — RBAC module `marketplace`; flag `MARKETPLACE_ENABLED`; push switch `MARKETPLACE_PUSH_ENABLED` |
| Customer Portal (external PWA) | `apps/portal` | COMPLETE | Stateless signed-token auth; no models. See note below. |
| Branch QA Inspections | `apps/qa` | COMPLETE (mobile) | Templates + pass/fail/na inspections + score |
| HR Attendance (geofenced) | `apps/hr` | COMPLETE (mobile) | AttendanceRecord; GPS clock in/out vs branch coords |
| HR Fingerprint Attendance, Stage 1 (الحضور والبصمة) | `apps/hr/attendance` + `attendance_agent/` | BUILT, switch OFF (go-live pending) | ZK machine punches collected by an office agent → `/hr/attendance`; read-only; no SOFTECH. Spec `docs/superpowers/specs/2026-11-07-hr-attendance-stage1-design.md`; runbook `docs/deploy/2026-11-attendance-agent-go-live.md` |
| Transfers In Transit (replenishment monitoring) | `apps/transits` | COMPLETE | Read-only cache of SOFTECH doccode 125 issues + 125↔25 reconciliation + **picking-sheet export (ورقة التجميع)**: consolidated multi-order pick matrix + per-order revision sheets. Classification fully DB-driven (`PickZone`/`PickZoneRule`/`ItemPickOverride`, managed at `/pick-zones`): reorderable keyword rules, fridge = catalog flag + FRIDGE keyword, price threshold (SystemSetting `replenishment_price_threshold`, 500 EGP), per-item overrides with tags/locations |
| Omni (unified inbox / CEP) | `apps/omni` | COMPLETE (Phases 0–5) | [15_CEP_OMNICHANNEL_DESIGN.md](15_CEP_OMNICHANNEL_DESIGN.md) |
| Social channels (Messenger/IG/Telegram) | `apps/social` | COMPLETE (Phase 3) | [15_CEP_OMNICHANNEL_DESIGN.md](15_CEP_OMNICHANNEL_DESIGN.md) |
| **POS Orders (Indirect-POS writeback)** | `apps/pos_orders` | **COMPLETE** | [02_MODULE_REGISTRY.md#pos-orders](02_MODULE_REGISTRY.md) + [14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md](14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md) — desktop `/pos` + mobile `/m/pos`; live SOFTECH pending-order writer |
| **PIC Analytics** | `apps/pic_analytics` | **COMPLETE** | [33_PIC_ANALYTICS.md](33_PIC_ANALYTICS.md) — `PicDayFact`/`PicRollup`/`PhoneLabel`/`PicAnalyticsAccess`; management + granted branch managers; read-only |
| Insurance (motalba claims) | `apps/insurance` | COMPLETE | Claims + clients + print profiles; SOFTECH motalba sync |
| Loyalty | `apps/loyalty` | COMPLETE | Points program + per-branch points |
| Referral | `apps/referral` | COMPLETE | Referral doctor / program |
| Forecasting | `apps/forecasting` | COMPLETE | Demand/sales forecasting engine |
| Batches / Near-Expiry | `apps/batches` | COMPLETE | Batch + expiry tracking, near-expiry scan; **Purchase-Expiry Physical Audit** engine (`PurchaseExpiryEntry` 3-yr mirror of purchase-invoice entered expiries from main suppliers). Report = items **in stock now** whose trusted-supplier **entered expiry falls in a chosen window** (purchase date is NOT constrained), enriched with cost / value-at-risk / imported / origin **and stock-age-in-branch** (FIFO age of the oldest on-hand unit — long-sitting stock ⇒ higher near-expiry risk) for filter+sort → spawns a `stockcount` `expiry_audit` session for the physical shelf-expiry check |
| Operational Approvals | `apps/approvals` | COMPLETE | Generic approval workflows (operational + HR); desktop `/approvals` + mobile `/m/approvals` |
| Pricing Approvals (discount writeback) | `apps/discount_approvals` | COMPLETE | Approved item-discount writeback to SOFTECH (`replication.py` — reference channel) |
| Procurement | `apps/procurement` | COMPLETE | Procurement hub: history, supplier segmentation/performance, FOC, margins, optimization |
| Product Experience | `apps/product_experience` | COMPLETE | Product content admin + item/catalog intelligence |
| WhatsApp (Cloud API) | `apps/whatsapp` | COMPLETE | Campaigns + inbox (underpins Omni) |
| PBX (Issabel AMI) | `apps/pbx` | COMPLETE | Extensions + live calls (underpins Omni wallboard) |
| Enrichment / Images | `apps/enrichment`, `apps/images` | PARTIAL | Product image enrichment + image storage/OCR |
| Recommendations | `apps/recommendations` | PARTIAL | Product recommendation engine |
| Campaigns | `apps/campaigns` | PARTIAL | Campaign management |
| Cheques | `apps/cheques` | PARTIAL | Cheque planning |
| Payments | `apps/payments` | PARTIAL | Payment tracking + audit. `manage.py run_payment_exception_checks [--days 7] [--force]` (nightly 05:10): duplicate / delayed / wrong-branch exceptions + anomaly score → `payment_anomaly` AbuseFlag; no-op until setting `payments.exception_checks_enabled` (default off); writes only PaymentException / AbuseFlag |
| Tasks | `apps/tasks` | PARTIAL | Operational tasks + schedules + dashboard |
| Dashboard | `apps/dashboard` | PARTIAL | Home dashboard aggregations |
| In-app help (دليل الاستخدام) | `apps/help` | COMPLETE | [28_IN_APP_HELP.md](28_IN_APP_HELP.md) — repo content + trainer edits, F1 panel + `/help` |
| Gamification (التحفيز) | `apps/gamification` | COMPLETE (phase 1 — recognition) | [29_GAMIFICATION.md](29_GAMIFICATION.md) — points ledger, levels/titles, badges, streaks, rankings, reports |
| ERP connector | `apps/erp` | INTERNAL | SOFTECH connector helpers + ERP permission model |

---

## API INDEX

| API Group | Base Path | Module |
|-----------|-----------|--------|
| Authentication | `/api/auth/` | users |
| Two-Factor (TOTP) | `/api/auth/2fa/` | users |
| Users & Staff | `/api/users/` | users |
| Branches | `/api/branches/` | branches |
| Items / Catalog | `/api/items/` | catalog |
| Customers | `/api/customers/` | customers |
| Reservations | `/api/reservations/` | reservations |
| Demand | `/api/demand/` | demand |
| Transfers | `/api/transfers/` | transfers |
| Notifications | `/api/notifications/` | notifications |
| Phone alerts | `/api/notifications/phone-alerts/` (incl. `modes/`) | notifications |
| Vouchers | `/api/vouchers/` | vouchers |
| Incentives | `/api/incentives/` | incentives |
| Stock Count | `/api/stockcount/` | stockcount |
| Shortage | `/api/shortage/` | shortage |
| Purchasing | `/api/purchasing/` | purchasing |
| Procurement | `/api/procurement/` | purchasing |
| Invoices | `/api/invoices/` | invoices |
| Analytics | `/api/analytics/` | analytics |
| Dashboard | `/api/dashboard/` | dashboard |
| Config | `/api/config/` | config |
| Call Center | `/api/callcenter/` | callcenter |
| Follow-ups | `/api/followups/` | followups |
| Chronic | `/api/chronic/` | chronic |
| Sync | `/api/sync/` | sync |
| Finance | `/api/finance/` | finance |
| Owner BI | `/api/bi/` | bi (+ BiAccess grant) |
| Audit | `/api/audit/` | audit |
| Access (whoami, trusted networks, devices) | `/api/access/` | access |
| Products | `/api/products/` | enrichment |
| Campaigns | `/api/campaigns/` | campaigns |
| Tasks | `/api/tasks/` | tasks |
| Cheques | `/api/cheques/` | cheques |
| Delivery | `/api/delivery/` | deliveries |
| Marketplace (doc 38) | `/api/marketplace/` | marketplace — `channels/` (+ `push-stock/`), `stores/`, `listings/` (+ `approve/` `unapprove/`), `orders/` (+ `manual/`, `accept/`, `reject/`, `status/`), `push-log/`, `settlements/`; `webhooks/<channel_code>/` own gate (no staff session) |
| Payments | `/api/payments/` | payments |
| Recommendations | `/api/recommendations/` | recommendations |
| **POS Orders (indirect-POS writeback)** | `/api/pos-orders/` | pos_orders — list/create + `reference/` + `batches/` + `discount-suggest/` + `queue-status/` + `flush/` + `{id}/ready\|push\|cancel/` + **`contract-assist/{config,patients,history,field-values,approval-check}/`** + **`fefo-split/`** (POS Speed Wave; also `/api/items/softech-search/?network=1`, `/api/customers/address-suggest/`, `/api/composition/alternatives/`) |
| **PIC Analytics** | `/api/pic-analytics/` | pic_analytics — `access/` · `options/` · `overview/` · `pics/` · `groups/<kind>/` · `retention/` + `retention/overdue/` · `calls/center\|missed\|missed/rows\|unanswered/` · `numbers/` + `conversions/` + `label/` · server-side `dial/` + `callback/` · `export/` (xlsx) · `grants/` (admin). Every view checks `Access` itself (prefix is RBAC-exempt) |
| Insurance | `/api/insurance/` | insurance |
| Pricing Approvals (discount writeback) | `/api/pricing-approvals/` | discount_approvals |
| Approvals (operational + HR) | `/api/approvals/` | approvals |
| Batches / Near-Expiry | `/api/batches/` | batches — list/detail + `fefo/` + `near-expiry/` + `alerts/` + `{id}/quarantine/` + **`purchase-expiry/`** (`candidates/` report · `runs/` · `sync/` admin-backfill · `spawn-count/` → stockcount) + **`stock-expiry/rebalance/`** (B3, 2026-10-07: network-wide near-expiry rebalancing worklist — batch-level oldest-expiry-first from the StockExpiryBalance mirror × engine 90-day rates; advisory, a line → DRAFT transfer via `/transfers/`; open transfers flagged; tab «🔁 إنقاذ قبل الانتهاء» on `/batches`; `apps/batches/rebalance.py`) |
| Forecasting | `/api/forecasting/` | forecasting — seasonality/runs/accuracy + `kpi-board/` (doc 16 branch KPI matrix) |
| Loyalty | `/api/loyalty/` | loyalty |
| Referral | `/api/referral/` | referral |
| HR (attendance) | `/api/hr/` | hr |
| QA (inspections) | `/api/qa/` | qa |
| WhatsApp (Cloud API) | `/api/whatsapp/` | whatsapp |
| PBX (Issabel AMI) | `/api/pbx/` | pbx |
| Images | `/api/images/` | images |
| Enrichment | `/api/enrichment/` | enrichment |
| Transits (in-transit + picking/stocking export) | `/api/transits/` | transits — list/detail + mark-received + `export-picking/` (ورقة التجميع — supplying-warehouse walk) + `export-stocking/` (ورقة الترصيص — RECEIVING-branch shelf order), both single GET `{id}/…` + bulk POST `{ids}` |
| Pick zones (picking/stocking classification) | `/api/transits/pick-zones/` + `pick-rules/` + `item-overrides/` | transits — CRUD zones/rules/overrides, all **per (location, purpose)** (`?branch=&purpose=picking\|stocking`; NULL branch = default; `copy-defaults/` clones the currently-applied config). **purpose=picking** = supplying-warehouse walk; **purpose=stocking** = branch shelf order (used by ورقة الترصيص + stock-count sheets; falls back stocking→picking). Rules match name keywords OR item-master columns (`match_field`: shape/medicine_type/family/producer/origin/unit; values via `field-values/`). Plus `settings/` (price threshold), `preview/`, `uncategorized/`, `classify-items/`, `seed-defaults/`. UI: `/pick-zones` (purpose switcher) + zone column in `/products` |
| Omni (unified inbox) | `/api/omni/` | omni — conversations + timeline + reply + accounts + wallboard + automations + analytics + ai-assist |
| Social webhooks | `/api/social/` | social — Meta Graph (Messenger+IG), Telegram, TikTok(stub) inbound webhooks |
| بدل الروشتة (replacement cases, doc 25) | `/api/replacement/` | replacement — `cases/` (list, universal `?q=`, filters) + `cases/summary/` + `cases/{id}/` (items/documents/ledger/exceptions/tree/reconciliation) + `cases/{id}/links/{cd}/decide/` + `cases/{id}/exceptions/{x}/decide/` + `cases/{id}/rebuild/` + `exceptions/` + `runs/` — RBAC module `replacement` (view/edit), branch-scoped |
| Help (in-app guide) | `/api/help/` | help — index, `search/`, `screens/{key}/` (GET; PUT/DELETE trainer edit/revert), `revisions/`, `modules/{key}/`, `feedback/`, `stats/` — read open to all staff, edits need `help`/`edit` |
| Gamification | `/api/gamification/` | gamification — `me/`, `leaderboard/` (`?period=&scope=branch\|network&role=`), `branches/`, `rules/` `levels/` `badges/` (GET all staff; PATCH `gamification`/`edit`), `adjust/` + `run/` (edit), `reports/overview/` (view), `reports/export/` (export), `changes/` (view), **rewards**: `rewards/` (GET all; POST/PATCH `rewards/{id}/` edit), `wallet/`, `redemptions/` (POST request = everyone; GET = view), `redemptions/{id}/cancel/` (owner while pending / editor with reason), `redemptions/{id}/fulfil/` (edit), **challenges**: `challenges/` (GET all; POST edit), `challenges/{id}/` (PATCH edit), `challenges/{id}/evaluate/` (edit), **champions**: `champions/` (GET all — hall of fame `?month=YYYY-MM` + live race), `champions/crown/` + `champions/{id}/revoke/` (edit) — own data open to all staff (middleware-exempt), views enforce RBAC |
| **Customer Portal** (external) | `/api/portal/` | portal — customer self-service; **separate magic-link auth, NOT staff JWT** |

Full endpoint details: [04_API_REGISTRY.md](04_API_REGISTRY.md)

---

## DATABASE INDEX

### Core ERP Mirror Tables
| Table | Source | Key Field |
|-------|--------|-----------|
| `branches_branch` | SOFTECH | `softech_branch_id` |
| `catalog_item` | SOFTECH | `softech_id` |
| `catalog_itemstock` | SOFTECH | `(item_id, branch_id)` |
| `customers_customer` | SOFTECH | `softech_pic` (globally unique) |
| `customers_purchasehistory` | SOFTECH | `softech_invoice_id` |
| `customers_purchasehistoryline` | SOFTECH | `(purchase_id, item_id)` |
| `users_erpuser` | SOFTECH | `username` |
| `purchasing_salestransactionline` | SOFTECH | Rolling 365-day cache |

### Platform-Native Tables
| Table | Purpose |
|-------|---------|
| `reservations_reservation` | Customer reservation workflow |
| `reservations_reservationactivity` | Reservation chatter |
| `demand_demandrecord` | Structured demand with SLA |
| `demand_demanditem` | Items in a demand record |
| `demand_demandlog` | Demand chatter |
| `demand_followuptask` | Scheduled follow-up tasks |
| `demand_itemdemandstat` | Daily per-item demand aggregations |
| `transfers_transferrequest` | Inter-branch transfer requests |
| `transfers_transferrequestitem` | Transfer line items |
| `transfers_transferrequestmessage` | Transfer chatter |
| `vouchers_voucher` | Voucher master |
| `vouchers_voucherotp` | OTP records (hashed) |
| `vouchers_voucherredemptiondocument` | POS redemption documents |
| `vouchers_voucherredemption` | Immutable redemption audit |
| `vouchers_couponbatch` | Gift-coupon serial batch (200 per SOFTECH invoice per item) |
| `vouchers_couponserial` | Gift-coupon serial archive — both SOFTECH legs (102230 points / 118639 served), expiry key, conflicts |
| `incentives_incentiveprogram` | Incentive program |
| `incentives_incentiverule` | Per-item/category rules |
| `incentives_incentiveruleitem` | Multi-item rule members |
| `incentives_incentivetransaction` | Immutable incentive audit |
| `incentives_incentivesettlement` | Per-user period settlement |
| `incentives_adjustmententry` | Manual settlement adjustments |
| `stockcount_stockcountsession` | Stock count session |
| `stockcount_stockcountsnapshot` | Immutable per-item expected qty |
| `shortage_shortagelist` | Shortage document |
| `shortage_shortageitem` | Shortage line items |
| `notifications_notification` | Persistent notifications |
| `notifications_chattermessage` | Generic chatter |
| `notifications_pushsubscription` | Web Push (VAPID) browser subscriptions |
| `config_systemsetting` | Global key-value settings |
| `config_dropdownoption` | Configurable dropdown options |
| `config_pharmacyprofile` | Pharmacy singleton (pk=1) |
| `customers_customerhealthprofile` | Customer chronic condition profile |
| `purchasing_engineconfig` | Demand engine singleton (pk=1) |
| `purchasing_itemdemandmetrics` | Per-item calculated metrics |
| `purchasing_transferrecommendation` | ML transfer suggestions |

Full schema: [03_DATABASE_DICTIONARY.md](03_DATABASE_DICTIONARY.md)

---

## WORKFLOW INDEX

| Workflow | Trigger | Key States | Doc |
|----------|---------|-----------|-----|
| Reservation | Customer request | pending→fulfilled | [06_WORKFLOW_REGISTRY.md#1](06_WORKFLOW_REGISTRY.md) |
| Demand Record | Staff intake | new→fulfilled/lost | [06_WORKFLOW_REGISTRY.md#2](06_WORKFLOW_REGISTRY.md) |
| Transfer Request | Branch needs stock | draft→completed | [06_WORKFLOW_REGISTRY.md#3](06_WORKFLOW_REGISTRY.md) |
| Voucher Redemption | Customer at POS | check→OTP→document→used | [06_WORKFLOW_REGISTRY.md#4](06_WORKFLOW_REGISTRY.md) |
| Incentive Calculation | Manual/scheduled | calculate/simulate→settle→finalize | [06_WORKFLOW_REGISTRY.md#5](06_WORKFLOW_REGISTRY.md) |
| Stock Count | Manager initiates | draft→snapshot→export→upload→closed | [06_WORKFLOW_REGISTRY.md#6](06_WORKFLOW_REGISTRY.md) |
| Shortage List | Branch identifies gaps | open→submitted→resolved | [06_WORKFLOW_REGISTRY.md#7](06_WORKFLOW_REGISTRY.md) |
| ERP Sync | Scheduled / manual | incremental upsert | [06_WORKFLOW_REGISTRY.md#8](06_WORKFLOW_REGISTRY.md) |
| Customer Segmentation | Daily command | segment + churn scoring | [06_WORKFLOW_REGISTRY.md#9](06_WORKFLOW_REGISTRY.md) |

---

## SCREEN INDEX

| Screen | Route | Module | Status |
|--------|-------|--------|--------|
| Login | `/login` | Auth | COMPLETE |
| Dashboard | `/dashboard` | Dashboard | PARTIAL |
| Reservations List | `/reservations` | Reservations | COMPLETE |
| Reservations Kanban | `/reservations/kanban` | Reservations | COMPLETE |
| Reservation Detail | `/reservations/:id` | Reservations | COMPLETE |
| Demand List | `/demand` | Demand | COMPLETE |
| Demand Detail | `/demand/:id` | Demand | COMPLETE |
| Follow-ups | `/followups` | Demand | COMPLETE |
| Transfers List (requests) | `/transfers` | Transfers | COMPLETE |
| Transfer Detail | `/transfers/:id` | Transfers | COMPLETE — links to its 125 via `in_transit_docs` |
| Transfers In Transit | `/transits` (`?id=` deep-link) | Transits | COMPLETE — own page (split from the transfers tab 2026-07-25); shared `TransferModuleTabs` switcher; reciprocal links to/from the request |
| Customers List | `/customers` | Customers | COMPLETE |
| Customer Detail | `/customers/:id` | Customers | COMPLETE |
| Product Catalog | `/products` | Catalog | COMPLETE |
| Product Detail | `/products/:id` | Catalog | COMPLETE |
| Stock Count | `/stock-count` | StockCount | COMPLETE |
| Shortage | `/shortage` | Shortage | COMPLETE |
| Vouchers | `/vouchers` | Vouchers | COMPLETE |
| Incentives | `/incentives` | Incentives | COMPLETE |
| Procurement Hub | `/procurement` | Purchasing | PARTIAL |
| Analytics Hub | `/analytics` | Analytics | PARTIAL |
| Finance Hub | `/finance` | Finance | PARTIAL |
| Owner BI (ذكاء الأعمال) | `/bi` (tabs: actuals, official, topups, recon, branches, debt, plans, access) | Owner BI | S1 + S2 + S3a BUILT; S3b on branch (stress tests) |
| User Management | `/users` | Users | COMPLETE |
| Permissions Matrix | `/permissions` | Users | COMPLETE |
| Sync | `/sync` | Sync | COMPLETE |
| **POS Order (indirect-POS)** | `/pos` | POS Orders | COMPLETE — create/ready/push/cancel pending order to cashier |
| Reservations List (table) | `/reservations/list` | Reservations | COMPLETE |
| Demand Dashboard | `/demand/dashboard` | Demand | COMPLETE |
| Demand Recovery | `/demand/recovery` | Demand | COMPLETE |
| Call Center | `/callcenter` | Call Center | COMPLETE |
| Call Center Cases | `/callcenter/cases` | Call Center | COMPLETE |
| Call Center Analytics | `/callcenter/analytics` | Call Center | COMPLETE |
| Insurance Claims | `/insurance` | Insurance | COMPLETE |
| Insurance Clients | `/insurance/clients` | Insurance | COMPLETE |
| Insurance Print Profiles | `/insurance/print-profiles` | Insurance | COMPLETE |
| Insurance Claim Detail / Print | `/insurance/claims/:id` (`/print`) | Insurance | COMPLETE |
| Loyalty | `/loyalty` | Loyalty | COMPLETE |
| Branch Points | `/loyalty/branch` | Loyalty | COMPLETE |
| Referral | `/referral` | Referral | COMPLETE |
| Forecasting | `/forecasting` | Forecasting | COMPLETE |
| Batches / Near-Expiry | `/batches` | Batches | COMPLETE |
| Cheque Planning | `/cheques` | Cheques | PARTIAL |
| Operational Approvals | `/approvals` | Approvals | COMPLETE |
| Pricing Approvals (discount writeback) | `/pricing-approvals` | Discount Approvals | COMPLETE |
| Procurement Hub | `/procurement` (`overview\|history\|segments\|foc\|suppliers\|margins\|optimization`) | Procurement | COMPLETE |
| Product Content Admin | `/products/:id/admin` | Product Experience | COMPLETE |
| Item Intelligence | `/products/:id/intel` | Product Experience | COMPLETE |
| Catalog Intelligence | `/catalog-intelligence` | Product Experience | COMPLETE |
| Image Enrichment | `/image-enrichment` | Enrichment | COMPLETE |
| WhatsApp Campaigns | `/campaigns` | WhatsApp | COMPLETE |
| WhatsApp Inbox | `/whatsapp/inbox` | WhatsApp | COMPLETE |
| PBX Live | `/pbx/live` | PBX | COMPLETE |
| Delivery Dashboard | `/delivery` (`dispatch\|my\|analytics`) | Delivery | COMPLETE |
| Marketplace channels (المنصات والتطبيقات) | `/marketplace` (tabs orders / manual / listings / channels / settlement) | Marketplace | BUILT (dark — `MARKETPLACE_ENABLED`) |
| Payments | `/payments` | Payments | PARTIAL |
| Payment Audit | `/payment-audit` | Payments | PARTIAL |
| Tasks | `/tasks` (`dashboard\|schedules\|:id`) | Tasks | PARTIAL |
| Chronic Classifier | `/chronic-classifier` | Chronic | COMPLETE |
| Inventory Dashboard | `/inventory` | Catalog | COMPLETE |
| Recommendations | `/recommendations` | Recommendations | PARTIAL |
| Invoices | `/invoices` | Invoices | PARTIAL |
| HR (attendance admin) | `/hr` | HR | COMPLETE |
| ERP Permissions | `/erp-permissions` | ERP / Users | COMPLETE |
| Targets | `/targets` | Dashboard | COMPLETE |
| Branch KPI Board (تارجت/تحقيق matrix) | `/kpi-board` | Forecasting (doc 16) | COMPLETE |
| PIC Analytics (تحليلات الـ PIC) | `/customers/pic-analytics` | PIC Analytics (doc 33) | COMPLETE — tabs: overview · PICs · groups · retention · call center · missed · new numbers; Excel export |
| Forecast Scenarios (factor-driven targets) | `/forecast-scenarios` | Forecasting (doc 16) | COMPLETE |
| Announcements | `/announcements` | Notifications | COMPLETE |
| Phone Alerts (تنبيهات الموبايل) | `/phone-alerts` | Notifications (phone alerts) | COMPLETE — policies · owners · branch mobiles · channel · log · switches |
| بدل الروشتة — cases | `/replacement` | Replacement (doc 25) | PHASE 0 — KPI strip, outstanding split, exception chips, universal search |
| بدل الروشتة — case workspace | `/replacement/:id` | Replacement (doc 25) | PHASE 0 — progress rail, lineage tree (confirm/reject proposed receipts), items, append-only ledger, exceptions, reconciliation |
| Unified Inbox (Omni) | `/omni/inbox` | Omni / CEP | PARTIAL (Phase 0 — WA + calls, one timeline) |
| Channel Accounts (Omni) | `/omni/accounts` | Omni / CEP | PARTIAL (Phase 1 — multi-number WhatsApp health dashboard) |
| Supervisor Wallboard (Omni) | `/omni/wallboard` | Omni / CEP | PARTIAL (Phase 2 — live calls + spy/whisper + queue/agent stats) |
| Automations (Omni) | `/omni/automations` | Omni / CEP | COMPLETE (Phase 4 — no-code rule builder) |
| Comms Analytics (Omni) | `/omni/analytics` | Omni / CEP | COMPLETE (Phase 5 — cross-channel BI) |
| Audit | `/audit` | Audit | PARTIAL |
| Trusted Networks (الشبكات الموثوقة) | `/access/networks` | Access (admin only) | COMPLETE (N1) |
| Devices (الأجهزة) | `/access/devices` | Access (admin only) | COMPLETE (N2) |
| Network policy (سياسة الشبكات) | `/access/zone-policy` | Access (admin only) | COMPLETE (N3) |
| Account Security (2FA) | `/security` | Users (all roles) | COMPLETE |
| Help guide (دليل الاستخدام) | `/help` (+ «؟ مساعدة»/F1 panel on every screen) | Help (all roles) | COMPLETE |
| Gamification (التحفيز) | `/gamification` (`?tab=me\|leaderboard\|branches\|badges\|rules\|champions\|challenges\|rewards\|redemptions\|reports\|settings`) + card on `/dashboard` and `/me` | Gamification (all roles; reports/settings by RBAC) | COMPLETE |
| **Mobile — Gamification** | `/m/gamification` | Level, points, streak, open items, branch ranking | COMPLETE |
| **Mobile — Rider** | `/rider` | Delivery (standalone) | COMPLETE |
| **Mobile — Reservations** | `/m/reservations` | Reservations (standalone mobile) | COMPLETE |
| **Mobile — New Reservation** | `/m/reservations/new` | Reservations (standalone mobile) | COMPLETE |
| **Mobile — Reservation Detail** | `/m/reservations/:id` | Reservations (standalone mobile) | COMPLETE |
| **Mobile — Transfers** | `/m/transfers` | Transfers (standalone mobile; list/new/detail + workflow) | COMPLETE |
| **Mobile — Approvals Inbox** | `/m/approvals` | Operational + pricing + HR (تشغيلية/HR toggle; admin/supervisor/purchasing) | COMPLETE |
| **Mobile — Shortage** | `/m/shortage` | Shortage logging from the floor (list/new/detail) | COMPLETE |
| **Mobile — Delivery Status** | `/m/delivery` | Live delivery order-status board (monitoring; dispatch/manager roles) | COMPLETE |
| **Mobile — Demand Intake** | `/m/demand` | Lost-sales / unmet-demand capture + queue (list/new/detail) | COMPLETE |
| **Mobile — Item/Stock Lookup** | `/m/items` | Price + stock across branches (floor lookup) | COMPLETE |
| **Mobile — Notifications** | `/m/notifications` | Alerts inbox (via top-bar bell) + Web Push (VAPID) opt-in toggle | COMPLETE |
| **Mobile — Customer Lookup** | `/m/customers` | Profile + loyalty + recent reservations | COMPLETE |
| **Mobile — My Incentives** | `/m/my-incentives` | Own incentive earnings | COMPLETE |
| **Mobile — Tasks** | `/m/tasks` | Operational tasks (list/detail/complete) | COMPLETE |
| **Mobile — Voucher Redeem** | `/m/vouchers` | OTP voucher redemption at POS | COMPLETE |
| **Mobile — Stock Count** | `/m/stock-count` | Sessions + live barcode count entry (instant variance) | COMPLETE |
| **Mobile — My Count Today** | `/m/daily-count` | Small daily blind count (≈20 risk-weighted items per salesperson), camera scan, offline queue — dark (`DAILY_COUNT_ENABLED`) | BUILT (dark) |
| **Mobile — POS Order** | `/m/pos` | Indirect-POS order capture → push to cashier (نقطة البيع) | COMPLETE |
| **Mobile — QA Inspection** | `/m/qa` | Branch QA inspections (templates + pass/fail/na + score) | COMPLETE |
| **Mobile — Attendance** | `/m/attendance` | Geofenced GPS clock in/out | COMPLETE |
| **Public — Delivery Tracking** | `/track/:token` | Customer live order tracking (tokenized, no login) | COMPLETE |

> **Mobile web surfaces** live outside the desktop sidebar `Layout` under their own
> lean `MobileLayout` shell (phone-friendly, touch-first, plain mobile web — no PWA).
> Phone logins are redirected to `/m`. Pilot module: reservations. Details:
> [05_UI_REGISTRY.md](05_UI_REGISTRY.md#mobile-web-surfaces-standalone--no-desktop-layout)

Full screen details: [05_UI_REGISTRY.md](05_UI_REGISTRY.md)

---

## BUSINESS RULES INDEX

| Domain | Rule Count | Doc |
|--------|-----------|-----|
| Branch | 3 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Catalog | 5 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Reservation | 6 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Demand | 6 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Transfer | 8 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Customer / CRM | 9 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Voucher | 12 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Incentive | 8 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Stock Count | 5 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Shortage | 4 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Notifications | 6 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Purchasing Engine | 7 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Users / Permissions | 6 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |
| Config | 5 | [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md) |

---

## KNOWN DUPLICATIONS SUMMARY

| ID | Issue | Severity |
|----|-------|----------|
| DUP-001 | Two parallel demand-intake workflows (Reservations vs Demand) | HIGH |
| DUP-002 | Four separate chatter implementations | MEDIUM |
| DUP-003 | ERP match fields duplicated on Reservation and Transfer | MEDIUM |
| DUP-004 | FollowUpTask exists in both demand and followups apps | ✅ RESOLVED (2026-06-21) — renamed demand→DemandFollowUp |
| DUP-005 | Three overlapping item search components | LOW |
| DUP-006 | Multiple stock level data sources | MEDIUM |

Full report: [08_DUPLICATION_REPORT.md](08_DUPLICATION_REPORT.md)

---

## TOP TECHNICAL DEBT

| ID | Issue | Severity |
|----|-------|----------|
| TD-C001 | No role-based UI action guards | CRITICAL |
| TD-C002 | ERP write operations are manual with no verification | CRITICAL |
| TD-C003 | No automated SLA escalation | ✅ RESOLVED (2026-06-21) |
| TD-H001 | ChatterMessage missing voice note | ✅ RESOLVED (2026-06-21) |
| TD-H002 | ERP match uses loose integer refs, not FKs | HIGH |
| TD-H005 | No React error boundaries on detail pages | HIGH |
| TD-L003 | Zero automated tests | ⚠️ OUTDATED — test suite exists (auth, permissions, reservations, transfers, vouchers+eligibility, notifications, demand SLA, analytics, finance, incentives) |

Full report: [09_TECHNICAL_DEBT_REPORT.md](09_TECHNICAL_DEBT_REPORT.md)

---

## MANAGEMENT COMMANDS REFERENCE

| Command | App | Purpose | Schedule |
|---------|-----|---------|----------|
| `segment_customers` | customers | CRM segmentation + churn scoring + health profiles | Daily |
| `tag_chronic_items` | chronic | Detect + tag chronic medications | Weekly |
| `sync_erp` | sync | SOFTECH → PostgreSQL sync | Configurable |
| `demand_engine_run` | purchasing | Run demand calculation | Daily |
| `generate_demand_records` | demand | Update ItemDemandStat | Daily |
| `generate_followup_tasks` | followups | Create scheduled follow-up tasks | Daily |
| `send_followup_reminders` | notifications | Send overdue follow-up reminders | Hourly |
| `phone_alerts_tick` | notifications | Remind / escalate / expire open phone alerts | Every minute |
| `morning_brief` | insights | 09:00 branch morning brief over WhatsApp (`MORNING_BRIEF_SEND_ENABLED`, default OFF) | Daily 09:00 Cairo |
| `check_demand_sla` | demand | Escalate demand-intake SLA breaches (new>10m, assigned>20m) | Hourly |
| `seed_trusted_networks` | access | Seed trusted networks from branch `db_host` values + ZeroTier staff VPN; dry run unless `--apply`, idempotent | One-time setup |
| `seed_config` | config | Seed default settings + dropdown options (incl. `replenishment_pick_zones` rules) | One-time setup |
| `seed_kpi_config` | forecasting | Seed branch-KPI config: `ChannelBucketMap` (from `SoftechPersonClassif`) + `BeautyClassRule` (doc 16); never overwrites owner edits unless `--reset-defaults` | One-time setup |
| `build_kpi_rollups` | forecasting | Materialise `KpiActualRollup` monthly branch actuals from `PurchaseHistory` (`--year --month` \| `--months N`) (doc 16) | Daily / monthly close |
| `backfill_sales_history` | sync | One-time historical `PurchaseHistory` backfill from SOFTECH month-by-month (`--months N` \| `--start --end`) + rebuild KPI rollups (doc 16 Phase 3.5) | One-time setup |
| `build_crew_rollups` | crews | Call-center crew KPIs → `KpiActualRollup` crew rows (sales/profit/beauty/orders/PICs from the crew's dated seller codes, net of returns + `call_count` from Issabel CDR, `--cdr-csv` or live); replaced `build_call_center_rollups` (crews piece 2b Part B) | `rollup_refresh` (stale months) / on CDR pull |
| `sync_in_transit` | transits | SOFTECH doccode-125 → InTransitTransfer cache (expiry/batch per line; receiver = header `cust_branch_code`; receipt = 25-doc via `docnumber2` link — docnumbers are per-branch sequences, never globally unique). `--doc N --date YYYY-MM-DD` for indexed single-doc debug | Every 15 min |
| `seed_pick_zones` | transits | Bootstrap default pick zones + classification rules (PickZone tables; then managed from `/pick-zones`) | One-time setup |
| `seed_approval_workflows` | approvals | Seed approval workflows (+ HR/operational categories) | One-time setup |
| `set_branch_coords` | branches | Set branch GPS from CSV (geofence) / `--report` coverage | As needed |
| `send_test_push` | notifications | Send a test Web Push to a user's devices (real-device check) | Manual |
| `backfill_omni` | omni | Seed legacy ChannelAccounts + envelope historical WA/call data into unified timelines (idempotent) | One-time setup |
| `seed_omni_automations` | omni | Seed 4 starter automation rules (complaint/VIP/delivery/missed-call) | One-time setup |
| `flush_pos_orders` | pos_orders | Drain the offline retry queue — push `queued`/`push_failed` orders into SOFTECH | Every few min / on reconnect |
| `reconcile_pos_orders` | pos_orders | Read back pending → final SOFTECH docnumber; mark `settled` | Every 15 min |
| `pos_probe` | pos_orders | SOFTECH connectivity/diagnostic probe for the POS writer | Manual |
| `reconstruct_replacement_cases` | replacement | Rebuild بدل cases from the A/P + PurchaseLine + PurchaseHistory mirrors (`--from` default 2025-06-01, `--supplier`, `--branch`, `--limit`, `--doc BR/NO/DATE`; `--reset-reconstructed --confirm` wipes derived Phase-0 output, refused after any human decision). Read-only vs SOFTECH, idempotent | After `sync_ap_reconciliation` (daily) — not scheduled yet |
| `run_forecast` | forecasting | Run demand/sales forecast | Daily |
| `near_expiry_scan` | batches | Scan batches nearing expiry | Daily |
| `sync_purchase_expiry` | batches | Backfill purchase-invoice lines carrying an entered expiry (`stktrans.itemexpirydate`, doccode 10) from **main** suppliers (`SupplierSegmentation` OFFICIAL_DISTRIBUTOR+MANUFACTURER) into `PurchaseExpiryEntry` — the mirror behind the **Purchase-Expiry Physical Audit** report (`/batches` → تدقيق صلاحيات الشراء → spawns a `stockcount` `expiry_audit` session). `--years 3` \| `--from/--to` \| `--branch` \| `--categories`. Idempotent + re-runnable (re-run after re-classifying suppliers as main). Read-only SOFTECH. Needs `run_procurement_engine` run first to classify suppliers | One-time `--years 3` backfill; then **scheduled daily 07:00** (`purchase_expiry_sync` APScheduler job, rolling ~4-month incremental window, additive); re-run `--years 3` when the main-supplier set changes |
| `import_coupon_archive` | vouchers | Build the gift-coupon serial archive from SOFTECH supplier-1268 purchases (`--csv` probe export or `--softech` live, SELECT only) + the Excel `Serial Database` (`--excel`); idempotent, flags reused numbers/codes | One-time; re-run after each stocking |
| `generate_coupon_batch` / `export_coupon_batch` | vouchers | Next coupon serial batch (unique serials/codes, never-reused expiry keys checked against SOFTECH stkbalexpiry) + print sheet + DataLoad grid | Per restock |
| `sync_coupon_lifecycle --notify` | vouchers | Coupon movement mirror (READ-ONLY) + yesterday's misuse digest notification; scheduled daily 06:20 (`coupon_lifecycle_sync`) | Daily (scheduler) |
| `investigate_pic_merge` | customers | B7 — READ-ONLY probe of how SOFTECH deactivates a customer code (PIC) and stores points: schema, flag-column distributions, triggers, tables carrying a PIC, duplicate-phone PIC groups, `--pic A --pic B` side-by-side (phones masked, no names) → `scratch/pic_merge_probe.txt` | Once, before the merge design |
| `investigate_pic_replication` | customers | B7 — READ-ONLY HQ vs every branch node: where HQ's non-active codes exist and with what status, status/lock/balance mismatches, `table_dumped` replication stamps, SOFTECH code-change/parent tables (no names, no phones) → `scratch/pic_replication_probe.txt` `--drift`: last editor of each open branch-stricter code on its node + suggestion (stricter wins policy). | Before the merge build |
| `check_customer_status_drift` | customers | B7 step 2 — READ-ONLY daily HQ vs branch-node check of customers' status / lock / points flags → `CustomerStatusDrift` rows; `--notify` alerts admin + supervisor (scheduled 06:40) | Daily (scheduler) |
| `push_customer_branch_copy` | customers | B7 step 3 — copy a customer's HQ flags (status / lock / deceased / points / special discount) onto a branch node's copy; only changed flags, optimistic WHERE, read back, `BranchCopyWrite` + AuditLog. Dry run unless `--commit` AND `CUSTOMER_BRANCH_COPY_WRITE_ENABLED` | Pilot: one code at a time |
| `remove_from_points` | customers | B7 Option B — at HQ: points flag off + balance earned since the reset cleared (picpoints −balance, doc '0', branch 100), for customers reset by user 19; read back, `PointsRemoval` + AuditLog, 50 per run, stops at first problem. Dry run unless `--commit` AND `POINTS_REMOVAL_WRITE_ENABLED` | Batches, then branch copies via `--from-drift` |
| `build_merge_candidates` | customers | B7 merge queue — rebuild duplicate customer-code candidates from HQ (shared real phone + same/similar name; family never; main = older creation → points → latest sale). READ-ONLY vs SOFTECH; keeps reviewers' decisions. Weekly Sat 05:30 (`CUSTOMER_MERGE_QUEUE_ENABLED`). Review at `/customers/merge` (admin/supervisor/call_center, maker-checker) | Then `merge_customer_codes` |
| `merge_customer_codes` | customers | B7 merge part 2 — for APPROVED pairs at HQ: old code's balance moved to the main code (picpoints −/+ tagged `B7 merge <id>`, doc '0', branch 100, idempotent by tag), old code closed (`phcodestatus='0'`), read back; `CustomerMergeWrite` + AuditLog; our mirror gets `merged_into_pic`. Dry run unless `--commit` AND `CUSTOMER_MERGE_WRITE_ENABLED`; ≤ 20 per batch; stops at first problem | Branch copies via `--from-drift` |
| Contact consent (P-05) | customers | One rule for every outbound sender (`apps/customers/consent.py`): refill reminders and campaigns need a recorded yes, service messages are allowed unless refused, closed/deceased/entity codes get nothing; WhatsApp STOP withdraws all. Captured on the POS customer bar and the customer page; `GET/POST /api/customers/<id>/consent/`. Doc 37 | Counsel confirmation; measurement screen |
| `check_message_delivery` | whatsapp | Delivery checker: did voucher OTPs / portal login links reach the customer? Reads Meta's receipts via the message id kept on `VoucherOTP` / `PortalLogin` (sent / delivered / read / failed / no receipt / not sent); live status on the redemption screen; daily 07:10 notice + webhook-silence check. Read-only. Doc 41 | — |
| `investigate_gift_vouchers` | sync | READ-ONLY probe of coupon stocking (supplier 1268); `--docs N,M` dumps docs in full | Manual |
| `run_procurement_engine` | procurement | Recompute procurement/supplier metrics | Daily |
| `sync_insurance_cache` / `sync_motalbas` / `reimport_all_claims` | insurance | Sync SOFTECH motalba claims into PG mirror | Configurable |
| `bi_backfill` / `bi_rebuild` / `bi_rebuild_recent` / `bi_grant` / `bi_import_workbook` | bi | Owner BI: night back-fill of monthly finance snapshots from SOFTECH (one month per run, `BackfillMonth` ledger, `bi_backfill_window`); rebuild `ActualMonth`; grant/revoke `BiAccess`; import the owners' workbook | Backfill: nightly in window (office); `bi_rebuild_recent` scheduler 06:15 |
| `seed_loyalty` | loyalty | Seed loyalty program defaults | One-time setup |
| `seed_approval_workflows` | approvals | Seed operational + HR approval workflows | One-time setup |
| `run_ami_bridge` / `sync_pbx_extensions` | pbx | Issabel AMI live-call bridge + extension sync | Long-running / periodic |
| `run_gamification` | gamification | Award points for recorded work (`--days N` backfill + close yesterday; `--seed [--reset-defaults]` rules/levels/badges). READ-ONLY vs everything else, never SOFTECH; idempotent (unique source key per event) | Scheduler: `gamification_score` every 30 min + `gamification_day_close` 00:20 + `gamification_champions` 1st of month 01:05 (`--crown YYYY-MM` manual) (`GAMIFICATION_ENABLED`) |
| `build_pic_facts` | pic_analytics | Rebuild `PicDayFact` (delete+rebuild per day range, idempotent) and `PicRollup` for PIC Analytics; `--since YYYY-MM-DD` (history starts 2024-08-01). Read-only vs SOFTECH | Scheduler `pic_facts` daily 04:15 |
| `sync_pbx_cdr` | pbx | Pull PBX call records into `CdrCall` (idempotent on `unique_id`), resolve the PIC per call; feeds PIC Analytics call tabs | Scheduler `pbx_cdr_sync` every 10 min + `pbx_cdr_relink` daily 03:55 (re-resolves PICs) |
| `renormalise_pbx_numbers` | pbx | Recompute `CdrCall.customer_number` / `phone_key` / `line_prefix` from the stored raw numbers (Egyptian national form, line prefixes 81-85 / 91-95 stripped), relink PICs, re-key `PhoneLabel`; dry run by default, `--commit` writes. Our tables only | Manual (after a numbering-rule change) |

> **Web Push (VAPID):** keys live in env (`WEBPUSH_VAPID_PUBLIC_KEY` /
> `_PRIVATE_KEY` / `_ADMIN_EMAIL`). Generate with `npx web-push generate-vapid-keys`
> (or the EC P-256 → base64url method); dev keys are in `.env`. iOS delivers Web
> Push only to an **installed PWA** (Safari 16.4+).
>
> **Attendance geofence** needs branch coordinates. Fill `branch_coords_template.csv`
> (generated with all branches missing coords) and run
> `python manage.py set_branch_coords branch_coords_template.csv`.

---

## TECHNOLOGY STACK REFERENCE

| Layer | Technology | Version |
|-------|-----------|---------|
| Backend framework | Django | 4.2.13 |
| REST API | Django REST Framework | 3.15.1 |
| Authentication | djangorestframework-simplejwt | 5.3.1 |
| Async server | Daphne (ASGI) | — |
| Real-time | Django Channels | — |
| Message broker | Redis | — |
| Task scheduling | APScheduler | 3.10.4 |
| Primary DB | PostgreSQL | — |
| ERP DB | Sybase ASE | — |
| ERP connector | jConnect JDBC via jpype (`config/sybase.py`) | — |
| OCR | Google Gemini API + pytesseract + EasyOCR | — |
| Fuzzy matching | rapidfuzz | — |
| QR codes | qrcode | — |
| Excel | openpyxl | — |
| Image processing | Pillow + imagehash | — |
| Config | python-decouple | 3.8 |
| Frontend | React | 18.2 |
| Build tool | Vite | 5.0 |
| Routing | React Router | 6.22 |
| State management | Zustand | 4.5 |
| Server state | TanStack Query | 5.17 |
| HTTP client | Axios | 1.6.7 |
| Styling | Tailwind CSS | — |
| Date utilities | date-fns | 3.3 |
| Browser OCR | Tesseract.js | 7.0 |
