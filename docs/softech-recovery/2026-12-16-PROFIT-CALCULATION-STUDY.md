# Profit calculation study — SOFTECH vs our system (before and after the audit fixes) vs the GL

Date: 2026-12-16. Branch: `claude/softech-audit-fixes`. Status: **study only**. No code, configuration or data was
changed. Every figure below comes from **read-only SELECTs on the local PostgreSQL mirror** (`elrezeiky_db`).
SOFTECH/Sybase was not contacted.

Question from the owner: *"Understand the difference and discrepancy fully: which figure is recommended, and which
is more accurate and reliable to the factual profits."*

---

## 0. The answer in one page

**Four ways of calculating "profit" exist today. They differ mainly in what they call cost (تكلفة المبيعات).**

| # | Method | Revenue (صافي المبيعات) | Cost of sales (تكلفة المبيعات) | Sep–Nov 2026 gross profit | Margin |
|---|---|---|---|---|---|
| 1 | **SOFTECH's own report** (sar641 «مجمل الربح») | 115 − 30, **VAT removed** | Σ qty × `newcostprice` (moving-average cost at the moment of sale) | **3,708,589** | **17.19 %** |
| 2 | **Our system before the fixes** (main, 570190d0) | 115 − 30, VAT removed in the wrong way | **net purchases** (supplier invoices 10 − supplier returns 120) | 3,937,947 | 18.22 % |
| 3 | **Our system after the fixes** (this branch) | identical to 1 | identical to 1 (`stktransm.docvalue2` via GLBranchCost) | = 1 (3,708,589) | = 1 |
| 4a | GL «الفروع» lines «مجمل الربح بسوفتيك (شامل الضريبة)», crew «الربحية» | 115 − 30 **including VAT** | same as 1 | 4,234,378 | 19.16 % |
| 4b | GL ledger «الختامية» (periodic) | cash/card/credit tenders, **VAT included** | opening stock + purchases − closing stock (SOFTECH stock-at-date) | **not measurable yet** (no SOFTECH-drafted month, no closing stock locally) | — |

**The core discrepancy.** Before the fixes, our "cost of sales" was *what we bought*, not *what we sold*. Purchases
are booked at HQ (store 100), while the branches are stocked by transfer (125 → 25), which carries no cost of sales.
So:

- **per branch** the old figures were wrong by an order of magnitude. Branch margins showed 68–82 % (real: 16–19 %),
  and HQ showed a **−8,726 %** margin (−12.5 M in three months);
- **per month** the company figure swung with buying, not selling. 2026 monthly margins ranged from **6.9 % to 32.8 %**,
  against a steady **16.9–18.2 %** on SOFTECH's basis. Single months were wrong by up to **±1.06 M EGP** (May 2026);
- **over Jan–Nov 2026** it understated gross profit by **1.93 M** (11.61 M vs 13.54 M), because the pharmacy bought
  2.22 M more than it sold at cost (stock build-up).

**Which is most accurate to factual profit?**

- **Most accurate and reliable figure available today: the post-fix SOFTECH basis (method 1 = 3).** It matches each
  sale with the cost of the units sold (accrual matching). It excludes VAT, which belongs to the tax authority. It is
  consistent per branch, per item and per month, and it reproduces SOFTECH's own profit report.
- **It is still a *trading* gross profit, not the full economic profit.** It leaves out stock that leaves without a
  sale:
  - coupon/expense issues (170) of **1.70 M in Jan–Nov** (≈ 155 k/month);
  - stock-count adjustments;
  - expired stock that is never written off (≥ **0.33 M** still on the books);
  - insurer withholding and supplier payment discounts.

  Taking the measurable items out gives an **"economic gross profit" of about 15.3–15.6 %** instead of 17.2–17.6 %
  (§4.6).
- **The GL periodic method (4b) is the right *statutory* figure at company level.** Once months are closed with real
  stock-at-date snapshots, it captures every stock loss automatically. But it is not available yet. It also needs sales
  VAT split out, and it is **not meaningful per branch** (§5.3).

**Recommendation in short** (details §6):

1. **Management** (per branch, per item, per month): the post-fix SOFTECH figure, with a monthly "loss bridge" under it.
2. **Reconciliation with SOFTECH**: the same figure. It is SOFTECH's own formula.
3. **Statutory/accounting**: the closed-month GL at company level. Each month, reconcile it to SOFTECH cost of sales
   through the same loss bridge.
4. **Never use the pre-fix purchases-based gross profit again.** That is every finance snapshot and BI month built
   before the backfill.

**Owner action before any number is trusted:** run the Task 4 backfill commands, in order (§6.4). On this machine
`GLBranchCost` is **empty** and every snapshot is still on the old basis («أساس قديم»).

---

## 1. Every place profit is computed in our system — before vs after

File:line references: "pre" = `git show 570190d0:<path>`; "post" = this worktree.

### 1.1 Finance snapshot engine (`FinancialSnapshot`) — feeds the finance dashboard, the P&L screen and BI

| | Before (570190d0) | After (this branch) |
|---|---|---|
| Net revenue | `total_sales_net − total_sales_returns` (pre `apps/finance/engine/sync_engine.py:453`). `total_sales_net` = Σ(`transprice_total − ISNULL(itemsalestax,0)`), which takes VAT off **once per line**, not per unit (pre `apps/finance/queries/sybase_finance.py:653-655`). Returns were subtracted **with VAT** (`:656-657`). | `total_sales_net − total_sales_returns_net` (post `sync_engine.py:481-485`). Both sides use `softech_net_ex_vat()` (post `sybase_finance.py:362-369`), which copies SOFTECH sar641 verbatim (§2.1). |
| Cost of sales | `cogs = net_purchases` (pre `sync_engine.py:452, 458`) = purchases 10 (minus unit tax) − supplier returns 120 (pre `sybase_finance.py:645-650`). | `cogs` = `GLBranchCost.net_cost` for the branch code. The company row is Σ of every code (post `sync_engine.py:390-407, 491-500`). `GLBranchCost` = Σ `stktransm.docvalue2`(115) − Σ `docvalue2`(30) (`apps/finance/gl/branch_cost.py:30-60`, `apps/finance/queries/sybase_gl.py:76-84`). |
| Gross profit | `net_revenue − cogs` (pre `:459`). | The same, but only when cost exists. Otherwise 0 and `is_complete=False` (post `:500-522`). |
| Old rows | — | `FinancialSnapshot.cost_basis` (post `apps/finance/models.py:567-583`): `softech` / `legacy` / `missing`. The serializers and views blank profit unless the basis is `softech`. |

