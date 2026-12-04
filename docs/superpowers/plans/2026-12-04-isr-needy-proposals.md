# ISR network plan P2 — needy-branch proposals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One button on the «احتياج الشبكة» card turns the network plan's needy-branch moves into approvable proposals: HQ→needy as proposed `IsrPush`, donor→needy as draft `TransferRequest`.

**Architecture:**
- A new module `apps/purchasing/needy_proposals.py` reads the needy rows of `plan_network(...)` computed on a FRESH snapshot.
- It drops lines already covered by open proposals or drafts, caps donor gives by the donor's open outgoing claims, and creates the records in one transaction.
- Three thin endpoints (ISR fulfilment, «طلبات واتساب», shortage list) call it.
- `PlanView` passes an optional handler to `NetworkNeedCard`.

**Tech Stack:** Django/DRF, PostgreSQL, React/Vite, vitest.

**Spec:** `docs/superpowers/specs/2026-12-04-isr-needy-proposals-design.md` (owner approved 2026-12-04). Background:
`docs/superpowers/specs/2026-11-29-isr-network-plan-design.md`.

## Global Constraints

- No SOFTECH write. The `IsrPush` is created `proposed` (the ISR tab's approve → push writes later). The `TransferRequest` is created `draft`, with vehicle blank (manual).
- No change to `plan_network`, the workbook, `create_donor_returns` or `create_request_transfers`.
- New `TransferRequest.SOURCE_KIND_CHOICES` entry: `('isr_plan', 'خطة الشبكة')`.
- HQ→needy ISR drafts use `route_tag='needy'` and `planner='needy'`; `isr_guards.PLANNER_AR['needy'] = 'احتياج الشبكة'`.
- Skip reasons (exact keys / Arabic):
  - `exists` «مقترح بالفعل»
  - `route_busy` (the guard's own message)
  - `excess_changed` «الفائض تغيّر»
  - `no_lines` «لا أسطر»
- Button text: «إنشاء مقترحات للفروع المحتاجة». Shown only when `can_write` (ISR screen) / `can_transfer` (WA, shortage) is true AND `network.totals.need_unrequested > 0`.
- Permission: the same server gate as today's creators (`can_supply_write`). 403 text «غير مصرح لك بإنشاء مقترحات التحويل.»
- Every created record gets an `AuditLog` row, action `needy_proposal_created`, with the source ref and quantities.
- Help AR + EN: `purchasing.supply` sections `isrfill` and `wa` (`apps/help/content/purchasing.py`), and the shortage stock-check text (`apps/help/content/shortage.py`). Bump `updated` on each entry changed.
- Tests one module at a time, never `--parallel`. No test runs 01:45–03:00 Cairo.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A second click, or a second user, while the first proposals are still open.** Expected: nothing new is created; every line is reported `exists`. Test in Task 2: `test_rerun_creates_nothing`.
2. **An approved, not-yet-pushed needy ISR on HQ→branch.** Expected: that branch's lines are reported `route_busy`, and the other branches still get theirs. A GENERAL (non-needy) approved draft does not block a needy draft: overlap is caught per item by `open_to_branch` (those items are `exists`). Test in Task 2: `test_route_busy_skips_only_that_branch`.
3. **The donor already promised its excess in an open draft transfer or a donor→HQ return.** Expected: the give is capped by the remaining excess, and reported `excess_changed` when it drops to 0. Test in Task 1: `test_open_outgoing_counts_drafts_and_returns`. Test in Task 2: `test_donor_give_capped_by_open_outgoing`.
4. **An open draft for the same branch but a different item.** Expected: it does not block. Test in Task 1: `test_open_to_branch_is_per_item`.
5. **A needy branch with no `Branch` row matching its SOFTECH code** (the transfer needs FKs). Expected: those lines are skipped `no_lines`, with no crash. Test in Task 2: `test_unknown_branch_skipped`.

---

### Task 1: Open-claims helpers + `isr_plan` source kind

**Files:**
- Create: `apps/purchasing/needy_proposals.py`
- Modify: `apps/transfers/models.py` (`SOURCE_KIND_CHOICES`)
- Create: `apps/transfers/migrations/0016_source_kind_isr_plan.py` (choices only)
- Modify: `apps/purchasing/isr_guards.py:94` (`PLANNER_AR`)
- Test: `apps/tests/test_needy_proposals.py`

**Interfaces:**
- Produces:
  - `open_to_branch(branch_code: str, codes: list[str]) -> set[str]`: the item codes already on their way by an open proposal or draft to that branch.
  - `open_outgoing(branch_code: str, codes: list[str]) -> dict[str, float]`: the qty the branch has already promised to send, per item.

**Rules (decided):**
- `open_to_branch` counts:
  - an `IsrPush` with `dest_branchcode == branch_code`, any kind, status `proposed` / `approved`, item in `lines_snapshot[*]['itemcode']`;
  - an `IsrPush` with status `pushed` and `pushed_at` within `apps.purchasing.in_transit.max_age_days()` days. Ruling: there is no ISR-issued mirror, so the freshness window stands in for "not yet issued";
  - a `TransferRequest` with `requesting_branch.softech_branch_id == branch_code` and status in `apps.supply.engine.commitments.OPEN_TRANSFER_STATUSES` except `sent_to_erp`, with an item whose `item.softech_id` is in `codes`.
- `open_outgoing` sums, per item code:
  - `TransferRequestItem.effective_qty` over `TransferRequest`s with `supplying_branch.softech_branch_id == branch_code` and the same status set;
  - plus `itemqty` from `IsrPush` `branchcode == branch_code`, kind `branch_to_hq`, status `proposed` / `approved`.
- Both helpers run 2–3 queries in total, whatever the number of codes (no per-item queries).

- [ ] **Step 1: Write the failing tests** in `apps/tests/test_needy_proposals.py`, class `OpenClaimsTests(TestCase)`:
  - `test_open_to_branch_counts_proposed_isr`: a proposed `IsrPush` 100→140 with CAT gives `{'CAT'}`.
  - `test_open_to_branch_ignores_cancelled_and_old_pushed`: a cancelled push, and a push pushed 30 days ago (`max_age_days` 14), give `set()`.
  - `test_open_to_branch_counts_draft_transfer`: a draft `TransferRequest` →140 with CAT gives `{'CAT'}`; once its status is `sent_to_erp`, `set()`.
  - `test_open_to_branch_is_per_item`: a draft →140 with BRU, asked for `['CAT']`, gives `set()`.
  - `test_open_outgoing_counts_drafts_and_returns`: draft 150→140 CAT qty 4, plus a proposed `branch_to_hq` push from 150 with CAT 3, gives `{'CAT': 7.0}`.
  - `test_source_kind_choice`: `'isr_plan'` is in `dict(TransferRequest.SOURCE_KIND_CHOICES)` with label `'خطة الشبكة'`.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_needy_proposals -v 2`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement.**
  - Write the two helpers.
  - Add the choice, and generate the migration with `makemigrations transfers -n source_kind_isr_plan`; it must contain AlterField only.
  - Add the `PLANNER_AR` entry.
- [ ] **Step 4: Run** the same test module, then `apps.tests.test_transfer_final_fixes`. Expected: all PASS. `python manage.py makemigrations --check --dry-run` reports "No changes detected".
- [ ] **Step 5: Commit** `feat(isr): open-claims helpers + isr_plan transfer source`.

### Task 2: `create_needy_proposals`

**Files:**
- Modify: `apps/purchasing/needy_proposals.py`
- Test: `apps/tests/test_needy_proposals.py`

**Interfaces:**
- Consumes: the Task 1 helpers; `plan_network(snap, months, fill, basis)`; `isr_writer.build_items_plan(node, [(code, qty)])`; `isr_writer._persist_proposal(...)`; `isr_guards.GuardError`; `isr_fulfillment._hq()`.
- Produces: `create_needy_proposals(snap, months, *, fill=None, basis='requested', source_ref: str, source_label: str, created_by=None) -> dict`, returning:

```
{'isr': [{'branch', 'id', 'line_count', 'qty'}],
 'transfers': [{'donor', 'branch', 'id', 'request_number', 'line_count', 'qty'}],
 'skipped': [{'branch', 'donor'|None, 'code'|None, 'reason', 'detail'}]}
```

**Behaviour (decided):**
- Walk `plan['items']`. For each needy branch `b` in `it['needy']`, take `rows[b]['from_hq']` (HQ part) and `rows[b]['from_donors']` (`{donor: qty}`).
- Drop any (b, code) in `open_to_branch(b, codes)` → reason `exists`.
- **HQ part:**
  - One `IsrPush` per `b`: `_persist_proposal(source=_hq(), dest=b, kind=KIND_HQ_TO_BRANCH, lines=build_items_plan(_hq(), items), planner='needy', route_tag='needy', params={'source': source_ref}, notes=…, created_by=…, coverage_months=months, run_id=snap.get('run_id') or None)`.
  - The note names `source_label`, `b`, the cover settings and `snap['taken_at']`.
  - A `GuardError` on that route makes every line of `b`'s HQ part `route_busy`, with `detail=str(exc)`.
  - Ruling: never supersede. `_persist_proposal` would cancel an older proposed draft on the same route. So before persisting, call `isr_guards.live_on_route(KIND_HQ_TO_BRANCH, _hq(), b, tag='needy')`. If any live draft is there, skip `b`'s HQ part as `route_busy` with detail «يوجد مقترح احتياج مفتوح #<pk> لنفس الفرع — راجعه أو ألغه أولاً».
  - Why: one live needy draft per HQ→branch route is the existing DB constraint (`isrpush_one_live_draft_per_route_tag`).
  - Cost: new items for that branch wait until the open draft is pushed or cancelled.
- **Donor part:**
  - One `TransferRequest` per (donor, b).
  - Each line qty = `min(give, max(0, excess_live - open_outgoing(donor)[code]))`, rounded down to whole units. `excess_live` = `rows[donor]['excess']` minus what earlier pairs in this same call took from that donor.
  - qty 0 → reason `excess_changed`.
  - Record: `requesting_branch` = Branch(b), `supplying_branch` = Branch(donor), `status='draft'`, `source_kind='isr_plan'`, `source_ref=source_ref[:60]`, `created_by=staff profile of created_by`.
  - One `TransferRequestItem` per line (`item` by `softech_id`; an unknown item → `no_lines`).
  - A `TransferRequestMessage.log_system` line: «أُنشئت المسودة من خطة الشبكة (<source_label>) — بانتظار التجهيز والاعتماد في مسار التحويلات».
- A branch code with no `Branch` row → every line for that pair is `no_lines`.
- The whole call runs in one `transaction.atomic()`, with `select_for_update` on the needy `Branch` rows (sorted by pk) before the `open_to_branch` checks, so two concurrent calls serialise.
- `AuditLog.log('needy_proposal_created', user=staff, obj=record, note=source_ref, extra={'branch': b, 'donor': d|None, 'lines': [[code, qty], …]})` per record.
- Requester rows are never touched.

- [ ] **Step 1: Write the failing tests**, class `CreateNeedyTests(TestCase)`. Patch `isr_writer.build_items_plan` with the `_fake_items_plan` pattern from `apps/tests/test_isr_fulfillment.py:234`. Reuse a Cataflam snapshot equal to `_cataflam_snap()` there (copy the fixture), with `months=1.25, fill=0.8, basis='recommended'`.
  - `test_cataflam_hq_to_needy`: `isr` gives two proposals, dest 140 qty 11 and dest 130 qty 2. Both are `proposed`, kind `hq_to_branch`, `route_tag == 'needy'`. No transfers.
  - `test_requester_untouched`: no `IsrPush` with `dest_branchcode='170'` is created.
  - `test_donor_to_needy_draft_transfer`: a snapshot where donor 160 has excess and needy 140 takes from it gives one draft `TransferRequest` 160→140, `source_kind == 'isr_plan'`, the item qty = the plan's `from_donors['160']`, and one system chatter line.
  - `test_rerun_creates_nothing`: a second call creates 0 `IsrPush` and 0 transfers; every skipped line has `reason == 'exists'`.
  - `test_route_busy_skips_only_that_branch`: an approved needy `IsrPush` 100→140 makes 140's lines `route_busy`, and 130 is still created.
  - `test_donor_give_capped_by_open_outgoing`: an existing draft 160→150 that takes all of 160's excess gives skipped `excess_changed` and no new transfer.
  - `test_unknown_branch_skipped`: a needy code with no `Branch` row gives `no_lines`, and no exception.
  - `test_audit_rows`: one `AuditLog` with action `needy_proposal_created` per created record.
- [ ] **Step 2: Run** `python manage.py test apps.tests.test_needy_proposals -v 2`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** `create_needy_proposals` per the behaviour above.
- [ ] **Step 4: Run** the module, then `apps.tests.test_isr_fulfillment` and `apps.tests.test_network_plan`. Expected: all PASS.
- [ ] **Step 5: Commit** `feat(isr): create proposals for needy branches from the network plan`.

### Task 3: Three endpoints

**Files:**
- Modify: `apps/purchasing/isr_views.py` (new `isr_fulfilment_needy`), `apps/purchasing/urls.py`
- Modify: `apps/purchasing/branch_request_views.py` (new `branch_request_needy`), `apps/purchasing/urls.py`
- Modify: `apps/shortage/views.py` (new `@action(detail=True, methods=['post'], url_path='needy-proposals')`)
- Test: `apps/tests/test_needy_proposals.py` (class `NeedyEndpointTests`)

**Interfaces:**
- Consumes: `create_needy_proposals` (Task 2).
- Produces:
  - `POST /api/purchasing/isr/fulfilment/needy/`, body `{isrs, coverage, fill?, basis?}`;
  - `POST /api/purchasing/isr/branch-requests/<pk>/needy/`, body `{coverage, fill?, basis?}`;
  - `POST /api/shortage/lists/<pk>/needy-proposals/`, body `{coverage, fill?, basis?}`.
  - Each answers `{isr, transfers, skipped, plan}`: 201 when anything was created, else 200.

**Rules:** mirror the sibling creator in the same file, line for line, for:
- input parsing;
- the `can_supply_write` gate (403 text above);
- the confirmed-lines-only rule and its 400 text (WA, shortage);
- the cancelled-request 400 (WA);
- the FRESH snapshot (`F.collect(numbers)` / `F.collect_requests([pi])`);
- the response `plan` rebuild.

`source_ref` / `source_label`:
- ISR screen: `'ISR ' + ','.join(numbers)`;
- WA: `f'WA-{req.pk}'` / `f'طلب واتساب WA-{req.pk}'`;
- shortage: `f'SL-{sl.pk}'` / `f'قائمة نواقص SL-{sl.pk}'`. A list made from a WhatsApp request uses its request's ref, like `_transfer_source`'s origin.

- [ ] **Step 1: Write the failing tests:**
  - `test_isr_needy_creates` (201, `isr` non-empty; `F.collect` and `build_items_plan` patched);
  - `test_view_only_refused` (403 for a user without supply write);
  - `test_wa_needy_requires_confirmed_lines` (400);
  - `test_shortage_needy_creates` (201).
- [ ] **Step 2: Run.** Expected: FAIL (404).
- [ ] **Step 3: Implement** the three views and the URLs.
- [ ] **Step 4: Run** this module, then the security sweeps that walk new routes, serially: `apps.tests.security.test_role_sweep` and `apps.tests.test_round2_crash_fixes`. Expected: PASS. If the role sweep reports new expected refusals for non-supply roles on these POSTs, add them to `role_overblocks.txt`, with the reason in the commit message.
- [ ] **Step 5: Commit** `feat(isr): needy-proposal endpoints for ISR, WhatsApp and shortage screens`.

### Task 4: Button, result list, help

**Files:**
- Modify: `frontend/src/api/client.js`: `isrFulfilmentNeedy(data)`, `brNeedy(id, data)`, shortage `needyProposals(id, body)`, next to their siblings (lines ~964, ~979, ~1290).
- Modify: `frontend/src/components/supply/NetworkNeedCard.jsx`: new props `onCreate` (async fn, or undefined) and `canCreate` (bool). It renders the button «إنشاء مقترحات للفروع المحتاجة» when `canCreate && onCreate && network.totals.need_unrequested > 0`. While busy the button is disabled. After success it shows the result list:
  - «طلبات توريد من الرئيسي: #id (فرع b، n صنف)»;
  - «تحويلات من الفروع: request_number (من d إلى b)», linked to `/transfers/<id>`;
  - «تم تخطي: …», using the reason labels from Global Constraints.
- Modify: `frontend/src/pages/supply/IsrFulfilmentTab.jsx` `PlanView`: new optional prop `onCreateNeedy`, passed to the card with `canCreate={plan.can_write || plan.can_transfer}`. After success, call `setPlan(res.plan)`.
- Modify: the three callers. `IsrFulfilmentTab` (body = `planBody` + isrs), `BranchRequestsTab.jsx:310`, `ShortageTransfersSection.jsx:87`: each passes `onCreateNeedy` calling its own endpoint.
- Modify: `frontend/src/components/supply/NetworkNeedCard.test.jsx`:
  - the button is hidden when `need_unrequested` is 0 or `canCreate` is false;
  - a click calls `onCreate`, and the skipped reason label renders.
- Modify the help (AR + EN) and bump `updated`:
  - `apps/help/content/purchasing.py` `isrfill` and `wa`;
  - `apps/help/content/shortage.py`, the stock-check paragraph.
  - Text: the button creates HQ→branch supply-request proposals (approved and sent from «طلبات التوريد») and draft branch transfers (prepared, approved by a second person, packed). Nothing is sent before approval, and items already proposed are skipped.
  - Add a `data-tour="purchasing-supply-isrfill-needy"` anchor on the button, plus a matching help tip entry next to `purchasing-supply-isrfill-returns` (purchasing.py ~1012).

- [ ] **Step 1: Write the failing vitest cases.**
- [ ] **Step 2: Run** `npm run test -- NetworkNeedCard` in `frontend/`. Expected: FAIL.
- [ ] **Step 3: Implement** the client, card, PlanView, callers and help.
- [ ] **Step 4: Run:**
  - `npm run test -- NetworkNeedCard`, `npm run lint`, `npm run build`: PASS;
  - `python manage.py test apps.tests.test_help`: PASS.
- [ ] **Step 5: Commit** `feat(supply): «إنشاء مقترحات للفروع المحتاجة» on the network card + help`.

### Task 5: Skip items with the needy branch's own pending SOFTECH ISR (owner 2026-12-04)

**Files:**
- Modify: `apps/purchasing/needy_proposals.py`
- Modify: the three needy views (`apps/purchasing/isr_views.py`, `apps/purchasing/branch_request_views.py`, `apps/shortage/views.py`) only for the 503 mapping
- Modify: `apps/help/content/purchasing.py` (`isrfill`), `apps/help/content/shortage.py` (one sentence each, AR + EN, bump `updated`)
- Test: `apps/tests/test_needy_proposals.py` (class `PendingSoftechIsrTests`)

**Interfaces:**
- Produces:
  - `pending_softech_isrs(branch_codes: list[str], codes: list[str], *, exclude_isrs: Iterable[str] = ()) -> dict[tuple[str, str], str]`: `{(branch_code, item_code): isrdocnumber}`, one read-only query on server 100 through `config.sybase.get_sybase_connection()`.
  - `class PendingIsrUnavailable(Exception)`.
- Consumes: `create_needy_proposals` (Task 2, already built).

**Rules (decided):**
- "Pending" means a branch-made ISR whose `stockisrm.branchcode` is the needy branch (never `'100'`), approved or not, with `docdate >= dateadd(day, -N, getdate())`, where N = `apps.purchasing.in_transit.max_age_days()`, and a `stockisr` line holding the item.
  - Ruling T5-a: SOFTECH has no issued marker on `stockisr`.
- Exclude the ISR numbers already selected on the screen (`snap['isr_numbers']`). Those branches are requesters for those items, not needy.
- SQL: `branchcode` is VARCHAR, so compare quoted literals. Build the `IN` lists from codes that are digits only (anything else is dropped). This is the same pattern as `recent_branch_isrs`, with `m.branchcode IN (...)` and `l.itemcode IN (...)`.
  - Chunk `l.itemcode IN` at 500 codes per statement.
  - Close the cursor and connection in `finally`.
- In `create_needy_proposals`, call it once before the transaction:
  - `branch_codes` = all needy branches in the plan;
  - `codes` = all items with a needy row.
- Every (b, code) found becomes a skip, reason `pending_isr`, with detail exactly «طلب الفرع مفتوح في SOFTECH #<isr>». It is removed from both the HQ part and the donor part.
- Any exception from the read raises `PendingIsrUnavailable`, and nothing is created.
  - Ruling T5-b: fail closed.
  - The three views answer 503 with `{'detail': 'تعذّر قراءة طلبات الفروع المفتوحة من سيرفر الرئيسي — أعد المحاولة.'}`.
  - Log the exception class only, never connection details.

- [ ] **Step 1: Write the failing tests.** Patch `pending_softech_isrs` in the create tests, and patch the Sybase connection in the function's own tests.
  - `test_pending_isr_skips_item`: (140, CAT) pending #2614099 → no proposal for 140/CAT; skipped `pending_isr` with detail «طلب الفرع مفتوح في SOFTECH #2614099». 130 is still created.
  - `test_pending_isr_blocks_donor_part_too`: in the donor→needy snapshot, a pending ISR for that needy item → no draft transfer.
  - `test_selected_isrs_excluded`: the function is called with `exclude_isrs` = `snap['isr_numbers']`, and its SQL excludes them.
  - `test_query_shape`: a fake cursor captures the SQL, which has `m.branchcode IN ('130','140')`, no `'100'`, the `dateadd(day, -14` window, and the itemcode list. A non-digit code is dropped.
  - `test_read_failure_creates_nothing`: the connection raises → `PendingIsrUnavailable`, no `IsrPush`, no `TransferRequest`.
  - `test_endpoint_503_on_read_failure`: the ISR endpoint answers 503 with the exact detail.
- [ ] **Step 2: Run** `apps.tests.test_needy_proposals`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `apps.tests.test_needy_proposals`, `apps.tests.test_help`, and `apps.tests.test_sybase_deadline`. The last one is the raw-statement guard: if it flags the new read, follow how `recent_branch_isrs` is handled there. Expected: PASS.
- [ ] **Step 5: Commit** `feat(isr): skip needy items the branch already requested in SOFTECH`.
