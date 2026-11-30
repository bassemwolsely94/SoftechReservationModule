# ISR Fulfilment Network Plan (P1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every item in the selected branch requests is planned across all live branches: requesters,
branches that need it without asking, and donors. One engine drives the screen, the workbook, «طلبات
واتساب», shortage lists and donor-return proposals.

**Architecture:**
- A new pure module `apps/purchasing/network_plan.py` computes the network plan from the existing
  snapshot (no new SOFTECH reads).
- `isr_fulfillment.compute()` keeps its response shape, but becomes a per-ISR slice of that plan, plus a
  `network` block.
- «تجميعي» is rebuilt with live formulas for every branch and is built in every workbook. Per-ISR sheets
  reference it.
- One shared React card shows the network numbers on the three screens.

**Tech Stack:** Django 5 / DRF, openpyxl, React + Vite, Django test runner.

**Spec:** `docs/superpowers/specs/2026-11-29-isr-network-plan-design.md` (owner-approved 2026-11-29;
"one rule everywhere": WhatsApp requests and shortage lists use the same network plan).

## Global Constraints

- **Read-only module:** no SOFTECH writes, no new SOFTECH reads (the snapshot from `collect()` /
  `collect_requests()` is the only input). No pricing / discount logic. Engine rates untouched.
- **Settings:**
  - C4 = donor coverage `D` (what a giving branch keeps; default 1.0).
  - C5 = target coverage `T`, label «شهور التغطية المستهدفة» (fills every needy branch; default 1.5).
  - C6 = basis, which applies to requesters only.
  - API keys stay `coverage` / `fill_coverage` / `basis` (`plan_settings` unchanged except the Arabic label).
- **Roles per item:**
  - `requester` (in a selected request);
  - `needy` (not requesting, rate > 0, `coverage_need(rate, stock+transit, T) > 0`);
  - `donor` (not requesting, not needy, `_excess(stock, ceiling(rate, D)) > 0`);
  - `none`;
  - `excluded` (branch code absent from `snap['stock']`, i.e. unread and no HQ copy).
  - Arabic: طالب / محتاج / مانح / — / «رصيد غير متاح — مستبعد».
- **Rules:**
  - A requester never gives. A needy branch never gives. An excluded branch neither receives nor gives.
  - A no-sales branch that didn't ask gets nothing.
  - A no-sales requester keeps today's network-rate / seed rules (`recommended_qty`, average over all
    other live branches, non-sellers 0).
- **Allocation order:**
  1. Requesters by (cover is None, cover, oldest request date, branch code).
  2. Then non-requesting, non-excluded branches by (cover is None, cover, branch code).
  - `cover = (stock + transit) / rate`.
  - For each in turn, today's HQ rule applies: HQ alone if what's left at HQ (whole packs) covers the whole
    quantity; else the donors' remaining excess first, then HQ; the rest is shortage (= buy).
  - Donors hand over in most-excess-first order: first the requesters' total, then the needy total.
- **Same-branch ISRs merge** into one branch quantity. A per-ISR split fills the older ISR first.
- **«تجميعي»:** built in every workbook. The buy header carries «قبل خصم أوامر الشراء المفتوحة».
- **Help AR + EN** for the changed screens; bump `updated`. `apps/tests/test_help.py` must pass.
- **Tests:** one module at a time, never `--parallel`, never 01:45–03:00. Worktree `wt-isr-network`; the
  root folder stays on main. Use the venv at `"../Reservation Module/venv/Scripts/python.exe"`, each
  task with its own `TEST_DB_NAME`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. No new `# nosec` /
  `# noqa` without a written reason.

## Review Focus

1. **A down branch inflates the buy.** A branch missing from `snap['stock']` must be `excluded`, not "0
   stock → needy". Test in Task 1.
2. **The same item on two ISRs of one branch.** The need is counted once, the split is oldest first, and
   the per-ISR numbers add up to the branch row. Tests in Tasks 1 and 2.
3. **Donor coverage below target (D < T).** A branch between the two is needy and gives nothing. Test in
   Task 1.
4. **Donor returns over-propose.** `create_donor_returns` for two ISRs drawing on one donor must never
   exceed that donor's excess in total. Test in Task 2.
5. **Workbook and screen disagree.** The «تجميعي» formulas must produce `plan_network`'s numbers for the
   golden Cataflam fixture when recalculated. Verified in Task 3 with an Excel recalc. Structural tests
   back it up.