### 1.2 BI Actuals (`apps/bi/actuals.py`)

- **Before**, `_snap_values` took `cost_of_sales = s.cogs`, i.e. net purchases (pre `actuals.py:168-170`).
  Locally, BI still stores exactly that: Sep/Oct/Nov 2026 `cost_of_sales` = 5,357,872 / 6,165,037 / 6,154,814 =
  the snapshot purchases figures (§4.1).
- **After**:
  - `cost_of_sales` comes from GLBranchCost (post `actuals.py:195-220, 248-255`). It falls back to the snapshot cogs
    only when the snapshot carries the `COGS_SOURCE` marker (`:187-192`).
  - A month without SOFTECH cost shows blank gross and net profit (`with_totals(cost_missing=True)`, `:55-66`;
    `cost_missing_months`, `:69-78`).
- **Both versions**: a month that is **closed in the GL** takes its figures from `statements.branch_pl` «after»
  (`actuals.py:165-185`). Those are VAT-inclusive tender sales and periodic cost. So **BI changes basis at the GL
  boundary** (§5.4).

### 1.3 GL statements (`apps/finance/gl/statements.py`)

- `_pl_from_signed`: `cost_of_sales = opening_stock + net_purchases − closing_stock` and `gross_profit = net_sales −
  cost_of_sales` (`:100-101`). This is the classic periodic method of finance's «الختامية» sheet. It was not changed
  by the audit.
- `_softech_lines` (Ruling P34): `softech_sales` (Σ `docvalue`) − `softech_cost` (Σ `docvalue2`) =
  `softech_gross_profit` (`:401-403`). This is **VAT-inclusive by ruling**.
  - **Before**, it was labelled «مجمل الربح بسوفتيك».
  - **After**, it is relabelled «مجمل الربح بسوفتيك (شامل الضريبة)» (`:50-52`) but **still includes VAT** (FRD-3).

### 1.4 Crew KPIs and call-centre profitability

- `apps/forecasting/kpi.py:25-28`: `_PROFIT_EXPR = line_total − quantity × cost_at_sale`. This is VAT-**inclusive**
  and line-level, from `PurchaseHistoryLine` (`cost_at_sale` = `stktrans.newcostprice`,
  `apps/sync/tasks.py:1796`).
- It is used for crew gross profit (`kpi.py:150-151`, `apps/crews/kpi.py:106`).
- Crew returns profit (`apps/crews/softech_returns.py:16-21, 30-31`) is the same, and VAT-inclusive on purpose.
- **Unchanged** by the fixes (owner decision pending, Task 4 report "FRD-3, crews").

### 1.5 Item / branch analytics and insights

- `apps/analytics/views.py:317-330` `_PROFIT` = `line_total − cost_at_sale × quantity` (VAT-inclusive). It is used in
  the older reports.
- `apps/analytics/margin.py:2-13, 55-68` (C19/P-35) is the "aligned" basis, used by `analytics/views.py:788-811,
  1140-1141` and `margin_views.py:42-59`:
  `revenue_ex_vat = line_total × 100 ÷ (100 + item's CURRENT sale_tax_pct)`. This is a **third VAT method**.
- `apps/insights/rules.py:725` `_PROFIT` is VAT-inclusive. It is used for loss-making-sale alerts.
- **All unchanged** by the fixes. They are right on cost (moving average at sale, same as SOFTECH) and differ only on
  VAT.

### 1.6 Not profit, but read by the same people
`get_ytd_summary` / `get_signed_period_totals` still compute `gross_profit = revenue − purchases`. The docstrings now
say so, and nothing uses them for cost (Task 4 report §FRD-1).

---

## 2. SOFTECH's native definitions (from the recovered source)

### 2.1 Revenue — «صافي المبيعات»

- **sar641, line-level variants** (`recovered/frontend/datawindow_sources_full.txt:305, 308, 311`, grouped by item
  shape / family / origin):
  `net_sales_value = Σ CASE doccode WHEN '115' THEN (CASE additionaldiscp WHEN 0 THEN transprice_total ELSE
  transprice_total − transqty × itemsalestax END) WHEN '30' THEN −(same) END`.
- **sar641, header-level variant** (`:302`): `net_sales_value = Σ ±(stktransm.docvalue − stktransm.docvalue3)`.
  `docvalue3` is the document's VAT.
- What the data says about these fields:
  - **`additionaldiscp` is the VAT rate of the line.** In Sep–Nov 2026, 131,479 sale lines have 0; 29,252 have 14;
    a few have 10, 13 or 25.
  - **`itemsalestax` is the VAT per unit.** The effective rate is 14.18 % of the net line value.
- **VAT treatment.** VAT is excluded from revenue on the 19 % of sales that are taxable. Medicines are exempt (0).
- **Discounts.** Customer / contract / pharmacy discounts are **already deducted inside `transprice_total`**:
  - On lines with `custdiscp > 0` in Sep–Nov: list value 16,725,527 against charged 14,721,319. That is 2.00 M of
    discount already netted.
  - Example: list 40.00, `custdiscp` 15 → `transprice_total` 34.00.
  - So every method below is net of line discounts.
  - The "change discount" (خصم فكة, paymenttype 60) is a tender, not a line discount. SOFTECH's revenue does not
    deduct it. The GL books it to 6022 (`apps/finance/gl/seed.py` rules `sales.change_discount`).
- **Returns (30)** reduce revenue at their own line value, which is VAT-stripped the same way.
- **Insurance.**
  - A 115 to an insured patient carries the full contracted value, already net of the contract discount
    (`custdiscp`). The patient share is paid at the till. The company share goes to credit (paymenttype 10 →
    receivable 1341).
  - SOFTECH revenue therefore includes the insurer's share at contract price.
  - Later insurer withholding, discount on payment and rejections are **not** deducted from revenue anywhere. They
    appear only on the settlement voucher (`cheqvaluediscount/tax/damgha/other`, DW:467 — FRD-8).
- **Reservations.** Revenue is on 115 only. 80 (stock back in), 180 (delivery) and 181 (cancel) carry no revenue
  (audit §5, RD-12).

### 2.2 Cost — «تكلفة المبيعات»

- **sar641**: `net_cost_value = Σ CASE doccode WHEN '115' THEN transqty × newcostprice WHEN '30' THEN −transqty ×
  newcostprice END` (DW `:305/308/311`). The header variant (`:302`) uses Σ ±`stktransm.docvalue2`.
