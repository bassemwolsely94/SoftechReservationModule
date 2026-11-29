# Branch transfers — Stage 2 (S1): record, rules, «تجهيز التحويل» screen — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** turn the existing طلب تحويل into the one two-person record for every branch-shipped transfer:
- the preparer edits lines and lots against live stock;
- a different approver approves and chooses the vehicle;
- the sending branch confirms «تم التجهيز» (lines can only go down);
- the manual 125 entry follows, as today.

The direct writer (S2) and the robot (S3) plug into the vehicle choice later.

**Architecture:**
- Extend `apps/transfers`: new fields on `TransferRequest`, a child `TransferLot` table (lot lines per
  item), a `TransferRoute` table (direct or via HQ per branch pair).
- One rules module, `apps/transfers/approval.py`, holds the preparer and approver rules. The views call
  it; the screen only displays its decisions.
- Live stock reuses `apps/purchasing/isr_fulfillment._live_stock` (branch server, falling back to server
  100's copy). Lots come from `batches.StockExpiryBalance`, nearest expiry first.

**Tech Stack:** Django 5 / DRF, PostgreSQL, React/Vite (TanStack Query), Sybase reads through `config/sybase.py`.

**Spec:** `docs/superpowers/specs/2026-11-29-branch-transfer-125-design.md` (§4 D1–D11, §6.1–§6.4, §6.7)
· S0 result: `docs/architecture/42_SOFTECH_DOC125_ANATOMY.md`.

## Global Constraints

- **Two people:** the preparer can never approve (D4), enforced in `approval.py`, never only in the UI.
- **Approvers (D5, D7):**
  - roles admin, purchasing, quality_manager approve any branch;
  - a **SOFTECH group 11 «مدير صيدلية»** member approves only transfers **leaving their own branch**, and
    only when their home branch here (`StaffProfile.branch`) **and** their SOFTECH branch
    (`ERPUser.branch_code`) both exist and are equal. Otherwise: no approval, with an Arabic reason.
  - Group codes come from setting `TRANSFER_APPROVER_ERP_GROUPS`, default `'11'`, read like
    `apps/purchasing/access.supply_groups`.
- **Preparers (D6):** supervisor, pharmacist, salesperson, plus every approver role. Branch roles reach
  only transfers their branch sends or receives (existing `_visible_transfers` scoping).
- **No literal role lists in new code** (role_literals guard): add Role flags in `apps/users/roles.py`
  and derived constants.
- **Packing (D10):** only after approval, by active staff whose home branch is the **sending** branch, or
  purchasing / admin on its behalf; quantities may only go **down**; all lines at zero → the transfer
  closes as «لم يُرسل شيء».
- **Strips (D11):** `unit='strip'` only when `Item.pack_qty > 1` (the catalog's copy of SOFTECH
  `items.packqty`); otherwise packs.
- **Lots:** nearest expiry first from `StockExpiryBalance` of the sending branch / store. Store `110`
  never; quarantine stores (`is_quarantine`) only when the preparer picks one explicitly.
- **Vehicle in S1:** only `'manual'` is accepted. `'direct'` / `'robot'` return 400 «غير متاح بعد — يأتي في
  المرحلة التالية» until S2 / S3 switch them on.
- **Transfers in flight before this release** keep their path: an `approved` transfer with empty `vehicle`
  may still go `send-to-erp` without packing.
- **Every new approve / pack / lot change writes** `TransferRequestMessage.log_system` **and**
  `AuditLog.log` (who, before → after).
- **Calm UI:** inline panels, no modal for common actions; sortable grids; keyboard (useGridKeyboard).
- **Help AR + EN** for every new status, control and the routes screen; bump the transfers help
  `updated` date; `apps/tests/test_help.py` must pass.
- **Speed:** a `apps/tests/perf/budgets.py` row + budget test for each new list endpoint.
- **New NOT NULL columns** get `db_default` (test_migration_rules).
- **Running tests:** one test module at a time on the office PC; no tests 01:45–03:00; the root folder
  stays on main (worktree `wt-branch-transfer`).

## Review Focus

- **A transfer whose sending branch server is down.** The screen shows server 100's copy with its
  «as of» time (`fallback_notes`) and still lets the preparer work. Approval re-checks and refuses if the
  copy shows less than the approved quantity. → Task 3 test `test_view_uses_hq_copy_when_branch_down`.
- **A group-11 manager whose SOFTECH branch is −1, or who has no home branch.** They can prepare but get
  a 403 with the reason on approve. → Task 1 tests `test_manager_branch_missing_or_minus_one`.
- **The same person raises, prepares and tries to approve.** Refused. A different person approving a
  transfer the first person raised (but didn't prepare) is allowed. → Task 1 test
  `test_preparer_never_approves_but_requester_may_differ`.
- **Packing tries to raise a quantity, or to add an item.** Refused (400). Lowering to zero on every line
  closes the transfer. → Task 4 tests `test_pack_cannot_raise`, `test_pack_all_zero_closes`.
- **A legacy approved transfer (no vehicle)** still reaches send-to-erp; a new one must be packed first.
  → Task 4 test `test_legacy_approved_still_sends`.

---

### Task 1: Approver / preparer rules

**Files:**
- Modify: `apps/users/roles.py` (two flags + derived sets)
- Modify: `config/settings.py` (`TRANSFER_APPROVER_ERP_GROUPS = config(..., default='11')`)
- Create: `apps/transfers/approval.py`
- Test: `apps/tests/test_transfer_approval.py`

**Interfaces:**
- Produces:
  - Four `roles.Role` flags, all default False:
    - `transfer_approver`: True for admin, purchasing, quality_manager.
    - `transfer_preparer`: True for supervisor, pharmacist, salesperson.
    - `transfer_pack_hq`: True for admin, purchasing — they may confirm packing on a branch's behalf.
    - `transfer_route_editor`: True for admin, purchasing.
  - Derived frozensets `TRANSFER_APPROVER_ROLES`, `TRANSFER_PREPARER_ROLES` (preparers ∪ approvers),
    `TRANSFER_PACK_HQ_ROLES`, `TRANSFER_ROUTE_EDITOR_ROLES`.
  - `approval.approver_groups() -> set[str]`
  - `approval.manager_branch(user) -> tuple[str | None, str]` → (softech branch code, '') when the user is in
    an approver group and home branch == SOFTECH branch; else (None, Arabic reason). Reasons:
    «ليس ضمن مديري الصيدليات», «لا يوجد فرع أساسي في النظام», «فرع سوفتك غير محدد (−1)»,
    «فرعك في النظام (X) يختلف عن فرعك في سوفتك (Y)».
  - `approval.can_prepare(profile) -> bool`
  - `approval.approve_refusal(user, tr) -> str | None` — None = may approve.
    - The preparer (`tr.prepared_by`) is refused: «من جهّز الطلب لا يعتمده».
    - Approver roles may approve.
    - Otherwise `manager_branch(user)` must equal `tr.supplying_branch.softech_branch_id`, else
      «يعتمد مدير الصيدلية تحويلات فرعه الخارجة فقط».

- [ ] **Step 1: Write failing tests** (TestCase; factories `make_user`, `make_branch`; create `ERPUser`
  rows directly):
  - `test_role_flags`: `TRANSFER_APPROVER_ROLES == {'admin', 'purchasing', 'quality_manager'}`;
    `{'supervisor', 'pharmacist', 'salesperson'} <= TRANSFER_PREPARER_ROLES`; `'delivery' not in` either;
    `TRANSFER_PACK_HQ_ROLES == TRANSFER_ROUTE_EDITOR_ROLES == {'admin', 'purchasing'}`.
  - `test_manager_of_own_branch_may_approve_outgoing`: salesperson, home branch 150, ERPUser group '11'
    branch_code '150'; tr supplying 150 → `approve_refusal` is None.
  - `test_manager_cannot_approve_other_branch`: same manager; tr supplying 140 → message contains «فرعه الخارجة».
  - `test_manager_branch_missing_or_minus_one`: SOFTECH branch '-1' → reason «(−1)»; home branch None →
    «لا يوجد فرع أساسي»; 140 vs 150 → «يختلف».
  - `test_pharmacist_and_supervisor_cannot_approve`: not group 11 → refusal «ليس ضمن مديري الصيدليات».
  - `test_quality_manager_approves_any`: supplying 170 → None.
  - `test_preparer_never_approves_but_requester_may_differ`: tr.prepared_by = admin A → A refused; admin B
    → None; tr.created_by = B, prepared_by = A → B allowed.
  - `test_groups_setting`: `override_settings(TRANSFER_APPROVER_ERP_GROUPS='11,12')` → `{'11', '12'}`.
- [ ] **Step 2: Run, expect FAIL.**
  `TEST_DB_NAME=test_bt_s1 python manage.py test apps.tests.test_transfer_approval --noinput`
- [ ] **Step 3: Implement.** `manager_branch` reads `ERPUser` the way `purchasing.access.erp_group_of` does
  (reuse it for the group; read `branch_code` from the same `ERPUser` row).
- [ ] **Step 4: Run, expect PASS.** Also run `apps.tests.security.test_static_guards` (role_literals and
  roles registry checks).
- [ ] **Step 5: Commit** `feat(transfers): two-person approver / preparer rules, group 11 = مدير صيدلية`.

### Task 2: Record — fields, lot lines, statuses

**Files:**
- Modify: `apps/transfers/models.py`
- Create: `apps/transfers/migrations/00NN_transfer_prepare_pack.py` (next number in `apps/transfers/migrations`)
- Modify: `apps/transfers/serializers.py` (detail serializer exposes the new fields + `lots`)
- Test: `apps/tests/test_transfer_record.py`

**Interfaces:**
- Produces on `TransferRequest`:
  - `prepared_by` (FK StaffProfile, null), `prepared_at`;
  - `vehicle` (CharField 10, choices `manual|direct|robot`, `db_default=''`);
  - `packed_by` (FK, null), `packed_at`;
  - `source_kind` (CharField 20, `db_default=''`: `request|distribution|whatsapp|shortage|engine_pair`);
  - `source_ref` (CharField 60, `db_default=''`);
  - `write_key` (CharField 40, `db_default=''`, for S2).
  - STATUS_CHOICES gain `packed` «تم التجهيز», `writing` «جارٍ الإدخال في سوفتك», `write_failed` «تعذّر
    الإدخال — يحتاج شخصاً» (colours in `_STATUS_COLORS`).
- Produces `TransferLot`: `line` (FK TransferRequestItem, related_name `lots`, CASCADE), `expiry`
  (DateField), `storecode` (CharField 10), `batch` (CharField 50, blank), `qty` (Decimal 12,5),
  `unit` (CharField 6, `pack|strip`, default `pack`), `packed_qty` (Decimal 12,5, null).
- Properties: `can_pack` (status == 'approved' and vehicle != ''); `can_send_to_erp` →
  `status == 'packed' and vehicle == 'manual'` **or** (`status == 'approved'` and `vehicle == ''`, legacy).
  `is_editable` unchanged (draft, needs_revision).

- [ ] **Step 1: Write failing tests:** `test_new_statuses_have_labels_and_colours`,
  `test_can_send_to_erp_packed_manual_or_legacy`, `test_can_pack_only_approved_with_vehicle`,
  `test_lot_rows_cascade_with_line`, `test_detail_serializer_exposes_lots_and_vehicle`.
- [ ] **Step 2: Run, expect FAIL.** `python manage.py test apps.tests.test_transfer_record --noinput`
- [ ] **Step 3: Implement** the model changes and `makemigrations transfers`. Put `db_default` on the
  NOT NULL AddFields. Run `python manage.py makemigrations --check --dry-run transfers` → no changes.
- [ ] **Step 4: Run, expect PASS.** Also run `apps.tests.test_migration_rules`.
- [ ] **Step 5: Commit** `feat(transfers): prepare/pack fields, lot lines and new statuses`.

### Task 3: Live stock and lot suggestions

**Files:**
- Create: `apps/transfers/stock_view.py`
- Test: `apps/tests/test_transfer_stock_view.py`

**Interfaces:**
- Consumes: `isr_fulfillment._live_stock(branches, codes) -> (out, down, fallback)` and `fallback_notes`;
  `batches.models.StockExpiryBalance`; `catalog.ItemStock`; `purchasing.in_transit.by_branch_code`;
  engine metrics as `supply.branch_requests._stock_and_rate` reads them.
- Produces:
  - `pack_units(item) -> int` — `item.pack_qty or 1` (strips per pack; 1 = packs only).
  - `to_packs(qty, unit, packs_per) -> Decimal` — `round(qty / packs_per, 5)` half-up for strips.
  - `suggest_lots(branch_code: str, storecode: str, itemcode: str, qty_packs: Decimal, *,
    allow_quarantine: bool = False) -> list[dict]` → `[{expiry, storecode, batch, qty, available}]`,
    nearest expiry first, splitting across lots; raises `ValueError('الكمية أكبر من رصيد التشغيلات')` when
    lots can't cover it; never store `110`.
  - `transfer_view(tr) -> dict` →
    `{'as_of': str, 'notes': [str], 'lines': [{item_id, itemcode, name, quantity, approved_quantity,
    send_stock, lots: [...], receive_stock, receive_rate, in_transit, unit_options}]}`.
    `send_stock` is live from the sending branch (fallback noted); the receiver's numbers are synced copies.

- [ ] **Step 1: Write failing tests** (TestCase; StockExpiryBalance rows; patch `_live_stock`):
  - `test_suggest_lots_nearest_expiry_first_and_split`: lots 2027-01 qty 2 and 2028-01 qty 5; ask 4 →
    `[(2027-01, 2), (2028-01, 2)]`.
  - `test_store_110_never_and_quarantine_only_on_request`: rows in store 110 and a quarantine store are
    skipped; with `allow_quarantine=True` the quarantine row is used, 110 still never.
  - `test_more_than_lots_refused`.
  - `test_to_packs_strips`: 1 strip of 3 → `Decimal('0.33333')`.
  - `test_view_uses_hq_copy_when_branch_down`: `_live_stock` returns `fallback={'150': '2026-11-29 02:00'}` →
    `notes` holds the fallback notice; `send_stock` filled.
- [ ] **Step 2: Run, expect FAIL.** `python manage.py test apps.tests.test_transfer_stock_view --noinput`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(transfers): live stock view and nearest-expiry lot suggestions`.

### Task 4: Workflow endpoints — prepare, approve with vehicle, pack

**Files:**
- Modify: `apps/transfers/views.py`
- Modify: `apps/transfers/serializers.py` (`LotWriteSerializer`, `ApproveSerializer` with `vehicle`,
  `PackSerializer`)
- Modify: `apps/tests/test_transfers.py` (the approve test now follows the new rule)
- Test: `apps/tests/test_transfer_workflow.py`

**Interfaces:**
- Consumes: `approval.can_prepare`, `approval.approve_refusal`, `stock_view.suggest_lots`,
  `stock_view.transfer_view`, `stock_view.to_packs`.
- Produces endpoints on `/api/transfers/{id}/`:
  - `GET prepare/` → `stock_view.transfer_view(tr)` (visibility as today).
  - `PUT lots/` body `{lines: [{item_id, lots: [{expiry, storecode, batch, qty, unit}]}]}`.
    - Only `can_prepare` and `is_editable`.
    - Each line's lots must sum to its quantity in packs (strips converted), with live lot balance re-checked.
    - Store 110 → 400.
    - Logs the before → after.
  - `POST submit/` (existing).
    - Additionally requires `can_prepare(profile)`.
    - Sets `prepared_by` / `prepared_at`.
    - Fills missing lots with `suggest_lots`; if they can't cover a line → 400 naming the item.
  - `POST approve/` (existing action, new rule).
    - `approval.approve_refusal` → 403 with the reason.
    - Body `{vehicle: 'manual', items: [{item_id, approved_quantity}]}`; `vehicle` other than `manual` →
      400 «غير متاح بعد».
    - Re-checks live sending stock ≥ approved quantity per line, else 400 with the item.
    - Stores `vehicle`, `reviewed_by`, `reviewed_at`.
  - `POST pack/` body `{lines: [{item_id, packed_quantity}]}`.
    - Allowed: `tr.can_pack` and (`profile.branch_id == tr.supplying_branch_id` or role in
      `TRANSFER_PACK_HQ_ROLES`).
    - Each `packed_quantity` ≤ approved and ≥ 0, else 400 «لا يمكن زيادة الكمية عند التجهيز».
    - Sets `packed_by` / `packed_at`; status `packed`.
    - All zero → status `cancelled`, `notes` += «لم يُرسل شيء — أُغلق عند التجهيز».
    - Scales lot `packed_qty` down nearest-expiry-last (keep the oldest lots).
  - `POST send-to-erp/` (existing): now uses `tr.can_send_to_erp` (packed + manual, or legacy).
  - Reject / revision: unchanged (supply side).

- [ ] **Step 1: Write failing tests:**
  - `test_full_manual_flow`: pharmacist (150) raises 150 ← 170; supervisor prepares + submits
    (prepared_by = supervisor); group-11 manager of 170 approves with `manual`; a 170 pharmacist packs
    (lowers one line); send-to-erp with a reference → `sent_to_erp`.
  - `test_preparer_cannot_approve_own_preparation` → 403.
  - `test_pharmacist_approve_now_forbidden` → 403.
  - `test_vehicle_direct_or_robot_not_yet` → 400.
  - `test_approve_refused_when_live_stock_dropped` (patch `_live_stock` lower) → 400.
  - `test_pack_cannot_raise` → 400.
  - `test_pack_by_other_branch_forbidden` → 403.
  - `test_pack_all_zero_closes` → status `cancelled` with the note.
  - `test_legacy_approved_still_sends`.
  - `test_lots_must_sum_and_refuse_110`.
  - `test_audit_rows_written_for_approve_and_pack` (AuditLog rows exist).
  - In `test_transfers.py`, replace `test_approve_by_supplying_branch` with an approver-role approval, and
    add `test_supplying_pharmacist_cannot_approve`.
- [ ] **Step 2: Run, expect FAIL.**
  `python manage.py test apps.tests.test_transfer_workflow --noinput`, then `apps.tests.test_transfers`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run both modules, expect PASS.**
- [ ] **Step 5: Commit** `feat(transfers): prepare / approve-with-vehicle / pack workflow (two-person, live stock)`.

### Task 5: Route table

**Files:**
- Modify: `apps/transfers/models.py` (`TransferRoute`) + migration
- Create: `apps/transfers/routes.py` (`route_for`) and views in `apps/transfers/route_views.py`
- Modify: `apps/transfers/urls.py` — `path('routes/', …)` **before** `include(router.urls)`, because the
  router's detail pattern would otherwise swallow `routes`
- Test: `apps/tests/test_transfer_routes.py`

**Interfaces:**
- Produces:
  - `TransferRoute`: `from_branch`, `to_branch` (FK Branch), `mode` (`direct|via_hq`), `updated_by`,
    `updated_at`; unique (from, to).
  - `routes.route_for(from_code: str, to_code: str) -> str` (default `'via_hq'` when unset).
  - `GET /api/transfers/routes/` → every operational pair with its mode and `is_set` (anyone with
    transfers view).
  - `PUT /api/transfers/routes/` body `{pairs: [{from, to, mode}]}` → only roles in
    `TRANSFER_ROUTE_EDITOR_ROLES` (admin, purchasing). Audited.
  - The `prepare/` payload gains `route: {mode, is_set}`.

- [ ] **Step 1: Write failing tests:** `test_default_is_via_hq_and_unset`, `test_editor_sets_direct`,
  `test_pharmacist_cannot_edit_routes` (403), `test_routes_path_not_swallowed_by_router` (GET returns the
  list, not 404), `test_route_budget` (perf budget, Task 7).
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat(transfers): route table (direct / via HQ per branch pair)`.

### Task 6: Screen — «تجهيز التحويل» panel + routes screen + help

**Files:**
- Modify: `frontend/src/pages/TransferDetailPage.jsx` (prepare panel, approve-with-vehicle, pack step)
- Create: `frontend/src/components/transfers/PreparePanel.jsx`, `frontend/src/components/transfers/PackPanel.jsx`
- Create: `frontend/src/pages/TransferRoutesPage.jsx` + route `transfers/routes` in `frontend/src/App.jsx`
  (before `transfers/:id`)
- Modify: `frontend/src/api/client.js` (`transfersApi.prepare`, `saveLots`, `pack`, `routes`, `saveRoutes`)
- Modify: `apps/help/content/transfers.py`:
  - statuses `packed`, `writing`, `write_failed`;
  - the two-person rule;
  - the controls `transfers-prepare-*`, `transfers-pack-*`, `transfers-routes-*`;
  - the routes screen entry;
  - `updated` bumped.
- Test: `apps/tests/test_help.py` (existing), frontend `npx vite build` + `npx eslint` on the touched files

**Interfaces:**
- Consumes: Task 4 / Task 5 endpoints only. The screen never decides permissions: it shows buttons from
  the detail payload (`can_approve_reason`, `can_pack`, `can_prepare` flags the detail serializer adds from
  `approval.*`).
- Produces the layout from spec §6.3:
  - **Grid** (per line and lot): item, qty / unit, lot (expiry · qty), sending live stock (with «*» when
    from the server 100 copy and the «as of» note), receiving stock, receiving sales per month, in transit.
  - **Before approval:** «⟳ تحديث الأرصدة», «اعتماد ← إدخال يدوي» enabled, and «اعتماد ← كتابة في سوفتك» /
    «اعتماد ← الروبوت» shown disabled with «يأتي في المرحلة التالية»; «رفض», «يحتاج تعديل».
  - **After approval, at the sending branch:** qty cells can only go down; «✓ تم التجهيز».
  - **Approve refused:** show the server's reason inline (e.g. the group-11 branch mismatch).

- [ ] **Step 1: Add the help entries; run** `python manage.py test apps.tests.test_help --noinput` → PASS.
- [ ] **Step 2: Build the panels and the routes page.**
- [ ] **Step 3: Run** `npx vite build` (no errors) and `npx eslint src/pages/TransferDetailPage.jsx
  src/components/transfers src/pages/TransferRoutesPage.jsx` (0 errors).
- [ ] **Step 4: Browser check** on a UAT runserver port (not :8000), with migrations applied to a test copy
  only, or against the office once merged: the panel loads, approve refuses the preparer, pack lowers a line.
  Screenshot.
- [ ] **Step 5: Commit** `feat(transfers): «تجهيز التحويل» panel, packing step, routes screen, help`.

### Task 7: Security definition of done + guards

**Files:**
- Modify: `apps/tests/perf/budgets.py` (rows `transfers/{id}/prepare`, `transfers/routes`) + budget tests in
  `apps/tests/test_transfer_routes.py` / `test_transfer_workflow.py` (`assert_budget`)
- Check: `apps/tests/security/canary.py` builds `TransferLot` / `TransferRoute` (not in `skipped`)
- Check: `apps/tests/new_value_registry.py` (no new per-branch export — nothing to add; note it in the PR)

- [ ] **Step 1: Add the budget rows and tests; run them.**
- [ ] **Step 2: Run serially, one module at a time:**
  - `apps.tests.security.test_static_guards`
  - `apps.tests.test_help`
  - `apps.tests.test_transfers`
  - `apps.tests.test_transfer_workflow`
  - `apps.tests.security.test_branch_canary_sweep`
  - `apps.tests.security.test_role_sweep` (clean test DB, never `--parallel`)
  - Expected: OK, or only findings already on main.
- [ ] **Step 3: Commit** `test(transfers): perf budgets and guard runs for the prepare / pack workflow`.
- [ ] **Step 4: Open the PR** (base main), with the decisions list and the behaviour change (pharmacists /
  supervisors no longer approve). Hand it to the merge coordinator. Never merge yourself.