## File structure

| File | Responsibility |
|---|---|
| `apps/purchasing/network_plan.py` (new) | `plan_network()`: roles, allocation, donor split, per-ISR split. Pure; imports helpers from `isr_fulfillment` |
| `apps/purchasing/isr_fulfillment.py` | `compute()` as a slice + `network` block; `compile_items()` removed (callers → `plan_network`); `_compiled_sheet` rebuilt; `_isr_sheet` references «تجميعي»; summary and notes; settings label |
| `apps/purchasing/management/commands/isr_fulfillment_report.py` | prints network totals |
| `frontend/src/components/supply/NetworkNeedCard.jsx` (new) | the shared network card |
| `frontend/src/pages/supply/IsrFulfilmentTab.jsx`, `BranchRequestsTab.jsx`, `components/ShortageTransfersSection.jsx` | mount the card; C5 label |
| `apps/help/content/purchasing.py` | help |
| `apps/tests/test_network_plan.py` (new), `test_isr_fulfillment.py`, `test_branch_requests.py`, `test_shortage_transfers.py` | tests |

---

### Task 1: The network engine

**Files:**
- Create: `apps/purchasing/network_plan.py`
- Test: `apps/tests/test_network_plan.py`

**Interfaces:**
- Consumes (existing, `apps.purchasing.isr_fulfillment`): `ceiling`, `coverage_need`, `recommended_qty`,
  `plan_qty`, `_excess`, `no_sales_basis`, `network_rate`, `_rate_gap`, `_stock`, `_transit`, `_hq`,
  `branch_column_order`, `_requests_by_item`, `compiled_order`, `seed_qty`.