- **`newcostprice` is stamped by `tr_stktrans` at INSERT** (`recovered/decrypted/trigger_tr_stktrans.sql`, line 1):
  - **Arrivals 10, 15, 25, 40** set a new **moving weighted average**:
    `newcost = round(((nowqty × nowcost) + transprice_total) / newqty, 4)`, or `transprice` when the old quantity was
    ≤ 0. It is written to `stkbal.nowcostprice` and onto the line.
  - **Every out movement** (115, 120, 125, 150, 160, 170, 180 …) is stamped with the **current** `nowcostprice`,
    i.e. the moving average at the moment of sale.
  - **Customer returns (30)** come back at the **current** average cost, not at the cost of the original sale. This
    is one source of the 1–5 % gap noted in RD-15.
  - Reserved stock: 30/80 with `s_doccode` starting '1', and 115/180 when reserved, take the inserted cost and do not
    update the average.
  - **Service items** (`items.itemtrans = '0'`) get `newcostprice = 0.0`. In Sep–Nov there were 4,515 such lines,
    31,349 EGP of sales (0.14 %), with no cost.
- **`tr_pos_negsales`** (`trigger_tr_pos_negsales.sql`): when a reservation is delivered (180) at a cost different
  from the original, it **rewrites** the 115 line's `newcostprice` and adjusts `stktransm.docvalue2` by
  `qty × (new − old)` (FRD-4). Cost can therefore change after the sale date.
- **`docvalue2` vs lines (RD-15).** The P33 sample (Giza, Aug 1–7) gives cost 270,010.03 header vs 270,021.66 lines,
  and returns 6,236.60 vs 6,210.88, i.e. within 0.4 % (`docs/architecture/35_FINANCE_GENERAL_LEDGER.md:396-397`).

### 2.3 Bonus / free goods, transfers, write-offs, adjustments

- **Free goods** arrive as zero-value purchase lines (doc 35 `:153` "FOC … zero-value").
  - The moving average absorbs them at 0, so **the bonus lowers the unit cost of every later sale**.
  - That is the economically correct treatment, and SOFTECH COGS already includes it.
  - Sep–Nov: 3,081 free units, worth ≈ 99 k at the following average cost.
  - The `bonusqty` column on 10 lines is **not** free quantity. It holds unrelated values (RD-14).
- **Transfers HQ → branch (125 out / 25 in)** are priced at the **sender's moving-average cost**:
  - Sep–Nov: 125 at transfer price 13,726,530 vs at sender cost 13,727,089, a difference of −559 (0.004 %).
  - **There is no inter-branch markup to eliminate (FRD-5 measured: ≈ 0).**
  - SOFTECH's `sp_mtob_profits01` (`recovered/db_procs/proc_sp_mtob_profits01.sql`) reports Σ qty×newcostprice vs
    Σ transprice_total on 125/25 for exactly this check.
- **Write-offs and adjustments** are *not* part of any SOFTECH profit report:
  - 160 هالك (damage/expiry): only 6 rows in the whole 2026 mirror, none in Sep–Nov. **Expiry losses are not being
    written off through 160.**
  - 150 عجز جرد / 50 فائض جرد (stock-count deficit/surplus): net −35,886 (a net surplus) in Jan–Nov.
  - 170 صرف أصناف مصروفات (expense issues, mostly points coupons issued to customers; `apps/vouchers/coupon_lifecycle.py:1-14`).
  - 120 supplier returns leave at average cost, while the supplier is credited at the line price.

  SOFTECH carries these only in stock value (`stkbal`, `storebal_date`).
- **`sp_mtob_profits*` sums 125 and 25 both positive.** It is not a model to copy (FRD-19).

### 2.4 Timing
SOFTECH's day reports group by `intervaldocdate`, which moves after-midnight sales to the previous business day. We
group by `docdate` (FRD-18). Month totals differ only on the last night of a month.

---

## 3. Side-by-side: every component, per method

Direction is measured against SOFTECH's own sar641 figure. "+" means the method shows **more profit** than SOFTECH.
Sizes are Sep–Nov 2026 unless marked otherwise.

| Component | SOFTECH sar641 (1) | Ours pre-fix (2) | Ours post-fix (3) | GL «softech» lines / crews (4a) | GL ledger periodic (4b) | Analytics margin.py |
|---|---|---|---|---|---|---|
| **Revenue base** | 115 − 30 `transprice_total` | same | same | `docvalue` 115 − 30 (≈ same) | tenders: cash + card + credit, VAT-incl (`sales.py`, `seed.py:54-82`) | PurchaseHistoryLine `line_total` |
| **VAT** | out: qty × unit tax where rate ≠ 0 | out once per line (unit tax), returns left VAT-incl. **+25.6 k** revenue (0.12 %); the sale-side VAT was understated by 47 k and the returns side compensated | = SOFTECH | **in**: **+525.8 k** (2.38 % of sales, ≈ +2 margin points) | **in** ("sales VAT not posted", doc 35 `:501`): ≈ +525.8 k | out, by the item's **current** rate; ≈ SOFTECH ± rate changes |
| **Line discounts** | netted in `transprice_total` | same | same | same | same (tenders are after discount); change discount → 6022 | same |
| **Returns (30)** | − at line value, VAT-stripped | − VAT-incl | = SOFTECH | − VAT-incl | − in tenders (refund) | − |
| **Cost of sales** | Σ qty × `newcostprice` (moving average at sale) | **net purchases 10 − 120**: −1.06 M … +0.59 M per month; per branch wrong by up to 12.5 M | `docvalue2` (= Σ lines within 0.4 %) | = SOFTECH | opening + purchases − closing stock | `cost_at_sale` × qty (= SOFTECH) |
| **Return cost** | at current average, not the original sale cost | n/a (no return cost) | = SOFTECH | = SOFTECH | in stock movement | = SOFTECH |
| **Bonus/free goods** | lowers the moving average | lowers purchases in the month received | = SOFTECH | = SOFTECH | lowers purchases; closing stock valued at the lowered average | = SOFTECH |
| **Transfers 125/25** | at cost, no markup (measured) | ignored, which is the root of the per-branch error | n/a | n/a | not posted, so per-branch GL cost is meaningless | n/a |
| **170 coupon/expense issues** | **not included**: 417 k (Jan–Nov 1.70 M) | included implicitly (bought) | **not included** | not included | **included** (stock gone) unless finance reclassifies | not included |
| **Stock count 150 − 50** | not included: −4.9 k (Jan–Nov −35.9 k, a net gain) | included implicitly | not included | not included | included | not included |
| **Expiry (160 / expired stock on hand)** | not included; ≥ 328.5 k expired still on books | included only when the replacement is bought | not included | not included | **not included while expired stock stays in `storebal_date`**, which includes quarantine stores (doc 35 `:575-580`) | not included |
| **Supplier-return price difference (120)** | not included: +2.3 k gain (Jan–Nov +73.4 k) | included | not included | not included | included | not included |
| **Insurer withholding / rejections** | not included | not included | not included | not included | only if FRD-8 deduction rules are seeded (none yet) | not included |
| **Supplier payment discounts** | not included | not included | not included | not included | same, FRD-8 | not included |
| **Input VAT on purchases** | cost is ex-VAT (VAT in `docvalue3`, P32) | ex-VAT (and the unit tax taken again) | ex-VAT | ex-VAT | HQ 5104 ex-VAT (P32); branch cash purchases 5100 at the paid amount | ex-VAT |
| **Late cost rewrites (FRD-4)** | live | one-time snapshot | re-read for 3 months nightly | as of the last `gl_sync_branch_cost` | n/a | as of the last line sync |

