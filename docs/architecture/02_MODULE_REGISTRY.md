# 02 — Module Registry

Every module in the platform is registered here with its purpose, status, and dependency map.

---

## BRANCHES

| Field | Value |
|-------|-------|
| App | `apps/branches` |
| Purpose | Physical pharmacy location master + per-branch feature flags |
| Status | **COMPLETE** |
| Migrations | 14 |
| Models | `Branch`, `BranchSettings` |
| Key APIs | `/api/branches/` |
| Related Tables | branch (PK for all scoped entities) |
| Related Screens | BranchSelect component (global); branch settings (kind, display order); «إظهار الفروع المغلقة» toggle on report filters (admins) |
| Business Rules | `kind` is the only liveness authority (hq / retail live; closed / call_center / `pending` not); new SOFTECH branches arrive `pending`; one hq via `hq_code()`; `display_order` orders lists; `is_operational` = temporary pause (and the reservation gate); `is_active` = history; `notifications_enabled` suppresses branch-wide alerts. See [07_BUSINESS_RULES.md](07_BUSINESS_RULES.md#branch-rules) |

---

## CATALOG

| Field | Value |
|-------|-------|
| App | `apps/catalog` |
| Purpose | Item master, stock levels, barcodes, bundles, variant groups |
| Status | **COMPLETE** |
| Migrations | 21 |
| Models | `Item`, `Category`, `ItemStock`, `ItemBarcode`, `ChronicMedication`, `CatalogVariantGroup`, `VariantMember`, `ProductBundle`, `BundleItem` |
| Key APIs | `/api/items/` |
| Related Tables | item (FK in virtually every domain table) |
| Related Screens | ProductCatalogPage, ProductDetailPage, ItemSearchWidget |
| Business Rules | `EXCLUDED_STORE_CODES = {'102','103','105'}` excluded from operational stock; `can_transact` field gates selling/transferring |
| Dependencies | branches (ItemStock per branch) |

---

## CUSTOMERS

| Field | Value |
|-------|-------|
| App | `apps/customers` |
| Purpose | Customer master, health profiling, purchase history, CRM segmentation |
| Status | **COMPLETE** |
| Migrations | 16 |
| Models | `Customer`, `CustomerNote`, `CustomerHealthProfile`, `PurchaseHistory`, `PurchaseHistoryLine` |
| Key APIs | `/api/customers/` |
| Related Tables | customers_customer, customers_purchasehistory, customers_purchasehistoryline |
| Related Screens | CustomersPage, CustomerDetailPage, ChronicClassifierPage |
| Business Rules | 7-segment CRM (vip/loyal/regular/at_risk/dormant/new/churned); churn scoring 0–1; health profile auto-computed via `segment_customers` command |
| Dependencies | branches, catalog |

---

## RESERVATIONS

| Field | Value |
|-------|-------|
| App | `apps/reservations` |
| Purpose | End-to-end reservation workflow for out-of-stock customer requests |
| Status | **COMPLETE** |
| Migrations | 21 |
| Models | `Reservation`, `ReservationDownpayment`, `ReservationStatusLog`, `ReservationImage`, `ReservationActivity` |
| Key APIs | `/api/reservations/` |
| Related Tables | reservations_reservation, reservations_reservationactivity |
| Related Screens | ReservationsPage, ReservationsKanban, NewReservationPage, ReservationDetailPage |
| Business Rules | Status machine: pending→available→contacted→confirmed→fulfilled/cancelled/expired; ERP match post-fulfillment; downpayment tracking; Odoo-style activity chatter |
| Dependencies | catalog, customers, branches, users, notifications |

---

## DEMAND

| Field | Value |
|-------|-------|
| App | `apps/demand` |
| Purpose | Structured demand capture with SLA tracking, follow-up tasks, lost-sale intelligence |
| Status | **COMPLETE** |
| Migrations | 2 |
| Models | `DemandRecord`, `DemandItem`, `FollowUpTask`, `DemandLog`, `ItemDemandStat` |
| Key APIs | `/api/demand/` |
| Related Tables | demand_demandrecord, demand_demanditem, demand_itemdemandstat |
| Related Screens | DemandPage, DemandDashboardPage, DemandDetailPage, FollowUpsPage |
| Business Rules | SLA: 10 min new→assigned, 20 min assigned→contacted; 7 loss reasons; demand stats aggregated daily per item per branch |
| Dependencies | catalog, customers, branches, users, notifications |

---

## TRANSFERS

| Field | Value |
|-------|-------|
| App | `apps/transfers` |
| Purpose | Inter-branch transfer request approval workflow (no stock mutations) |
| Status | **COMPLETE** |
| Migrations | 11 |
| Models | `TransferRequest`, `TransferRequestItem`, `TransferRequestMessage` |
| Key APIs | `/api/transfers/` |
| Related Tables | transfers_transferrequest, transfers_transferrequestitem |
| Related Screens | TransfersPage, NewTransferPage, TransferDetailPage |
| Business Rules | 8-state machine (draft→pending→approved→rejected→needs_revision→sent_to_erp→completed→cancelled); ERP match after completion; Odoo-style chatter with voice notes |
| Dependencies | catalog, branches, users, notifications, purchasing (recommendation FK) |

---

## USERS

| Field | Value |
|-------|-------|
| App | `apps/users` |
| Purpose | Staff profiles, role-based access, ERP user cache |
| Status | **COMPLETE** |
| Migrations | 12 |
| Models | `ERPUser`, `StaffProfile` |
| Key APIs | `/api/users/`, `/api/auth/` |
| Related Screens | UserManagementPage, PermissionsMatrixPage |
| Business Rules | 9 roles (admin/call_center/pharmacist/salesperson/purchasing/delivery/viewer/supervisor/quality_manager); `access_all_branches` flag; `can_see_customer_phone` flag |
| Dependencies | branches |

---

## NOTIFICATIONS

| Field | Value |
|-------|-------|
| App | `apps/notifications` |
| Purpose | Persistent notifications + real-time WebSocket push + Odoo-style chatter |
| Status | **COMPLETE** |
| Migrations | 10 |
| Models | `Notification`, `NotificationLog`, `ChatterMessage`, `PhoneAlert`, `PhoneAlertAttempt`, `PhoneAlertPolicy` |
| Key APIs | `/api/notifications/`, `/api/notifications/phone-alerts/` |
| Related Screens | NotificationPanel, NotificationBell |
| Business Rules | 19 notification types; 5-min dedup window by `dedup_key`; BranchSettings gate; real-time via Channels group `notifications_user_{profile_id}` |
| Dependencies | users, branches, channels (Redis) |
| Phone alerts | `apps/notifications/phone_alerts/` (events, recipients, dispatch, sender, inbound, jobs, views): urgent reservation/transfer/task events go to staff phones over WhatsApp (`staff_alert` template, tap «استلمت», remark, reminders, escalation). Inbound taps via `apps/whatsapp/button_registry.py`; every-minute `phone_alerts_tick` job. Kill switches `PHONE_ALERTS_SEND_ENABLED` / `MORNING_BRIEF_SEND_ENABLED` (default OFF = `dry_run` attempts). Also carries the weekly expiry worklist WhatsApp (`kind='brief'`, `event='expiry_worklist'`). Spec: `docs/superpowers/specs/2026-11-03-phone-alerts-and-morning-brief-design.md` |
| Morning brief | `apps/insights/brief.py`: 09:00 Africa/Cairo WhatsApp brief per branch (`morning_brief` template, «التفاصيل» tap), reuses `InsightEngine`, `KpiResolver` and `apps/forecasting/kpi_board.py`; replaces the 07:30 daily insights send for brief recipients once live |

---

## PURCHASING

| Field | Value |
|-------|-------|
| App | `apps/purchasing` |
| Purpose | Demand engine, ABC analysis, safety-stock calculations, transfer recommendations |
| Status | **PARTIAL** (engine complete; UI procurement hub partial) |
| Migrations | 14 |
| Models | `EngineConfig`, `SalesTransactionLine`, `DemandCalculationRun`, `ItemDemandMetrics`, `ItemDemandAggregated`, `TransferRecommendation` |
| Key APIs | `/api/purchasing/`, `/api/procurement/` |
| Related Screens | PurchasingDashboard, ProcurementHubPage |
| Business Rules | Weighted avg: 30d×0.5 + 90d×0.3 + 365d×0.2; ABC A=70%/B=90%; safety-stock tiers (high/mid/low/vlow multipliers) |
| Dependencies | catalog, branches, transfers |

---

## INVOICES

| Field | Value |
|-------|-------|
| App | `apps/invoices` |
| Purpose | Supplier invoice capture, OCR extraction, fuzzy item matching |
| Status | **PARTIAL** |
| Migrations | 8 |
| Models | `VendorProfile`, `VendorItemMapping`, `SupplierInvoice`, `InvoiceLine` |
| Key APIs | `/api/invoices/` |
| Related Screens | InvoicePage |
| Business Rules | OCR via Google Gemini; fuzzy matching via rapidfuzz; VendorItemMapping learning table accumulates match confirmations |
| Dependencies | catalog |

---

## VOUCHERS

| Field | Value |
|-------|-------|
| App | `apps/vouchers` |
| Purpose | Production-grade voucher platform with OTP verification and POS redemption document |
| Status | **COMPLETE** |
| Models | `Voucher`, `VoucherAssignment`, `VoucherOTP`, `VoucherRedemptionDocument`, `VoucherRedemption` |
| Key APIs | `/api/vouchers/` |
| Related Screens | VouchersPage |
| Business Rules | 4 categories (public/private/first_time/assigned); 4 discount types; HMAC-SHA256 OTP (never stored plain); 3-min OTP TTL; 15-min redemption document window; per-customer + per-day usage limits |
| Dependencies | catalog, customers, branches, users |

---

## INCENTIVES

| Field | Value |
|-------|-------|
| App | `apps/incentives` |
| Purpose | Sales incentive engine: programs, rules, transactions, settlements |
| Status | **COMPLETE** |
| Models | `IncentiveProgram`, `IncentiveRule`, `IncentiveRuleItem`, `IncentiveTransaction`, `IncentiveSettlement`, `AdjustmentEntry`, `IncentiveCalculationLog` |
| Key APIs | `/api/incentives/` |
| Related Screens | IncentivesPage |
| Business Rules | 5 incentive types (percent/fixed_per_unit/fixed_per_transaction/tiered); slab config JSON; per-person, per-branch, time-window filters; cross-period return reversal |
| Dependencies | users, catalog |

---

## STOCKCOUNT

| Field | Value |
|-------|-------|
| App | `apps/stockcount` |
| Purpose | Transaction-based stock count sessions with immutable snapshots |
| Status | **COMPLETE** |
| Models | `StockCountSession`, `StockCountSnapshot`, **daily counts:** `DailyCountPick`, `DailyCountAttempt` (immutable), `DailyCountSettings` |
| Key APIs | `/api/stockcount/` |
| Related Screens | StockCountPage |
| Business Rules | 6-stage session lifecycle (draft→snapshot_taken→exported→uploaded→variance_ready→closed); modes transaction/full/filtered/expiry_audit/**daily**; snapshot is IMMUTABLE after creation. **Daily counts (Project 2, 2026-11-03, dark: `DAILY_COUNT_ENABLED` + `BranchSettings.daily_count_enabled`):** `apps/stockcount/daily/` — risk-weighted blind lists per salesperson per day (`picker.py`), expected read live per item at submit (`service.py`), branch manager → central auditor review; `/api/stockcount/daily/`, `/m/daily-count`, «🧮 الجرد اليومي» tab on `/stock-count`; hourly job `daily_count_job`. Never writes to SOFTECH. Spec: `docs/superpowers/specs/2026-11-03-phone-scan-and-daily-counts-design.md` |
| Dependencies | branches, users |

---

## SHORTAGE

| Field | Value |
|-------|-------|
| App | `apps/shortage` |
| Purpose | Shortage list management with OCR + fuzzy item matching |
| Status | **COMPLETE** |
| Models | `ShortageList`, `ShortageItem` |
| Key APIs | `/api/shortage/` |
| Related Screens | ShortagePage |
| Business Rules | 3 list statuses (open/submitted/resolved); 4 item input sources (manual/voice/ocr/bulk); rapidfuzz match scoring; confirmed_by audit trail |
| Dependencies | catalog, branches, users |

---

## CALLCENTER

| Field | Value |
|-------|-------|
| App | `apps/callcenter` |
| Purpose | Call center case tracking and analytics |
| Status | **PARTIAL** |
| Migrations | 6 |
| Key APIs | `/api/callcenter/` |
| Related Screens | CallCenterPage, CasesPage, CallCenterAnalyticsPage |
| Dependencies | customers, users |

---

## FOLLOWUPS

| Field | Value |
|-------|-------|
| App | `apps/followups` |
| Purpose | Follow-up task management across reservations and demands |
| Status | **PARTIAL** |
| Migrations | 7 |
| Key APIs | `/api/followups/` |
| Related Screens | FollowUpsPage |
| Dependencies | reservations, demand, users |

---

## CHRONIC

| Field | Value |
|-------|-------|
| App | `apps/chronic` |
| Purpose | Chronic medication detection + customer condition tagging |
| Status | **COMPLETE** |
| Migrations | 3 |
| Key APIs | `/api/chronic/` |
| Related Screens | ChronicClassifierPage |
| Business Rules | `tag_chronic_items` command tags items; CustomerHealthProfile records 16 condition flags |
| Dependencies | catalog, customers |

---

## CONFIG

| Field | Value |
|-------|-------|
| App | `apps/config` |
| Purpose | Global key-value settings, configurable dropdowns, pharmacy profile singleton |
| Status | **COMPLETE** |
| Migrations | 3 |
| Models | `SystemSetting`, `DropdownOption`, `PharmacyProfile` |
| Key APIs | `/api/config/` |
| Business Rules | PharmacyProfile is pk=1 singleton; SystemSetting supports string/integer/decimal/boolean/json types |
| Dependencies | None |

---

## ANALYTICS

| Field | Value |
|-------|-------|
| App | `apps/analytics` |
| Purpose | Sales and performance analytics dashboards |
| Status | **PARTIAL** |
| Key APIs | `/api/analytics/` |
| Related Screens | AnalyticsHubPage, SalesDashboard, PerformanceDashboard |
| Dependencies | customers, catalog, branches |

---

## AUDIT

| Field | Value |
|-------|-------|
| App | `apps/audit` |
| Purpose | Platform-wide immutable audit trail |
| Status | **PARTIAL** |
| Migrations | 2 |
| Key APIs | `/api/audit/` |
| Related Screens | AuditPage |
| Dependencies | users |

---

## SYNC

| Field | Value |
|-------|-------|
| App | `apps/sync` |
| Purpose | ERP synchronization management (items, customers, transactions) |
| Status | **COMPLETE** |
| Key APIs | `/api/sync/` |
| Related Screens | SyncPage |
| Business Rules | One-way: SOFTECH → PostgreSQL; incremental sync (last N days); upsert strategy |
| Dependencies | catalog, customers, branches |

---

## FINANCE

| Field | Value |
|-------|-------|
| App | `apps/finance` |
| Purpose | Financial intelligence (CoA, P&L, cash flow, expense analytics) |
| Status | **PARTIAL** (UI scaffolded; backend reads external data) |
| Key APIs | `/api/finance/` |
| Related Screens | FinanceHubPage (tabs incl. GL: القيود، ميزان المراجعة، القوائم المالية، كشف حساب، دليل الحسابات) |
| General ledger | `apps/finance/gl/` — finance's own COA + journal + reports (doc 35); `/api/finance/gl/`; RBAC `ledger`, role `accountant`; no SOFTECH reads/writes |
| GL drafting engine | `apps/finance/gl/{drafting,rules,parties}.py`, `sources/*`, `queries/sybase_gl.py` (doc 35, Plan 2) — SOFTECH SELECT-only readers → versioned `PostingRule`s → **draft** entries via `ledger.save_draft`; parties (`GLParty`), maps (`GLSourceMap`), exceptions inbox, daily 08:30 job + «تحديث الآن»; never approves, never writes SOFTECH |
| GL close and reconcile | `apps/finance/gl/{close,corrections,compare,softech_stock,softech_checks,subledgers,manual_import,validation}.py` (doc 35, Plan 3) — month close with SOFTECH closing stock (read-only), auto-reversal, reopen cascade, year-end, late corrections into the first open month, ledger-vs-SOFTECH comparison, sub-ledgers, manual-journal import and workbook validation; screens `/finance/{close,subledgers,softech-compare}`; nightly `gl_compare_refresh` (off with `GL_DRAFTING_SCHEDULE_ENABLED`); never writes SOFTECH |

---

## BI (Owner Business Intelligence — ذكاء الأعمال)

| Field | Value |
|-------|-------|
| App | `apps/bi` |
| Purpose | Owner-only monthly actual P&L by branch (S1 Actuals). Spec: `docs/superpowers/specs/2026-11-29-business-intelligence-base-design.md` |
| Status | **S1 BUILT** (2026-12-03); **S2 BUILT** (2026-12-06) — debt register, facility instalments, monthly cash / working capital, bank ratios; **S3a BUILT** (2026-12-07) — plan engine + «الخطط» tab; **S3b BUILT on branch `claude/bi-s3b`** (2026-12-13, PR pending, not merged) — owner drawings, part-year branches, covenant checks, low/high shifts, «اختبارات الضغط» (S3c budget-vs-actual to follow) |
| Access | Two locks: RBAC module `bi` + an active `BiAccess` grant (granted by admin/owners; `manage.py bi_grant`; «الصلاحيات» tab) |
| Models | `BiAccess`, `BiLine`, `OfficialFigure`, `TopUp`, `BranchHistory`, `BackfillMonth`, `ActualMonth`, `ReconNote`, `ReferencePlan`; S2: `Facility`, `FacilityRate`, `FacilityMonth`, `WorkingCapitalFigure` (migrations 0007–0009; audit 0057 adds 7 actions); S3a: `Plan`, `PlanAssumption`, `PlanEvent`, `PlanOpening`, `PlanRun` (audit 0059 adds 6 actions: `bi_plan_changed`, `bi_plan_assumption_changed`, `bi_plan_event_changed`, `bi_plan_opening_changed`, `bi_plan_run`, `bi_plan_status_changed`); S3b: `PlanShift` (low / high shifts per plan; bi 0013 (drawings) + 0014 (`PlanShift`); audit 0060 adds `bi_plan_shift_changed`) |
| Lines | Totals are never stored: only `gross_profit` and `net_profit` are totals (`BiLine.is_total`); `operating_expenses` and unclassified «حسابات بدون بند» are normal lines; HQ is company-level (branch null), never a branch |
| SOFTECH | Read-only via the existing `FinanceSyncEngine`; back-fill `bi_backfill` (one month per run, `BackfillMonth` ledger, night window `bi_backfill_window`); nothing is ever written to SOFTECH |
| Engine | `backfill.py`, `allocation.py` (branch allocation), `actuals.py` (`ActualMonth` rebuild; nightly `bi_rebuild_recent` 06:15 for the last 3 months), `official.py` (official figures + Excel template/upload), `recon.py` (reconciliation + notes; a note goes stale when the difference moves by more than 1.00 EGP), `grid.py` |
| Top-ups | Rules `sales` / `equal_live` / `fixed`; a whole-year split by sales only when all 12 months have data, else 1/12 |
| Branch history | Open/close dates derived or manual (`BranchHistory`) |
| S2 Debt & Cash | `debt.py` (facilities, rate history, monthly balance/interest/principal/fees grid, bank Excel template + upload, loan-outflow conversion), `working_capital.py` (month-end cash/receivables/inventory/payables: entered > official > closed GL > captured (provisional); stock/receivable/payable days (cash cycle); `bi_capture_month_end` scheduler job, cron day 1,2 at 06:30, PostgreSQL only), `ratios.py` (debt/EBITDA, DSCR, interest cover, current ratio, utilisation, consumes the cash cycle, covenant breaches; `n/m` and `missing` never estimated), `debt_export.py`. P-40 line `facility_instalments` in `apps/finance/cash_view.py` |
| S3a Plan engine | `plans.py` (plan lifecycle: create, edit basics, revise, approve, lock), `plan_assumptions.py` (assumption catalogue, dated events, opening balances; every write needs a draft plan and a written why-note), `plan_inputs.py` (reads the S1/S2 PostgreSQL tables into one sorted inputs dictionary and its hash; a missing input is a problem, never a guess), `plan_engine.py` (pure function: monthly income statement, cash flow, balance sheet, ratios, break-even; no database, no clock; raises if the balance sheet is off by more than 0.05), `plan_runs.py` (build → hash → run → store: one `PlanRun` per plan, inputs hash and engine version; the same inputs reuse the stored run; `shown()` picks the run the screen displays), `plan_views.py` (the `/api/bi/plans/…` and `/api/bi/plan-meta/` endpoints: JSON shaping, the two BI locks, owner checks for approve and lock, error mapping to 400). `Plan.approved_run` pins the run a plan was approved with, so an approved plan's results never change and it cannot run again. An approved or locked plan never changes: edits are refused with a 400, a revision starts a new draft. Approving needs the run for the current hash; approving and locking also need an owner with the admin role. Company-level, owner-only; SOFTECH is not read. S3b (engine 2): owner drawings (lower cash and equity, not profit), part-year branches (opened inside the base year: estimated months; closed: zero), covenant limits and breaches per plan month, low / high shifts per plan (`plan_shifts.py`) and «اختبارات الضغط» (`plan_stress.py`: scenarios, one-at-a-time sweep, two-assumption grid, what breaks first; calculated on request from the shown run) |
| Commands | `bi_backfill`, `bi_rebuild`, `bi_import_workbook`, `bi_grant` |
| Key APIs | `/api/bi/` — `access/`, `grants/`, `lines/`, `actuals/` (+`export/`), `official/` (+`template/`, `upload/`, `balance/`), `topups/`, `branch-history/`, `recon/`, `backfill/`, `reference-plans/`; S2: `facilities/`, `facilities/<id>/` (+`?year=`, `rates`, `months`), `facility-months/template` + `upload`, `loan-outflows` + `convert`, `cash/` + `cash/<y>/<m>/<field>/`, `ratios/`, `debt-cash/export/`; S3a: `plans/`, `plans/<id>/`, `plans/<id>/assumptions/` (+`<aid>/`), `plans/<id>/events/` (+`<eid>/`), `plans/<id>/opening/<line_code>/`, `plans/<id>/run/`, `plans/<id>/results/`, `plans/<id>/revise/`, `plans/<id>/approve/`, `plans/<id>/lock/`, `plan-meta/`; S3b: `plans/<id>/shifts/` (low / high), `plans/<id>/stress/scenarios/`, `stress/sweep/`, `stress/grid/` (GET, nothing stored) |
| Screens | `BiPage` (`/bi` «ذكاء الأعمال») — tabs actuals, official, topups, recon, branches, debt («الديون والنقدية», `DebtCashTab.jsx` + `FacilityPanel.jsx`), plans («الخطط», `PlansTab.jsx` + `Plan*.jsx`: list → plan in the page, sections stacked; S3b adds the shifts section and «اختبارات الضغط»: scenarios, sweep, grid), access |
| Help | `apps/help/content/bi.py` |
| Rollout (owner) | `bi_grant` for Bassem, Admin, Dr Fady, Magy (an owner grants the accountant from «الصلاحيات») → `bi_import_workbook` (2020–2023, H1 2024, reference plan) → accountant uploads official 2024–2025 income statements and 2020–2025 balance sheets → `bi_backfill --max-months 1` nightly in the window until 2020-01…2025-12 are done/no_source → `bi_rebuild` |

---

## POS ORDERS (Indirect-POS Writeback)

| Field | Value |
|-------|-------|
| App | `apps/pos_orders` |
| Purpose | Create **pending indirect-POS sales orders** in our system and push them into SOFTECH for a branch cashier to settle. This is a **live SOFTECH writeback channel** (the Phase-2 writer from doc 14 — now BUILT), modeled on `discount_approvals/replication.py`. |
| Status | **COMPLETE** (desktop + mobile + writer + reconciler + offline queue) |
| Models | `SoftechSalesOrder` (header, 8-status lifecycle), `SoftechSalesOrderLine` (→ `stktrans5`), `SoftechSalesOrderPayment` (→ `branchesales5`, split tenders) |
| Lifecycle | `draft → ready → queued → pushing → pushed → settled` (+ `push_failed`, `cancelled`). Immutable once `pushing`/`pushed`/`settled`/`cancelled` (`is_locked`); corrections are done via a return order. |
| Write surface | **PENDING side only:** `stktransm5` (header) + `stktrans5` (lines) + `branchesales5` (tenders). NEVER writes final `stktransm`/`stktrans`/`branchesales`, `stkbal`, `picpoints`, accounting or e-invoice — the cashier's settlement does that. |
| Idempotency | `client_token` (UUID, UNIQUE, stashed in SOFTECH `vf2`/comments) so a replayed offline create can't duplicate. |
| Key files | `writer.py` (transactional writer: collision-safe serial alloc + verify-readback + dry-run), `pricing.py` (transprice/tax/COGS mirror), `reconcile.py` (read-back reconciler pending→final), `discount_authority.py`, `batch_availability.py`, `reservation.py`, `validators.py`, `permissions.py` |
| Channels | cash / delivery / contract / insurance / employee / vip / permanent → SOFTECH `ptclassifcode`. Contract/insurance clone `companiesitems5` + `branchesalescc5` so the duplicate settles into a RETURNABLE contract sale. |
| Key APIs | `/api/pos-orders/` — list/create, `reference/`, `batches/`, `discount-suggest/`, `queue-status/`, `flush/`, `{id}/` detail, `{id}/ready/`, `{id}/push/`, `{id}/cancel/` |
| Commands | `flush_pos_orders` (drain the offline retry queue), `reconcile_pos_orders` (pending→final readback), `pos_probe` (SOFTECH connectivity/diagnostic) |
| Screens | Desktop `POSOrderPage` (`/pos`), Mobile `MobilePOSOrderPage` (`/m/pos`) |
| Extras beyond SOFTECH | referral doctor, prescription image, originating call/call-item link, notes, immutable `erp_payload`/`erp_readback`/`erp_error` audit |
| Docs | `SOFTECH_INDIRECT_POS_ORDER_WRITEBACK.md` (reverse-eng), `14_PHASE2_INDIRECT_POS_WRITER_DESIGN.md` (design), `POS_OFFLINE_RESILIENCE.md`, `POS_OPERATOR_RUNBOOK.md`, `MDA_INSTALL_RUNBOOK.md` |

---

## RPA (SOFTECH Screen Robot — روبوت الإدخال)

| Field | Value |
|-------|-------|
| App | `apps/rpa` (+ the attended Windows agent in `rpa_agent/`) |
| Purpose | An attended Windows agent types bulk spreadsheet data into SOFTECH screens (DataLoad-style) from approved, frozen recipes. Stage 1 = إذن صرف لفرع (doc 125), **dry-run only**: the agent types the document and then cancels it. |
| Status | **STAGE 1 BUILT** — switch `RPA_SOFTECH_ENTRY_ENABLED` (default OFF, registered in `config/writers.py`) |
| Models | `RpaScreen`, `RpaRecipe` (immutable once approved; one approved per screen), `RpaDevice`, `RpaJob`, `RpaDocument`, `RpaLine`, `RpaRun`, `RpaScreenshot` |
| Key APIs | `/api/rpa/` (staff: `jobs/`, `documents/`, `recipes/`, `devices/`, `status/`), `/api/rpa/agent/` (device-token agent: `claim/`, `documents/<id>/heartbeat/`, `documents/<id>/report/`, `runs/<id>/screenshot/`) |
| Permissions | RBAC module `rpa`; four-eyes approval of jobs and recipes (`approve`; a recipe's importer `created_by` and anyone who ever edited it — last editor `edited_by` plus every `rpa_recipe_edited` audit row — cannot approve it), recipe/device admin (`edit`); branch-scoped uploads; closed branch refused. The agent authenticates with a per-device token, not a user session. |
| Never-double-post | Before a document is handed out SOFTECH is searched for it (`RPA-<id>` reference, then fingerprint); a 10-minute lease that runs out sends the document to `needs_person`, never back to the queue (swept on every claim and by the 5-minute scheduler job `rpa_expire_leases`); the same upload (sha256) is refused twice. |
| SOFTECH access | Read-only in Stage 1 (verification lookups via `config/sybase.py`); the only entry path is the agent typing in the SOFTECH screen, and live mode needs the switch, the screen's `live` flag and an approved recipe. |
| Screens | `/rpa` — Jobs / Upload / Devices / Recipes (see [05_UI_REGISTRY.md](05_UI_REGISTRY.md)) |
| Docs | `docs/superpowers/specs/2026-11-16-softech-screen-rpa-design.md`, `docs/superpowers/plans/2026-11-16-softech-rpa-stage1.md`, `rpa_agent/README.md` |

---

## HELP (in-app user guide — دليل الاستخدام)

| Field | Value |
|-------|-------|
| App | `apps/help` |
| Purpose | Explain every screen, tab and module workflow to users in Arabic + English: «؟ مساعدة» button / F1 side panel on every staff screen, `/help` center, Ctrl+K search. Trainers rewrite the text in-app. |
| Status | **COMPLETE** — content for every staff route; CI test blocks a route without help |
| Content | `apps/help/content/<module>.py` (repo = source of truth, `T(ar, en)`); merged with trainer edits by `registry.py` |
| Models | `HelpOverride` (trainer edit per screen + `base_hash`), `HelpRevision` (immutable save/revert history), `HelpFeedback` (helpful + comment), `HelpEvent` (open/search usage) |
| Permissions | Read: any staff (`/api/help/` exempt from `ModuleAccessMiddleware`). Edit / history / feedback list / stats: RBAC `help`/`edit` (admin always; seeded for supervisor + quality_manager) |
| Key APIs | `/api/help/` (index), `search/`, `screens/{key}/` (GET/PUT/DELETE), `screens/{key}/revisions/`, `modules/{key}/`, `feedback/`, `feedback/{id}/resolve/`, `stats/`, `usage/`, `tour-event/`, `ask/`, `manual/`, `onboarding/`, `onboarding/learned/`, `onboarding/team/`, `training/{kind}/{key}/`, `quizzes/{module}/`, `quizzes/{module}/submit/` |
| Screens | Help panel in `Layout` / `MobileLayout` / `RiderLayout`; `HelpCenterPage` (`/help`) |
| Docs | [28_IN_APP_HELP.md](28_IN_APP_HELP.md) |

---

## OTHER APPS (index — see source for detail)

| App | API base | Status | Purpose |
|-----|----------|--------|---------|
| insurance | `/api/insurance/` | COMPLETE | Insurance claims (motalba/SOFTECH), clients, claim detail + print profiles/print; sync commands (`sync_insurance_cache`, `sync_motalbas`, `reimport_all_claims`) |
| loyalty | `/api/loyalty/` | COMPLETE | Loyalty points program + per-branch points (`seed_loyalty`) |
| referral | `/api/referral/` | COMPLETE | Referral doctor / referral program |
| forecasting | `/api/forecasting/` | COMPLETE | Demand/sales forecasting (`run_forecast`) |
| batches | `/api/batches/` | COMPLETE | Batch/expiry tracking + near-expiry scan (`near_expiry_scan`) |
| approvals | `/api/approvals/` | COMPLETE | Generic operational + HR approval workflows (`seed_approval_workflows`); desktop `/approvals` + mobile `/m/approvals` |
| discount_approvals | `/api/pricing-approvals/` | COMPLETE | Approved item-discount changes written back to SOFTECH (`replication.py` — the reference writeback channel) |
| procurement | `/api/procurement/` | COMPLETE | Procurement hub: history, supplier segmentation/performance, FOC, margins, optimization (`run_procurement_engine`) |
| product_experience | `/api/products/` | COMPLETE | Product content admin + item intelligence + catalog intelligence |
| whatsapp | `/api/whatsapp/` | COMPLETE | WhatsApp Cloud API: campaigns + inbox (underpins Omni) |
| pbx | `/api/pbx/` | COMPLETE | Issabel AMI bridge: extensions + live calls (`run_ami_bridge`, `sync_pbx_extensions`) — underpins Omni wallboard |
| hr | `/api/hr/` | COMPLETE (mobile) + fingerprint attendance Stage 1 BUILT (switch `HR_ATTENDANCE_ENABLED`, OFF) | Geofenced attendance (GPS clock in/out vs branch coords). Stage 1 adds `/api/hr/attendance/`: ZK punch collection by an office agent (`attendance_agent/`, read-only, stdlib), screen `/hr/attendance` (month, days, issues, employees, machines, admin access), access grants, health alerts. No lateness/penalties/salaries (Stages 2–3). Runbook `docs/deploy/2026-11-attendance-agent-go-live.md` |
| qa | `/api/qa/` | COMPLETE (mobile) | Branch QA inspections (templates + pass/fail/na + score) |
| erp | — | INTERNAL | SOFTECH connector helpers + ERP permission model (`/erp-permissions`) |
| dashboard | `/api/dashboard/` | PARTIAL | Home dashboard aggregations |
| enrichment | `/api/enrichment/` | PARTIAL | Product image enrichment |
| images | `/api/images/` | PARTIAL | Image storage + OCR |
| recommendations | `/api/recommendations/` | PARTIAL | Product recommendation engine |
| campaigns | `/api/campaigns/` | PARTIAL | Campaign management (WhatsApp send) |
| cheques | `/api/cheques/` | PARTIAL | Cheque planning |
| delivery | `/api/delivery/` | PARTIAL (backend complete) | Delivery orders + rider app + tracking |
| payments | `/api/payments/` | PARTIAL | Payment tracking + payment audit |
| tasks | `/api/tasks/` | PARTIAL | Operational tasks + schedules + dashboard |
| portal | `/api/portal/` | COMPLETE | External customer PWA (magic-link auth) |
| omni | `/api/omni/` | COMPLETE | Unified inbox / CEP (envelope over whatsapp/pbx/callcenter) |
| social | `/api/social/` | COMPLETE | Social channel webhooks (Messenger/IG/Telegram/TikTok) |
| transits | `/api/transits/` | COMPLETE | In-transit replenishment monitoring + picking/stocking export |
| replacement | `/api/replacement/` | PHASE 0 (read-only) | بدل الروشتة / client buy-back cases (doc 25): one case per virtual-supplier purchase (4469–4472, 3068, 4069), reconstructed from finance A/P + procurement.PurchaseLine + PurchaseHistory mirrors; append-only entitlement ledger = projection of the native A/P balance (invariant I-1); `reconstruct_replacement_cases`; UI `/replacement` + `/replacement/:id`. NO SOFTECH writes |
| lineage | — (used by replacement) | PHASE 0 | Shared `DocumentRef` (4-part native key) + `DocumentEdge` (pays/funded_by/returns/cancels; native/matched/manual; human decisions never overwritten) |