- Produces:
  - `ROLES = ('requester', 'needy', 'donor', 'none', 'excluded')`; `ROLE_LABELS = {'requester': 'طالب', 'needy': 'محتاج', 'donor': 'مانح', 'none': '—', 'excluded': 'رصيد غير متاح — مستبعد'}`.
  - `plan_network(snap, months, fill=None, basis='requested') -> dict` returning
    `{'branches': [...], 'items': [item, ...], 'totals': {...}}`:
    - **item:**
      - identity and prices: `code, name, cost, price, hq_stock`;
      - branch lists: `requesters, needy, donors, excluded, order` (allocation order);
      - `rows: {branch: row}`;
      - quantities: `requested, planned` (requesters' plan), `need_unrequested` (Σ needy need), `pool`,
        `from_branches, from_hq, shortage` (= buy for the item), `hq_left`;
      - values: `value_branches, value_shortage`;
      - flags and counts: `n_branches, isrs, contested, full`.
    - **row:**
      - role and inputs: `role, stock, transit, rate, cover`;
      - quantities: `requested` (None unless requester), `need` (at `T`), `ceiling` (`ceiling(rate, D)`),
        `recommended`, `plan` (requester: `plan_qty`; needy: need; else 0), `excess`;
      - donor side: `give_requesters, give_needy`;
      - receiving side: `from_donors: {donor: qty}`, `from_branches, from_hq, shortage, hq_first, priority`;
      - request detail: `isrs, no_sales_basis, network_rate`;
      - `isr_split: {isr: {'plan', 'from_branches', 'from_hq', 'shortage', 'from_donors'}}` (requesters only).
    - **totals:** `requested, planned, need_unrequested, pool, from_branches, from_hq, shortage,
      value_branches, value_shortage, items, shared, contested, hq_left, needy_rows, excluded_rows`.
- **Per-ISR split** (requesters): ISRs of the branch in date order.
  - `share_k = min(req_k, plan − Σprev)`; the last ISR takes `plan − Σprev`.
  - The branch's sources are consumed in that ISR order: each donor in `from_donors` order, then HQ, then
    shortage.

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_network_plan.py`
  (`SimpleTestCase`; patch `apps.purchasing.isr_fulfillment._hq` to return `'100'`).

  Fixture `_cataflam()`:
  - branches 130–170;
  - stock `{'130': 4.5, '140': 5, '150': 8, '160': 14, '170': 5, '100': 20}`, no transit;
  - rates `130: 14.5, 140: 19.09, 150: 13.49, 160: 37.72, 170: 14.47`;
  - one ISR from 170: qty 10, cost 55.9, price 86.

```python
def test_cataflam_target_0_8(self):
    p = plan_network(_cataflam(), 1.25, 0.8, 'recommended')['items'][0]
    r = p['rows']
    self.assertEqual({b: r[b]['role'] for b in r},
                     {'130': 'needy', '140': 'needy', '150': 'needy', '160': 'needy', '170': 'requester'})
    self.assertEqual({b: r[b]['need'] for b in r}, {'130': 8, '140': 11, '150': 3, '160': 17, '170': 7})
    self.assertEqual(p['order'], ['170', '140', '130', '160', '150'])
    self.assertEqual((r['170']['from_hq'], r['140']['from_hq'], r['130']['from_hq']), (7, 11, 2))
    self.assertEqual((r['130']['shortage'], r['160']['shortage'], r['150']['shortage']), (6, 17, 3))
    self.assertEqual((p['shortage'], p['from_hq'], p['hq_left'], p['need_unrequested'], p['planned']),
                     (26, 20, 0, 39, 7))

def test_cataflam_target_1_25(self):
    p = plan_network(_cataflam(), 1.25, 1.25, 'recommended')['items'][0]
    self.assertEqual(p['rows']['170']['plan'], 14)
    self.assertEqual(p['shortage'], 70)

def test_requester_with_excess_never_gives(self): ...    # 170 stock 100 → role requester, excess 0
def test_donor_split_requesters_first_then_needy(self): ...
    # 150 stock 60 (excess at D=1: 60−13.5→46); HQ 0; 170 asks 10; give_requesters 10 then give_needy
    # = Σ needy plan up to 36; from_donors on the receiving rows names '150'
def test_d_below_t_branch_between_is_needy_not_donor(self): ...
    # D=0.5, T=1, 130 cover 0.7 → role needy, excess 0
def test_no_sales_non_requester_gets_nothing(self): ...  # rate 0, not asked → role none, plan 0
def test_unread_branch_is_excluded_not_needy(self): ...  # del snap['stock']['140'] → role excluded, plan 0,
                                                          # not in order, shortage unchanged by it
def test_two_isrs_same_branch_split_oldest_first(self): ...
    # 170 ISRs A (2026-11-01, qty 4) and B (2026-11-05, qty 6), plan 7 from HQ 5:
    # isr_split A = plan 4, from_hq 4; B = plan 3, from_hq 1, shortage 2; need counted once
def test_hq_covers_all_hq_alone(self): ...               # HQ 500 → every receiver hq_first, buy 0
def test_two_requesters_lowest_cover_first(self): ...     # priority 1 = lower cover
```

  Fill the `...` bodies with the stated fixture changes and assertions.

- [ ] **Step 2: Run, expect FAIL** (ImportError):
  `manage.py test apps.tests.test_network_plan --noinput --keepdb` with `TEST_DB_NAME=test_isrn_1`.
- [ ] **Step 3: Implement `plan_network`** with the rules in Global Constraints. Exact `Decimal` math comes
  through the existing helpers. Whole packs come from HQ (`int(max(0, hq))`), as today.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(purchasing): network plan engine — every live branch's need, one allocation`.

---

### Task 2: compute() as a slice, proposals, callers

**Files:**
- Modify: `apps/purchasing/isr_fulfillment.py`:
  - `compute`, `create_donor_returns`, `create_request_transfers`;
  - remove `compile_items`;
  - `plan_settings` label;
  - `_summary_sheet` reads the plan (Task 4 finishes it).
- Modify: `apps/purchasing/management/commands/isr_fulfillment_report.py`
- Test: `apps/tests/test_isr_fulfillment.py`, `apps/tests/test_branch_requests.py`,
  `apps/tests/test_shortage_transfers.py` (and any test calling `compile_items`: grep `compile_items` in
  `apps/`)

**Interfaces:**
- Consumes: `network_plan.plan_network`, `ROLE_LABELS`.
- Produces:
  - `compute(snap, months, fill=None, basis='requested')` keeps every existing key of the response, of each
    `isrs[i]`, of each line, and of each `line['donors'][j]`, so the screens keep working. Values change:
    - line quantities: `plan_qty`, `from_branches`, `from_hq`, `shortage` come from that ISR's `isr_split`;
    - donor entries: `donors[j]['give']` = that donor's qty in the split's `from_donors`;
      `donors[j]['need']` = the branch's network need at `T`; new key `donors[j]['role']`;
    - per-ISR totals sum the sliced lines.
  - New top-level key `network`: `{'items': [...], 'totals': {...}}` from `plan_network`. Each item carries
    only `code, name, requesters, needy, need_unrequested, from_hq, from_branches, shortage, hq_left` plus
    `rows` reduced to `role, need, plan, from_branches, from_hq, shortage, cover`, to keep the payload small.
  - `create_donor_returns` / `create_request_transfers`: unchanged signatures. Their donor quantities now
    come from the slice (requester part only).

- [ ] **Step 1: Write the failing tests:**
  - `test_isr_fulfillment.py::NetworkSliceTests.test_two_isrs_one_donor_never_over_promised`:
    - ISRs from 160 and 130 both ask item X; the only donor 150 has excess 7.
    - `create_donor_returns` for both ISRs → Σ proposed qty from 150 == 7.
    - Today this would be 7 + 7.
  - `NetworkSliceTests.test_compute_keeps_shape_and_adds_network`:
    - the old keys are present;
    - `plan['network']['totals']['shortage']` == the Cataflam buy (26 at 1.25 / 0.8 / recommended);
    - the 170 ISR's line `shortage` == 0 and `from_hq` == 7.
  - `test_branch_requests.py` / `test_shortage_transfers.py`: one test each that the single-request
    `compute()` response carries `network.totals.shortage` including a non-requesting needy branch.
  - Update existing assertions that change because other branches are now needy, not donors. In
    `_snap()`, 150 has 20 of A at rate 2: at T 1.5 it is a donor. Keep each test's intent and change only
    the numbers the new rule changes; say each one in the report.
- [ ] **Step 2: Run, expect FAIL** (each module alone; `TEST_DB_NAME=test_isrn_2`).
- [ ] **Step 3: Implement.**
  - Delete `compile_items` and point `_compiled_sheet` at `plan_network` (its layout is rebuilt in Task 3).
  - Rename the C5 label in `plan_settings` errors and in `_summary_sheet` to «شهور التغطية المستهدفة
    (كل فرع يحتاج — طالب أو غير طالب — يُملأ حتى هذه الشهور)».
  - The report command prints `network.totals` (buy, unrequested need, HQ left).
- [ ] **Step 4: Run** `test_network_plan`, `test_isr_fulfillment`, `test_branch_requests`,
  `test_shortage_transfers`, `test_lifecycle_rate_rule`, `test_export_jobs`, `test_branch_labels_and_progress`,
  one at a time, and expect PASS.
- [ ] **Step 5: Commit** `feat(purchasing): ISR plan is a slice of the network plan (no double promise)`.

---

### Task 3: «تجميعي» — every branch, live formulas, always built

**Files:**
- Modify: `apps/purchasing/isr_fulfillment.py` (`_compiled_sheet`, `build_workbook`)
- Test: `apps/tests/test_isr_fulfillment.py` (`CompiledTests` rewritten)

**Interfaces:**
- Consumes: `plan_network` (build-time order, roles of excluded branches, priorities, input values).
- Produces: the `_compiled_sheet(...)` return dict keeps its keys, plus:
  - `'cols'[b]` gains `role, gr, gn`;
  - new totals columns `nu` (unrequested need) and `hl` (HQ left).
  - The cell map Task 4 uses is `{'row_of': {code: row}, 'cols': {b: {...}}}`.

Layout:
- **Per branch** (all branches, 130 → 170): المطلوب (in, requesters only), الرصيد, بالطريق, معدل البيع,
  شهور التغطية, **الدور**, أولوية الصرف (in), الاحتياج, الحد الأقصى (`D`), كمية التوزيع, فائض قابل للنقل,
  يستلم من الفروع, يستلم من الرئيسي, نقص (شراء), **يعطي للطالبين**, **يعطي للمحتاجين**.
- **Totals group:** إجمالي المطلوب, كمية الطالبين, **احتياج غير مطلوب**, فائض الفروع المانحة, من الفروع,
  من الرئيسي, **نقص (شراء) — قبل خصم أوامر الشراء المفتوحة**, **متبقي بالرئيسي**, مغطى بالكامل؟,
  قيمة المنقول من الفروع, قيمة النقص.

Formulas (R = rate, S = stock, T = transit cells; FILL_REF = `T`; COV_REF = `D`):
- need (every branch) `=MAX(0,ROUNDUP(FILL_REF*R-S-T,0))`; ceiling `cap(R, COV_REF)`.
- Requester: role "طالب" (static); qty = today's basis formula.
- Excluded: role static «رصيد غير متاح — مستبعد»; qty / excess / receives = 0.
- Others:
  - qty `=IF(R>0,need,0)`;
  - excess `=IF(need>0,0,MAX(0,ROUNDDOWN(S-cap,0)))`;
  - role `=IF(qty>0,"محتاج",IF(excess>0,"مانح","—"))`.
- Allocation: the chain over `order` (fixed at build) uses today's HQ-first / pool / HQ cascade with running
  remainders, over every chained branch. POOL = Σ excess of the non-requesting branches.
- Gives: donors in build-time most-excess order. `يعطي للطالبين` takes from (Σ requesters' «يستلم من
  الفروع»); `يعطي للمحتاجين` takes from (Σ others' «يستلم من الفروع») out of the remaining excess.
- Tints: requester cells blue (as today), needy cells a third shade `FFF2CC`, excluded grey `E7E6E6`.

- [ ] **Step 1: Write the failing tests:**
  - `test_compiled_sheet_built_for_one_request`: `COMPILED_TITLE in build_workbook(_snap(), 1.5).sheetnames`.
    This replaces `test_single_request_has_no_compiled_sheet`.
  - `test_compiled_every_branch_has_allocation_formulas`: for the Cataflam fixture, the 130 block's
    «يستلم من الرئيسي» and «نقص (شراء)» cells are formulas (start with `=`), and the 130 «الدور» cell
    formula contains `"محتاج"`.
  - `test_compiled_buy_header_and_new_totals`: the headers include «احتياج غير مطلوب», «متبقي بالرئيسي»
    and «قبل خصم أوامر الشراء المفتوحة».
  - `test_excluded_branch_static_zero`: branch removed from `stock` → its role cell is the static text and
    its qty cell is `0`.
  - `test_every_built_formula_survives_neutralising` (existing) still passes.
- [ ] **Step 2: Run, expect FAIL** (`TEST_DB_NAME=test_isrn_3`).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run `test_isr_fulfillment`, expect PASS.** Then the **Excel recalc check** (Windows,
  Excel installed; not a CI test):
  - Write the Cataflam workbook (`build_workbook(_cataflam(), 1.25, 0.8, 'recommended')`) to the scratchpad.
  - Recalculate it through Excel COM (PowerShell `New-Object -ComObject Excel.Application`, open, `Calculate`,
    read «تجميعي» cells, close without saving).
  - Compare the item's buy (26), from HQ (20) and each branch's «نقص (شراء)» to `plan_network`.
  - Repeat with C5 edited to 1.25 in the opened copy (buy 70).
  - Paste the output in the report.
- [ ] **Step 5: Commit** `feat(purchasing): «تجميعي» plans every branch with live formulas, always built`.

---

### Task 4: Per-ISR sheets as slices, summary, notes

**Files:**
- Modify: `apps/purchasing/isr_fulfillment.py` (`_isr_sheet`, `_summary_sheet`, `_notes_sheet`,
  `build_workbook` order)
- Test: `apps/tests/test_isr_fulfillment.py`

**Interfaces:**
- Consumes: the Task 3 cell map (`row_of`, `cols`); `plan_network` `isr_split` (for the build-time ISR
  order inside a branch).

Rules:
- The per-ISR sheet keeps its descriptive columns (item, requester data, other branches' stock / rate /
  need, network totals).
- Its plan columns become references to «تجميعي», split oldest ISR first with formulas:
  - share = `MIN(own requested, branch qty − Σ earlier ISRs' shares)`, the last ISR takes the remainder;
  - from branches / from HQ / shortage are consumed in the same order.
- The per-donor «من فرع X» columns are removed. Per-donor detail lives in «تجميعي» «يعطي…».
- `_summary_sheet`:
  - every total comes from «تجميعي»;
  - new lines «احتياج الفروع غير الطالبة» and «إجمالي الشراء (الشبكة)»;
  - the old «بعد التجميع» text is kept.
- `_notes_sheet` rewrites the «تجميعي» bullet for: roles, one target `T`, donors keep `D`, requesters first
  then needy (lowest cover), split donor give, excluded branches, buy before open POs.

- [ ] **Step 1: Write the failing tests:**
  - `test_isr_sheet_plan_cells_reference_compiled`: every plan cell's formula contains `'تجميعي'!`.
  - `test_isr_sheet_has_no_per_donor_columns`: no header starts with «من فرع».
  - `test_summary_has_network_buy_line`.
  - `test_notes_describe_roles`: the notes text contains «محتاج» and «مستبعد».
  - Update `test_sheets_coverage_cell_and_formulas` / `test_workbook` assertions that named the removed
    per-donor columns.
- [ ] **Step 2: Run, expect FAIL** (`TEST_DB_NAME=test_isrn_4`).
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `test_isr_fulfillment`, then `test_export_jobs`, and expect PASS. Re-run the Task 3
  Excel recalc with two ISRs of branch 170 (A 4, B 6; HQ 5): the ISR sheets show A from HQ 4 and B from HQ
  1 + shortage 2.
- [ ] **Step 5: Commit** `feat(purchasing): ISR sheets read the network plan; summary and notes rewritten`.

---

### Task 5: Screens and help

**Files:**
- Create: `frontend/src/components/supply/NetworkNeedCard.jsx`
- Modify: `frontend/src/pages/supply/IsrFulfilmentTab.jsx`, `frontend/src/pages/supply/BranchRequestsTab.jsx`,
  `frontend/src/components/ShortageTransfersSection.jsx` (mount the card under each plan); the C5 label
  wherever the fill-coverage input is labelled (`IsrRuleControls.jsx` or the tab: grep «تغطية الفرع الطالب»).
- Modify: `apps/help/content/purchasing.py` (tab text + a control `supply-isr-network`), bump `updated`.
- Test: `apps/tests/test_help.py`; `npx vite build`; eslint on the touched files; a vitest render smoke
  for `NetworkNeedCard` (the frontend already has vitest).

**Interfaces:**
- Consumes: `plan.network` from Task 2 (`totals.shortage`, `need_unrequested`, `hq_left`, `items[]` with
  `rows`).
- Produces: `<NetworkNeedCard network={plan.network} />`, which shows:
  - totals: «احتياج غير مطلوب», «إجمالي الشراء (الشبكة) — قبل خصم أوامر الشراء المفتوحة», «متبقي بالرئيسي»;
  - a sortable table of items with unrequested need. Columns: item, needy branches with each one's qty,
    from HQ, from branches and shortage, then total buy.
  - It is an inline panel (no modal), with a «للمعاينة — لا يُرسل شيء» note.
  - It displays only; no client-side math beyond formatting.

- [ ] **Step 1: Help first;** run `test_help` (`TEST_DB_NAME=test_isrn_5`) → PASS.
- [ ] **Step 2: Build the card and mount it on the three screens.**
- [ ] **Step 3:** `npx vite build` (no errors), eslint on the touched files (0 errors), and the vitest smoke
  (renders totals and one row from a fixture `network` object). If `frontend/node_modules` is missing in the
  worktree, run `npm ci` there; never use the root's.
- [ ] **Step 4: Commit** `feat(supply): network need card on the fulfilment, WhatsApp and shortage screens`.

---

### Task 6: Guards and wrap-up

**Files:** none new, unless a guard needs a row.
- [ ] **Step 1:** Check `apps/tests/new_value_registry.py`'s ISR workbook entry still builds (new
  columns are fine). If it lists sheet names, add «تجميعي» for single requests.
- [ ] **Step 2: Run serially:** `apps.tests.security.test_static_guards`, `apps.tests.test_help`,
  `test_network_plan`, `test_isr_fulfillment`, `test_branch_requests`, `test_shortage_transfers`,
  `test_export_jobs`. Expect OK, or only findings already on main.
- [ ] **Step 3: Commit** any guard updates: `test(purchasing): guard runs for the network plan`.
- The PR is opened by the controller after the whole-branch review. Its description lists:
  - the behaviour change: buy totals rise, because unrequested need is counted;
  - the removed per-donor columns on the ISR sheets;
  - «تجميعي» on single-request workbooks.

---

## Roadmap (not in this plan)

**P2**, after branch-transfer Stage 1 merges: create the «توزيع مقترح» as proposals. Draft
`TransferRequest`s (source_kind `isr_plan`) go through the two-person approval, or `IsrPush` HQ→branch for
HQ-sourced lines. The needy part of donor gives goes in the same batch. Nothing reaches SOFTECH without
approval.