---

## 4. Measured on real data (local PostgreSQL mirror, read-only)

### 4.0 What the local database holds

- `stock_audit_stockledgerline` is a line-level mirror of SOFTECH `stktrans`, with `newcostprice`,
  `transprice_total`, `itemsalestax` and `additionaldiscp`. It covers 16-12-2025 → 16-12-2026, all doccodes and all
  branches. **It is the basis of every "SOFTECH" figure below.**
  - It agrees with the finance snapshots to within 0.12 %. The largest gap is branch 160, Oct: 2,986,027 mirror vs
    2,989,554 snapshot; the mirror was synced 05-11, before late edits.
- `finance_financialsnapshot` holds 2020-01 → 2026-12, **all on the pre-fix basis**: no `stktransm.docvalue2` marker.
  The fix has not been run here.
- `finance_glbranchcost` is **empty (0 rows)**.
- The GL holds only the 1-1-2026 opening entry (opening stock 8,739,116.86 on 5301) and manual-import drafts. There
  are **no closed months and no closing-stock snapshots**, so GL periodic profit (4b) **cannot be computed locally**.
  §5.3 explains what would quantify it.
- `bi_actualmonth` 2026 equals the snapshots, so it is pre-fix purchases cost.

### 4.1 Company, Sep–Nov 2026 (the three most recent full months)

| | Sep | Oct | Nov | **Sep–Nov** |
|---|---|---|---|---|
| Sales 115 − 30, VAT-incl | 7,325,472 | 7,673,094 | 7,096,860 | **22,095,426** |
| Revenue, pre-fix basis (recomputed) | 7,156,757 | 7,503,651 | 6,934,870 | 21,595,278 |
| Revenue, pre-fix **as stored** (snapshot) | 7,156,864 | 7,511,251 | 6,947,556 | 21,615,670 |
| Revenue, **SOFTECH sar641** (= post-fix) | 7,146,734 | 7,496,909 | 6,925,994 | **21,569,637** |
| VAT (incl − sar641) | 178,738 | 176,185 | 170,867 | 525,789 |
| Cost: pre-fix stored (net purchases) | 5,357,872 | 6,165,037 | 6,154,814 | 17,677,723 |
| Cost: **SOFTECH** Σ qty × newcostprice | 5,939,018 | 6,199,299 | 5,722,731 | **17,861,048** |
| **GP pre-fix (as shown today)** | 1,798,992 (25.1 %) | 1,346,214 (17.9 %) | 792,742 (11.4 %) | 3,937,947 (18.2 %) |
| **GP SOFTECH / post-fix** | 1,207,716 (16.9 %) | 1,297,610 (17.3 %) | 1,203,263 (17.4 %) | **3,708,589 (17.2 %)** |
| GP VAT-incl (GL P34 lines, crews) | 1,386,454 (18.9 %) | 1,473,795 (19.2 %) | 1,374,130 (19.4 %) | 4,234,378 (19.2 %) |
| Pre-fix error vs SOFTECH | **+591,276** | +48,604 | **−410,521** | +229,358 |

### 4.2 Per branch, Sep–Nov 2026 — where the old method failed hardest

| Branch | Pre-fix revenue | Pre-fix cost (purchases) | **Pre-fix GP (margin)** | Post-fix revenue | Post-fix cost (SOFTECH) | **Post-fix GP (margin)** | Stock received by transfer (25) |
|---|---|---|---|---|---|---|---|
| 100 HQ | 143,418 | 12,657,571 | **−12,514,153 (−8,725.6 %)** | 142,088 | 132,716 | 9,371 (6.6 %) | 285,135 (sent 12,856,675) |
| 130 | 1,863,124 | 386,563 | 1,476,561 (79.3 %) | 1,872,088 | 1,541,869 | 330,219 (17.6 %) | 1,405,319 |
| 140 | 3,538,994 | 705,172 | 2,833,822 (80.1 %) | 3,539,373 | 2,918,327 | 621,047 (17.5 %) | 2,209,567 |
| 150 | 3,708,809 | 1,195,577 | 2,513,232 (67.8 %) | 3,716,401 | 3,013,720 | 702,681 (18.9 %) | 2,037,802 |
| 160 | 8,217,922 | 1,995,969 | 6,221,953 (75.7 %) | 8,163,141 | 6,793,168 | 1,369,974 (16.8 %) | 4,842,383 |
| 170 | 4,143,402 | 736,871 | 3,406,532 (82.2 %) | 4,136,545 | 3,461,248 | 675,297 (16.3 %) | 2,870,658 |
| **Total** | 21,615,670 | 17,677,723 | 3,937,947 | 21,569,637 | 17,861,048 | **3,708,589** | |

The branches' "purchases" are only small local cash buys. Most of their stock arrives by transfer, which the old
formula ignored. HQ carried the whole company's buying against almost no sales.

### 4.3 2026 month by month (company) — volatility of the old method

| Month | Pre-fix GP | Pre-fix margin | **SOFTECH GP** | **SOFTECH margin** | Pre-fix error |
|---|---|---|---|---|---|
| Jan | 633,443 | 9.8 % | 1,171,753 | 18.1 % | −538,310 |
| Feb | 456,307 | 7.3 % | 1,082,671 | 17.3 % | −626,364 |
| Mar | 1,354,964 | 19.9 % | 1,243,363 | 18.2 % | +111,601 |
| Apr | 546,259 | 7.8 % | 1,234,289 | 17.5 % | −688,030 |
| May | 2,308,919 | 32.8 % | 1,247,969 | 17.7 % | **+1,060,950** |
| Jun | 1,322,315 | 18.7 % | 1,293,682 | 18.2 % | +28,633 |
| Jul | 536,019 | 7.5 % | 1,247,724 | 17.5 % | −711,705 |
| Aug | 509,673 | 6.9 % | 1,309,108 | 17.8 % | −799,435 |
| Sep | 1,798,992 | 25.1 % | 1,207,716 | 16.9 % | +591,276 |
| Oct | 1,346,214 | 17.9 % | 1,297,610 | 17.3 % | +48,604 |
| Nov | 792,742 | 11.4 % | 1,203,263 | 17.4 % | −410,521 |
| **Jan–Nov** | **11,605,847** | **15.1 %** | **13,539,149** | **17.6 %** | **−1,933,302** |

Jan–Nov net purchases (ex-VAT line value, 10 − 120) were 65,489,481. Cost of goods sold was 63,266,776. The 2.22 M
difference is stock bought and not yet sold. The old method charged it to profit.

### 4.4 VAT — size of the basis difference
- Taxable sale lines are 18.3 % of lines and 19.0 % of value. VAT is 2.38 % of VAT-inclusive sales.
- **VAT-inclusive "profit" overstates gross profit by ≈ 0.53 M per quarter, about 2 margin points.** This is
  method 4a: the GL «مجمل الربح بسوفتيك (شامل الضريبة)» and the crew «الربحية».
- The pre-fix per-line VAT error was small: +25.6 k revenue in the quarter (0.12 %).

### 4.5 Items that no current method puts into profit (Jan–Nov 2026, at moving-average cost)

| Item | Jan–Nov | Monthly avg | Note |
|---|---|---|---|
| 170 expense / points-coupon issues (net of 70) | **1,703,737** | ≈ 155 k | Almost all at HQ, in round values (146,400; 147,600; 123,200 …). These are loyalty coupons given to customers: a selling cost. |
| 150 count deficit − 50 count surplus | −35,886 | ≈ −3 k | A small net *gain*. |
| 160 write-off (هالك) | 0 | 0 | Not used, so expiry losses are not booked at all. |
| 120 supplier returns: cost out vs credit | −73,398 | ≈ −7 k | A small gain: credits above average cost. |
| **Expired batches still on the books** (as of 16-12-2026) | **≥ 328,511** | — | 268,497 in quarantine stores and 60,014 in sellable stores. Valued at the last moving-average cost and capped at each store-item's book quantity. Store-items without movement since 16-12-2025 are not counted, so this is a floor. The raw `stkbalexpiry` sum (5.8 M) is **not** usable because of signed and placeholder rows (RD-5). |
| Insurer withholding / rejections | not measurable | — | `insurance_insurancededuction` and `insurance_insurancepayment` are empty. Settlement deductions are not mirrored (FRD-8). |
| Supplier payment discounts (خصم مكتسب) | not measurable | — | `cheqvaluediscount` etc. are not mirrored. FRD-8 reads them only on GL vouchers. |
| Change discount (خصم فكة, pt 60) | not measurable here | — | `branchesales` is not mirrored locally. The GL posts it to 6022. |

### 4.6 An "economic gross profit" bridge (what the business really kept from trading)

| | Sep–Nov | Jan–Nov |
|---|---|---|
| SOFTECH / post-fix gross profit | 3,708,589 (17.19 %) | 13,539,149 (17.63 %) |
| − 170 coupon / expense issues | −417,365 | −1,703,737 |
| + count surplus net (50 − 150) | +4,896 | +35,886 |
| + supplier-return credit over cost | +2,271 | +73,398 |
| **= Economic gross profit (measurable part)** | **3,298,391 (15.29 %)** | **11,944,696 (15.55 %)** |
| Still to deduct when known | expired stock (≥ 0.33 M one-off), insurer withholding, + supplier discounts | same |

The pre-fix Jan–Nov figure (11.61 M) lands close to this line **by coincidence**. It counts stock build-up as cost,
not losses. It was 1.06 M too high in May and 0.80 M too low in August.

### 4.7 A data-quality issue found during the study (affects line-based reports)
In **October 2026**, `customers_purchasehistoryline` holds **duplicated lines on 5,269 documents**:
- line value 10,487,887 vs header total 8,416,664, i.e. **+2,071,224 (+24.6 %)**;
- every other 2026 month matches to the piastre.

Every report built on `PurchaseHistoryLine` overstates October sales and profit. That covers item/branch analytics,
`margin.py`, crew KPIs and insights. The cause looks like a re-sync that did not delete before insert. A clean re-sync
of October is needed (§6.3).

**Root cause and fix (2026-12-16, same branch).**
- **Cause:** every document dated **1–7 Oct 2026** has exactly twice its lines; no other day is affected. Sync
  runs 5111 and 5112 started in the same second (00:31:17 on 9 Oct). Both were the 7-day sales catch-up, both
  read 6,274 invoices, and they came from two scheduler processes (before the one-scheduler lock of 5 Nov).
  Each run deleted the week's lines and then inserted them, so the lines were inserted twice.
- **Fix:** `sync_sales` now writes each batch (header upsert + line replace) in one transaction under
  `SALES_LINES_LOCK_KEY` (`apps/sync/tasks.py::_write_sales_batch`). A second writer waits, then replaces the
  first writer's lines instead of adding to them. This also covers the fast lane against the catch-up and manual
  backfills.
- **Check and repair:** `python manage.py sales_lines_check --start 2026-10 --end 2026-10 --repair` (dry run)
  plans removing 13,844 second-copy lines from 5,272 documents, worth 2,071,223.81, which matches the +2.07 M.
  The plan has 0 unprovable documents. Add `--apply` to remove them; the removal is one transaction plus one
  AuditLog row. Run it monthly without `--repair` as a check.

---

## 5. Which is accurate to factual (economic) profit, and why

### 5.1 Accrual matching beats purchases
Profit for a period = what was sold − **what those goods cost**.
- Purchases measure buying. They differ from cost of goods sold by the change in stock: +2.22 M in 2026 so far.
- Purchases land where the invoice is booked (HQ), not where the goods are sold.

The pre-fix method is therefore **not an approximation of profit at all** per branch or per month. It only converges
over long periods, and only if stock is flat.

### 5.2 Moving-average cost at sale is the right cost basis
- SOFTECH's `newcostprice` is a perpetual weighted average stamped at each sale (§2.2). Free goods lower it, and
  transfers carry it at cost with no markup.
- That is an accepted inventory cost method (weighted average, as allowed by IAS 2 / EAS 2), and it is what SOFTECH
  itself reports.
- Its weaknesses are small:
  - a return re-enters at the current average;
  - service lines have zero cost;
  - a delivered reservation may be re-costed later (FRD-4);
  - `docvalue2` vs lines (≤ 0.4 %).

### 5.3 The GL periodic method is the most complete — at company level, once it exists
- `cost_of_sales = opening + purchases − closing` (`statements.py:100`) captures **every** way stock leaves: sales,
  coupons, count deficits, write-offs and theft. The condition is that closing stock is real, i.e. SOFTECH's
  `storebal_date` at month-end (doc 35 `:573`).
- It is the statutory figure. But today:
  1. **No month is SOFTECH-drafted and closed locally**, so it cannot be measured here. To quantify it, draft 2026
     sales/purchases and close a month with a `storebal_date` snapshot. Then
     `GL cost of sales − SOFTECH cost of sales = 170 + (150−50) + 160 + 120 diff + timing` (§4.6). That identity is
     the reconciliation finance should sign each month.
  2. **Sales VAT is not split out** (doc 35 `:501`). GL revenue and gross profit are VAT-inclusive, ≈ +2.4 % of
     sales.
  3. **Closing stock includes quarantine and expired stock at full cost** (doc 35 `:575-580`). Unless finance
     provisions it, the GL also misses expiry losses (≥ 0.33 M).
  4. **Per-branch GL gross profit is not meaningful**:
     - HQ books the purchases (`purchases.hq`, `seed.py:83-87`);
     - transfers are not posted;
     - closing stock is booked per branch (Dr 1390 / Cr 5302);
     - the 2026 opening stock carries no branch (doc 35, closing-stock note).

     This is the same structural flaw as the pre-fix snapshot. P34 added the SOFTECH lines to the «الفروع» tab for
     this reason.

### 5.4 VAT treatment
- VAT on sales is a liability to the tax authority (2362), not income, so revenue must be VAT-exclusive.
- SOFTECH's sar641 and the post-fix figures are. The GL «softech» lines, crews and the GL ledger are not.
- Input VAT on purchases is treated as recoverable everywhere: cost is ex-VAT, with VAT on 2363 (P32).
  - Most sales are VAT-exempt medicines. Some input VAT may therefore be non-recoverable, which would be a real cost
    no method includes.
  - This is a question for the accountant (finance's 2363 is already 0.52 M above SOFTECH, doc 35 `:501`).
- **BI mixes bases at the GL boundary.** A GL-closed month uses VAT-inclusive tender sales and periodic cost. A
  SOFTECH month uses VAT-exclusive sar641 and docvalue2 (`apps/bi/actuals.py:165-185` vs `:223-255`). When the first
  2026 month closes, BI's margin will jump by about 2 points (VAT) ± the loss bridge, with no real change in the
  business.

### 5.5 What NONE of the methods capture, and how to close each gap

| Gap | Size (measured) | How to close |
|---|---|---|
| Expired stock never written off (160 unused) | ≥ 328.5 k on books now | Book expiries as 160 in SOFTECH (or 120 to the supplier when accepted). Show quarantine-expired value as a provision line under gross profit. GL: exclude/provision at close. |
| Coupon / expense issues (170) | 1.70 M Jan–Nov | Report as a selling cost under gross profit, from the ledger mirror, monthly. |
| Insurer withholding / rejections | not mirrored | FRD-8: finance chooses the accounts and seeds `customer_collections.deductions` rules. Then report withholding % per insurer. |
| Supplier payment discounts / rebates | not mirrored | FRD-8 supplier side: a "discount earned" rule (reduces cost). Off-invoice rebates must be booked by finance. |
| Shrinkage / theft | only through 150 counts | Regular stock counts posted as 150/50. GL periodic then captures it. |
| Non-recoverable input VAT | unknown | Accountant ruling. If partial, add the non-recoverable share to cost. |
| After-midnight day shift (FRD-18) | day-level only | Note only. |

---

## 6. Recommendation

### 6.1 Which figure for which purpose

| Purpose | Use | Why |
|---|---|---|
| **Management decisions**: branch ranking, item/supplier margins, offers, staffing, monthly trend | **Post-fix SOFTECH basis**: VAT-exclusive revenue − Σ qty × moving-average cost (finance P&L «تكلفة المبيعات (سوفتيك)», BI Actuals after the backfill). Add a monthly **loss bridge**: 170, 150/50, 160/expired, 120 difference → **economic gross profit**. | Accrual-matched, stable (16.9–18.2 % per month), correct per branch, identical to SOFTECH's own report, available daily. |
| **Reconciliation with SOFTECH** | The same figure, against SOFTECH's sar641 screen for the same month and branch (tolerance ≈ 0.5 %, RD-15). Day-level compares: allow for `intervaldocdate`. | It is SOFTECH's formula character for character (`softech_net_ex_vat`, DW `:305`). |
| **Statutory / accounting / tax** | **GL «الختامية» at company level, closed months only**, with closing stock from `storebal_date`. Each month, reconcile GL cost of sales to SOFTECH cost of sales through the loss bridge. | The only method that captures all stock losses. Branch figures come from the SOFTECH lines, not the ledger. |
| **Never** | The pre-fix purchases-based gross profit: every `legacy` snapshot and every BI month built before the backfill. Also `get_ytd_summary` / `get_signed_period_totals` gross profit. | Wrong per branch (sign-level), wrong per month (±1 M). |

### 6.2 Labels the owner should read correctly today
- «مجمل الربح بسوفتيك (شامل الضريبة)» (GL «الفروع») and crew «الربحية» are **about 2 points higher** than real
  gross margin because they include VAT.
- Item analytics "ex-VAT" margins use today's VAT rate, not the rate at the time of sale. They are close, but not
  identical to SOFTECH.

### 6.3 Further fixes proposed (each needs owner approval; none touches SOFTECH writes)

| # | Fix | Where | Note |
|---|---|---|---|
| F1 | GL P34 lines: use SOFTECH's header sar641 `docvalue − docvalue3` for sales, so «مجمل الربح بسوفتيك» becomes VAT-exclusive like SOFTECH's own report. | `gl/sybase_gl.sql_branch_cost` + `GLBranchCost` (new `vat` column = migration) | Reverses Ruling P34's VAT choice, so it needs an owner ruling. The read is already SELECT-only. |
| F2 | `analytics/margin.py`: take the VAT rate from the line's own `disc_additional_pct` (= SOFTECH `additionaldiscp`, the rate at sale time, already mirrored on `PurchaseHistoryLine`) instead of the item's current rate. | `apps/analytics/margin.py:55-68` | No schema change. Aligns item reports with sar641. **Measured 2026-12-18:** at most 0.02 % of a 2026 month's revenue; not built. |
| F3 | Re-sync October 2026 purchase-history lines with delete-before-insert; add a guard check Σ lines = header total per month. | `apps/sync` purchase history | +2.07 M duplicated line value (§4.7). |
| F4 | Monthly "loss bridge" report (170, 150/50, 160, 120 difference, expired-in-quarantine value) from `stock_audit_stockledgerline` and `batches_stockexpirybalance`. Show it under gross profit on the finance P&L and BI. | new read-only report | Turns the SOFTECH figure into economic gross profit. **Built 2026-12-18:** `apps/finance/loss_bridge.py`, stored per month in `StockLossMonth`; GL-closed months are not deducted (their cost already contains the losses). |
| F5 | BI: mark GL-closed months' basis (VAT-incl, periodic) or align them (subtract sales VAT; use SOFTECH branch cost per branch, GL only for the company total). | `apps/bi/actuals.py:165-185` | Prevents a false 2-point jump when 2026 months close. |
| F6 | Crew «الربحية»: switch both sides to VAT-exclusive (sar641 CASE) together. | `forecasting/kpi.py:25`, `crews/softech_returns.py` | Owner decision already listed (Task 4, FRD-3 crews). |
| F7 | FRD-8 deduction accounts (insurer withholding, supplier discounts); FRD-13 `sacctrans` check; RD-15 docvalue2-vs-lines check on one month. | finance rules / SOFTECH read | Closes the remaining unmeasured gaps. |
| F8 | Accountant ruling: is input VAT fully recoverable given mostly exempt sales? | finance | It may add a cost line. |

### 6.4 Owner actions required before the post-fix numbers are trustworthy
From the Task 4 report ("Commands the owner must run"). All of them are SOFTECH **SELECT-only**. Run them in this
order:

1. `python manage.py gl_sync_branch_cost --from 2020-01-01 --to 2026-12-31`. This fills `GLBranchCost`, which is
   **empty locally today**.
2. Per year: `python manage.py sync_finance --year YYYY --full-year --skip-journal --skip-inventory`. Then, for recent
   months, `python manage.py sync_finance --months 3`. This re-writes the snapshots with SOFTECH cost and
   VAT-exclusive revenue. Every local snapshot is `legacy` today.
3. `python manage.py bi_rebuild --from 2020-01 --to 2026-12`. Use this, not `bi_backfill`, which skips months already
   marked done.
4. `python manage.py sync_ap_reconciliation` (A/P direction; not profit-related, but part of the same batch).

After step 3, check the following:
- The finance dashboard no longer lists months under «أساس قديم».
- BI shows no «بلا تكلفة» months.
- Sep–Nov 2026 company gross profit reads ≈ 3.71 M (17.2 %) and branch margins 16–19 %.

If not, compare with §4.1–4.2 of this study.

---

## Appendix A — Evidence index (file:line)

**Our code, pre-fix (`git show 570190d0:…`)**
- `apps/finance/engine/sync_engine.py:438-480`: `_upsert_snapshot`; `:452` net_purchases; `:453` net_sales (returns
  VAT-incl); `:458` `cogs = net_purchases`; `:459` gross_profit.
- `apps/finance/queries/sybase_finance.py:49-53`: the documented "gross_profit = net_revenue − net_purchases" pattern;
  `:606-711` `get_monthly_branch_snapshot`; `:645-659` purchases/sales/returns legs; `:653-655` VAT taken off once per
  line; `:540` sales net revenue.
- `apps/bi/actuals.py:168-170`: `_snap_values` cost_of_sales = snapshot cogs.

**Our code, post-fix (this worktree)**
- `apps/finance/queries/sybase_finance.py:362-369`: `softech_net_ex_vat`; `:550-551, 596, 663-684, 845-852, 1121`
  are its uses.
- `apps/finance/engine/sync_engine.py:71-73` (COGS_SOURCE), `:390-407` (`_branch_cost`), `:481-485` (VAT-ex returns),
  `:491-500` (cogs from GLBranchCost), `:521-522` (marker, is_complete).
- `apps/finance/models.py:474` (`SNAPSHOT_COGS_SOURCE`), `:567-583` (`cost_basis`, `complete`).
- `apps/finance/gl/branch_cost.py:1-60`; `apps/finance/queries/sybase_gl.py:76-84` (`sql_branch_cost`).
- `apps/finance/gl/statements.py:50-52` (labels), `:100-101` (periodic cost of sales), `:265-357` (`branch_pl`),
  `:401-403` (SOFTECH lines).
- `apps/bi/actuals.py:35` (GL_FROM_YEAR), `:55-78` (cost-missing), `:165-185` (GL months), `:187-220` (cost sources),
  `:223-255` (`_softech_values`).
- `apps/finance/gl/seed.py:54-82` (sales rules from tenders, VAT-incl), `:83-87` (`purchases.hq` 5104 net + 2363 VAT).
- `apps/finance/gl/sources/sales.py:1-9` (FRD-18, FRD-17 notes).
- `apps/forecasting/kpi.py:25-28, 150-151`; `apps/crews/kpi.py:106`; `apps/crews/softech_returns.py:16-21, 30-31`.
- `apps/analytics/views.py:317-330, 788-811, 1140-1141`; `apps/analytics/margin.py:2-13, 55-68`;
  `apps/analytics/margin_views.py:42-59`; `apps/insights/rules.py:725`.
- `apps/sync/tasks.py:1796` (`cost_at_sale` = `stktrans.newcostprice`).

**Design / audit / reviews**
- `docs/softech-recovery/2026-12-16-SOFTECH-LOGIC-AUDIT.md`: §1 FRD-1; §3.1 RD-15; §3.2 FRD-2, -3, -4, -5, -13, -18,
  -19/20/21; §5 "newcostprice as cost-at-sale (matches SOFTECH COGS)".
- `docs/architecture/35_FINANCE_GENERAL_LEDGER.md:153` (FOC), `:363-412` (P32–P34), `:495-503` (open questions incl.
  "sales VAT not posted"), `:573-585` (closing stock).
- `.superpowers/sdd/2026-12-16-softech-audit-fix-batches/task-4-report.md` (changes, owner commands, open decisions),
  `task-4-review.md` (I1–I3, M1–M9, the open "basis of GL-closed months" question), `task-4-rereview-1.md` (all
  addressed).

**Recovered SOFTECH** (`…/Softech-Copycat/recovered/`)
- `frontend/datawindow_sources_full.txt:302` (sar641 header: `docvalue − docvalue3`, `docvalue2`); `:305, :308, :311`
  (sar641 line-level CASE on `additionaldiscp`, `transqty × newcostprice`); `:215` (sap240 `vitemcostprice_tax`).
- `decrypted/trigger_tr_stktrans.sql` (single line):
  - `itemtrans='0'` → `newcostprice=0.0`;
  - moving average for 10/15/25/40;
  - other INs and all OUTs at `nowcostprice`;
  - reserve exceptions;
  - 30 updates `docvaluereturn` of the original 115.
- `decrypted/trigger_tr_pos_negsales.sql`: on 180, rewrites `stktrans.newcostprice` and
  `stktransm.docvalue2 += qty × (new − old)`.
- `db_procs/proc_sp_mtob_profits01.sql`: HQ→branch transfer "profit" = Σ transprice_total vs Σ qty × newcostprice on
  125/25.

## Appendix B — Queries used (PostgreSQL, read-only session, `default_transaction_read_only=on`)

All from `stock_audit_stockledgerline` (`l`) unless noted. Date windows are `docdate >= '2026-09-01' AND docdate <
'2026-12-01'` (or `'2026-01-01'` for Jan–Nov).

```sql
-- Revenue / cost per method (company per month; per branch with GROUP BY branchcode)
SELECT to_char(docdate,'YYYY-MM') m,
  SUM(CASE WHEN doccode='115' THEN transprice_total WHEN doccode='30' THEN -transprice_total ELSE 0 END)            rev_incl,
  SUM(CASE WHEN doccode='115' THEN transprice_total-itemsalestax WHEN doccode='30' THEN -transprice_total ELSE 0 END) rev_prefix,
  SUM(CASE WHEN doccode='115' THEN (CASE WHEN additionaldiscp=0 THEN transprice_total ELSE transprice_total-transqty*itemsalestax END)
           WHEN doccode='30'  THEN -(CASE WHEN additionaldiscp=0 THEN transprice_total ELSE transprice_total-transqty*itemsalestax END)
           ELSE 0 END)                                                                                           rev_sar641,
  SUM(CASE WHEN doccode='115' THEN transqty*newcostprice WHEN doccode='30' THEN -transqty*newcostprice ELSE 0 END)  cogs_softech,
  SUM(CASE WHEN doccode='10' THEN transprice_total WHEN doccode='120' THEN -transprice_total ELSE 0 END)            net_purchases,
  SUM(CASE WHEN doccode='170' THEN transqty*newcostprice WHEN doccode='70' THEN -transqty*newcostprice ELSE 0 END)  expense_issues,
  SUM(CASE WHEN doccode='150' THEN transqty*newcostprice WHEN doccode='50' THEN -transqty*newcostprice ELSE 0 END)  count_net,
  SUM(CASE WHEN doccode='160' THEN transqty*newcostprice ELSE 0 END)                                               writeoff,
  SUM(CASE WHEN doccode='120' THEN transqty*newcostprice - transprice_total ELSE 0 END)                            ret120_diff
FROM stock_audit_stockledgerline WHERE <window> GROUP BY 1;

-- Pre-fix stored figures
SELECT p.year, p.month, b.softech_branch_id, s.net_revenue, s.cogs, s.gross_profit, s.data_sources
FROM finance_financialsnapshot s JOIN finance_financialperiod p ON p.id=s.period_id
LEFT JOIN branches_branch b ON b.id=s.branch_id WHERE p.year=2026;

-- Transfer markup (FRD-5)
SELECT doccode, SUM(transqty*newcostprice) at_cost, SUM(transprice_total) at_price
FROM stock_audit_stockledgerline WHERE <window> AND doccode IN ('125','25','20') GROUP BY 1;

-- VAT flag meaning
SELECT additionaldiscp, COUNT(*) FROM stock_audit_stockledgerline WHERE doccode='115' AND <window> GROUP BY 1;

-- Discounts already inside transprice_total
SELECT (custdiscp>0), SUM(transprice_total), SUM(transqty*itemsaleprice) FROM stock_audit_stockledgerline
WHERE doccode='115' AND <window> GROUP BY 1;

-- Expired stock still on books (floor): batches past expiry, capped at the store-item's last ledger newqty,
-- valued at its last newcostprice
WITH lastrow AS (SELECT DISTINCT ON (storecode,itemcode) storecode,itemcode,newcostprice,newqty
                 FROM stock_audit_stockledgerline ORDER BY storecode,itemcode,docdate DESC,trans_time DESC),
     ex AS (SELECT store_code,item_code,bool_or(is_quarantine) q,SUM(qty) qty FROM batches_stockexpirybalance
            WHERE qty>0 AND expiry_date>'2000-01-01' AND expiry_date<'2026-12-16' GROUP BY 1,2)
SELECT ex.q, SUM(LEAST(ex.qty,GREATEST(lr.newqty,0))*lr.newcostprice)
FROM ex JOIN lastrow lr ON lr.storecode=ex.store_code AND lr.itemcode=ex.item_code GROUP BY ROLLUP(ex.q);

-- Duplicated purchase-history lines (§4.7)
WITH h AS (SELECT p.id, to_char(p.invoice_date,'YYYY-MM') m, p.total_amount ta,
                  (SELECT COALESCE(SUM(line_total),0) FROM customers_purchasehistoryline l WHERE l.purchase_id=p.id) lt
           FROM customers_purchasehistory p WHERE p.invoice_date>='2026-01-01' AND p.invoice_date<'2026-12-01')
SELECT m, SUM(ta), SUM(lt), SUM(lt)-SUM(ta) FROM h GROUP BY 1;

-- Coverage checks: finance_glbranchcost (0 rows), finance_ledgerentry by source_type/status,
-- finance_closingstocksnapshot (0 rows), bi_actualmonth 2026 net_sales / cost_of_sales.
```

Limits of the measurement:
- The ledger mirror is not `stktransm`. The `docvalue2` and `docvalue3` header figures were not read, so the header
  variant of sar641 and RD-15 are taken from the P33 sample, not re-measured.
- The mirror can lag late edits by up to its last sync (≤ 0.12 % seen).
- Expired-stock value is a floor (§4.5).
- GL periodic profit needs drafted and closed months (§5.3).
